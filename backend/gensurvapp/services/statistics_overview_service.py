from collections import Counter, defaultdict

from gensurvapp.models import AnalysisResult, Submission, UploadedFile
from gensurvapp.services.global_stats_service import (
    _get_submission_metadata_df,
    _normalize_text,
    _safe_int,
    _json_safe_numbers,
)


def build_statistics_overview():
    projects = {
        key: {"type": key, "label": label, "submissions": 0, "samples": 0, "fastq_files": 0}
        for key, label in (
            ("gensurv", "Gensurv"), ("num-sar_norovirus", "NUM-SAR"), ("cogdat", "COGDAT")
        )
    }
    project_samples = defaultdict(set)
    sample_statuses = {}
    submissions = list(Submission.objects.filter(is_ring_trial=False).order_by("id"))
    submission_types = {}
    uploads = Counter()
    platform = Counter()
    sir = Counter()
    mic = []

    for submission in submissions:
        project = "gensurv" if submission.submission_type == "bacteria" else submission.submission_type
        submission_types[submission.pk] = project
        if project not in projects:
            projects[project] = {"type": project, "label": project, "submissions": 0, "samples": 0, "fastq_files": 0}
        projects[project]["submissions"] += 1
        uploads[submission.created_at.strftime("%Y-%m")] += 1
        metadata = _get_submission_metadata_df(submission)
        if metadata is not None:
            columns = ["sample identifier"]
            if project == "num-sar_norovirus":
                columns.append("lab_sequence_id")
            elif project == "cogdat":
                columns = ["sampleid"]
            available = [column for column in columns if column in metadata.columns]
            for values in metadata[available].itertuples(index=False, name=None):
                sid = next(filter(None, map(_normalize_text, values)), None)
                if sid:
                    project_samples[project].add(sid.lower())
                    sample_statuses[(submission.pk, sid.lower())] = "pending"
        if project == "gensurv":
            stats = submission.metadata_statistics or {}
            for key, field in (
                ("illumina_r1_only", "illumina_r1_only_count"),
                ("illumina_r1_r2", "illumina_r1_r2_count"),
                ("nanopore", "nanopore_count"), ("pacbio", "pacbio_count"),
            ):
                platform[key] += _safe_int(stats.get(field))
            antibiotics = stats.get("antibiotics") or {}
            sir.update({key: _safe_int(value) for key, value in (antibiotics.get("sir_counts") or {}).items()})
            mic.extend(_json_safe_numbers(antibiotics.get("mic_numeric_values", [])))

    for submission_id, sid in UploadedFile.objects.filter(file_type="fastq").values_list("submission_id", "sample_id"):
        project = submission_types.get(submission_id)
        if project is None:
            continue
        projects[project]["fastq_files"] += 1
        sid = _normalize_text(sid)
        if sid:
            project_samples[project].add(sid.lower())
            sample_statuses.setdefault((submission_id, sid.lower()), "pending")

    for submission_id, sid, status in AnalysisResult.objects.filter(submission__isnull=False).values_list("submission_id", "sample_id", "status"):
        project = submission_types.get(submission_id)
        sid = _normalize_text(sid)
        if project is not None and sid:
            project_samples[project].add(sid.lower())
            sample_statuses[(submission_id, sid.lower())] = (status or "pending").strip().lower()

    statuses = Counter({"pending": 0, "completed": 0, "failed": 0, "running": 0, "other": 0})
    for status in sample_statuses.values():
        if status in {"finished", "completed"}:
            statuses["completed"] += 1
        elif status in {"failed", "error"}:
            statuses["failed"] += 1
        elif status in {"running", "processing", "in_progress", "in progress"}:
            statuses["running"] += 1
        elif status in {"pending", "queued"}:
            statuses["pending"] += 1
        else:
            statuses["other"] += 1
    for project, ids in project_samples.items():
        projects[project]["samples"] = len(ids)

    # Include empty months so the time axis preserves calendar gaps.
    monthly_uploads = []
    if uploads:
        year, month = map(int, min(uploads).split("-"))
        while f"{year:04d}-{month:02d}" <= max(uploads):
            key = f"{year:04d}-{month:02d}"
            monthly_uploads.append({"month": key, "submissions": uploads[key]})
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)

    return {
        "projects": list(projects.values()),
        "monthly_uploads": monthly_uploads,
        "analysis_status_counts": dict(statuses),
        "gensurv": {"platform_counts": dict(platform), "sir_counts": dict(sir), "mic_numeric_values": mic},
    }
