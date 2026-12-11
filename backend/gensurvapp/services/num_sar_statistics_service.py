from collections import Counter, defaultdict
from datetime import datetime

from gensurvapp.models import Submission
from gensurvapp.services.gensurv_statistics_service import MIN_COLLECTION_YEAR, _calendar_months, _resolve_species
from gensurvapp.services.global_stats_service import _get_submission_metadata_df, _normalize_text
from gensurvapp.utils import _load_ncbi_taxonomy_lookup, _load_snomed_organism_lookup


def build_num_sar_statistics():
    submissions = Submission.objects.filter(submission_type="num-sar_norovirus").prefetch_related("files", "analysis_results")
    taxonomy, _ = _load_ncbi_taxonomy_lookup()
    snomed, _ = _load_snomed_organism_lookup()
    distributions = {key: Counter() for key in ("species", "subtype", "platform")}
    platform_labels = {}  # casefolded platform -> display label actually seen (e.g. "ILLUMINA" and "Illumina" are the same platform)
    collection = defaultdict(set)
    sample_ids = set()
    statuses = Counter({key: 0 for key in ("pending", "running", "completed", "failed", "other")})
    missing_dates = invalid_dates = metadata_rows = submission_count = 0

    for submission in submissions:
        submission_count += 1
        rows = {}
        metadata = _get_submission_metadata_df(submission)
        if metadata is not None:
            for record in metadata.to_dict("records"):
                sid = _normalize_text(record.get("lab_sequence_id")) or _normalize_text(record.get("sample identifier"))
                if sid:
                    rows[sid.lower()] = record
        analyses = {row.sample_id.strip().lower(): row for row in submission.analysis_results.all() if row.sample_id.strip()}
        ids = set(rows) | set(analyses)
        ids.update(file.sample_id.strip().lower() for file in submission.files.all() if file.file_type == "fastq" and file.sample_id.strip())
        sample_ids.update(ids)
        for sid in ids:
            record = analyses.get(sid)
            status = (record.status if record else "pending").strip().lower()
            status = {
                "finished": "completed", "error": "failed", "queued": "pending",
                "processing": "running", "in_progress": "running", "in progress": "running",
            }.get(status, status)
            statuses[status if status in statuses else "other"] += 1
        for sid, row in rows.items():
            metadata_rows += 1
            species = _normalize_text(row.get("species")) or _normalize_text(row.get("species_code")) or "Unknown"
            distributions["species"][_resolve_species(species, taxonomy, snomed)] += 1
            distributions["subtype"][_normalize_text(row.get("subtype")) or "Unknown"] += 1
            platform = _normalize_text(row.get("sequencing_platform")) or _normalize_text(row.get("sequencing platform")) or "Unknown"
            platform_key = platform.casefold()
            platform_labels.setdefault(platform_key, platform)
            distributions["platform"][platform_key] += 1
            value = _normalize_text(row.get("date_of_sampling"))
            if not value:
                missing_dates += 1
                continue
            parsed = None
            for format in ("%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S"):
                try:
                    parsed = datetime.strptime(value, format)
                    break
                except ValueError:
                    continue
            if parsed is None or parsed.year < MIN_COLLECTION_YEAR:
                invalid_dates += 1
            else:
                collection[parsed.strftime("%Y-%m")].add(sid)

    return {
        "total_submissions": submission_count,
        "unique_samples": len(sample_ids),
        "metadata_rows": metadata_rows,
        "collection_months": [{"month": month, "samples": len(collection[month])} for month in _calendar_months(collection)],
        "missing_collection_dates": missing_dates,
        "invalid_collection_dates": invalid_dates,
        "distributions": {
            key: [
                {"label": platform_labels[label] if key == "platform" else label, "count": count}
                for label, count in counts.most_common()
            ]
            for key, counts in distributions.items()
        },
        "analysis_status_counts": dict(statuses),
    }
