import re
from collections import Counter, defaultdict
from decimal import Decimal

import pandas as pd

from gensurvapp.constants import METADATA_COLUMNS
from gensurvapp.models import Submission
from gensurvapp.services.bactopia_report_service import load_bactopia_report
from gensurvapp.services.global_stats_service import _get_submission_metadata_df, _normalize_text, _read_uploaded_file_df
from gensurvapp.utils import _load_ncbi_taxonomy_lookup, _load_snomed_organism_lookup


DISTRIBUTION_FIELDS = (
    "isolate species", "sample source", "sampling strategy", "collection method",
    "sequencing type", "library preparation kit", "sequencing platform",
)

# A single mistyped collection date (e.g. "1932" instead of "2023") would otherwise
# make _calendar_months() span the gap back to that year, drowning the real data in
# decades of empty months. Treat anything older than this as a bad entry instead.
MIN_COLLECTION_YEAR = 2019


def _resolve_species(value, taxonomy, snomed):
    # Isolate species is submitted as a code (NCBI taxid or SNOMED CT organism code),
    # not free text, so it must be translated to a display name via one of the two lookups.
    return taxonomy.get(value) or snomed.get(value) or value


def _calendar_months(counts):
    if not counts:
        return []
    year, month = map(int, min(counts).split("-"))
    months = []
    while f"{year:04d}-{month:02d}" <= max(counts):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def build_gensurv_statistics():
    submissions = Submission.objects.filter(submission_type__in=["gensurv", "bacteria"], is_ring_trial=False).prefetch_related("files", "analysis_results")
    taxonomy, _ = _load_ncbi_taxonomy_lookup()
    snomed, _ = _load_snomed_organism_lookup()
    distributions = {field: Counter() for field in DISTRIBUTION_FIELDS}
    uploads = Counter()
    collection_months = defaultdict(set)
    sample_months = defaultdict(set)
    sample_ids = set()
    statuses = Counter({key: 0 for key in ("pending", "running", "completed", "failed", "other")})
    qc = Counter({key: 0 for key in ("gold", "silver", "bronze", "exclude", "unavailable")})
    geography = Counter()
    completeness = Counter()
    susceptibility = defaultdict(Counter)
    mic = Counter()
    report = load_bactopia_report()
    metadata_rows = invalid_dates = missing_dates = inline_antibiotics = unreadable_antibiotics = 0
    metadata_samples = set()

    for submission in submissions:
        month = submission.created_at.strftime("%Y-%m")
        uploads[month] += 1
        rows = {}
        frame = _get_submission_metadata_df(submission)
        if frame is not None:
            for record in frame.to_dict("records"):
                sid = _normalize_text(record.get("sample identifier"))
                if sid:
                    rows[sid.lower()] = record
        files = list(submission.files.all())
        analyses = {row.sample_id.strip().lower(): row for row in submission.analysis_results.all() if row.sample_id.strip()}
        ids = set(rows) | set(analyses)
        ids.update(f.sample_id.strip().lower() for f in files if f.file_type == "fastq" and f.sample_id.strip())
        sample_ids.update(ids)
        sample_months[month].update(ids)
        for sid in ids:
            analysis = analyses.get(sid)
            status = (analysis.status if analysis else "pending").strip().lower()
            status = {"finished": "completed", "error": "failed", "processing": "running", "in_progress": "running", "in progress": "running", "queued": "pending"}.get(status, status)
            statuses[status if status in statuses else "other"] += 1
            rank = report.get(analysis.sample_id, {}).get("rank") if analysis and status == "completed" else None
            qc[rank if rank in qc and rank != "unavailable" else "unavailable"] += 1
        for sid, row in rows.items():
            metadata_samples.add(sid)
            metadata_rows += 1
            for field in METADATA_COLUMNS:
                if _normalize_text(row.get(field.lower())):
                    completeness[field] += 1
            for field in DISTRIBUTION_FIELDS:
                value = _normalize_text(row.get(field)) or "Unknown"
                if field == "isolate species":
                    value = _resolve_species(value, taxonomy, snomed)
                distributions[field][value] += 1
            location = tuple(_normalize_text(row.get(field)) or "Unknown" for field in ("country", "state", "city"))
            geography[location] += 1
            value = _normalize_text(row.get("collection date"))
            if not value:
                missing_dates += 1
            else:
                # Gensurv documents day/month/year; also accept ISO exports.
                parsed = pd.NaT
                for date_format in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
                    parsed = pd.to_datetime(value, format=date_format, errors="coerce")
                    if not pd.isna(parsed):
                        break
                if pd.isna(parsed) or parsed.year < MIN_COLLECTION_YEAR:
                    invalid_dates += 1
                else:
                    collection_months[parsed.strftime("%Y-%m")].add(sid)
            inline_antibiotics += bool(_normalize_text(row.get("antibiotics info")))

        # Prefer cleaned data and count one antibiotic file per sample.
        antibiotic_files = {}
        for file in files:
            if file.file_type not in {"antibiotics_raw", "antibiotics_cleaned"}:
                continue
            sid = file.sample_id.strip().lower()
            if not sid and len(rows) == 1:
                sid = next(iter(rows))
            if sid not in antibiotic_files or file.cleaned_file or file.file_type == "antibiotics_cleaned":
                antibiotic_files[sid] = file
        for sid, file in antibiotic_files.items():
            frame = _read_uploaded_file_df(file.cleaned_file or file.file)
            if frame is None:
                unreadable_antibiotics += 1
                continue
            species = _normalize_text(rows.get(sid, {}).get("isolate species")) or "Unknown"
            species = _resolve_species(species, taxonomy, snomed)
            for result in frame.to_dict("records"):
                drug = _normalize_text(result.get("tested antibiotic"))
                if not drug:
                    continue
                sir = (_normalize_text(result.get("observed antibiotic resistance sir", result.get("sir"))) or "").lower()
                sir = {"susceptible": "S", "intermediate": "I", "resistant": "R", "s": "S", "i": "I", "r": "R"}.get(sir, "Unknown")
                susceptibility[(drug, species)][sir] += 1
                value = _normalize_text(result.get("observed antibiotic resistance mic (mg/l)"))
                if value:
                    value = value.replace(",", ".").replace("≤", "<=").replace("≥", ">=")
                    match = re.fullmatch(r"(<=|>=|<|>|=)?\s*(\d+(?:\.\d+)?)", value)
                    if match:
                        qualifier = match[1] or ""
                        numeric = format(Decimal(match[2]).normalize(), "f")
                        mic[(drug, qualifier + numeric)] += 1
                    else:
                        mic[(drug, "Unrecognized")] += 1

    return {
        "total_submissions": sum(uploads.values()),
        "unique_samples": len(sample_ids),
        "metadata_samples": len(metadata_samples),
        "metadata_rows": metadata_rows,
        "monthly_uploads": [{"month": month, "submissions": uploads[month], "samples": len(sample_months[month])} for month in _calendar_months(uploads)],
        "collection_months": [{"month": month, "samples": len(collection_months[month])} for month in _calendar_months(collection_months)],
        "missing_collection_dates": missing_dates,
        "invalid_collection_dates": invalid_dates,
        "distributions": {field: [{"label": label, "count": count} for label, count in counts.most_common()] for field, counts in distributions.items()},
        "geography": [{"country": country, "state": state, "city": city, "count": count} for (country, state, city), count in geography.most_common()],
        "completeness": [{"field": field, "required": required, "present": completeness[field], "total": metadata_rows} for field, (_, required) in METADATA_COLUMNS.items()],
        "analysis_status_counts": dict(statuses),
        "qc_counts": dict(qc),
        "susceptibility": [{"antibiotic": drug, "species": species, **{key: counts[key] for key in ("S", "I", "R", "Unknown")}} for (drug, species), counts in sorted(susceptibility.items())],
        "mic_distributions": [{"antibiotic": drug, "mic": value, "count": count} for (drug, value), count in sorted(mic.items())],
        "inline_antibiotic_records": inline_antibiotics,
        "unreadable_antibiotic_files": unreadable_antibiotics,
    }
