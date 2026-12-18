from collections import defaultdict
from django.db.models import Prefetch, Count, Case, When, Value, IntegerField, Q
from gensurvapp.models import Submission, UploadedFile, FileHistory, AnalysisResult
from gensurvapp.utils import (
    cached_parse_metadata_sample_ids,
    cached_parse_metadata_antibiotics_info,
    parse_metadata_antibiotics_info,
)
from gensurvapp.services.bactopia_report_service import load_bactopia_report, classify_rank

def build_dashboard_rows_for_user(user, scope: str = "all"):
    sample_files_qs = UploadedFile.objects.filter(
        file_type__in=["metadata_cleaned", "metadata_raw", "metadata_converted", "metadata"]
    )
    antibiotics_files_qs = UploadedFile.objects.filter(file_type__in=["antibiotics", "antibiotics_raw", "antibiotics_cleaned"])
    fastq_files_qs = UploadedFile.objects.filter(file_type="fastq")

    base_qs = Submission.objects.select_related("user").prefetch_related(
        Prefetch("files", queryset=sample_files_qs, to_attr="prefetched_sample_files"),
        Prefetch("files", queryset=antibiotics_files_qs, to_attr="prefetched_antibiotics_files"),
        Prefetch("files", queryset=fastq_files_qs, to_attr="prefetched_fastq_files"),
    )

    if scope == "mine":
        submissions = base_qs.filter(user=user).order_by("-created_at")
    elif scope == "others":
        submissions = base_qs.exclude(user=user).order_by("-created_at")
    else:
        # "all": every real (non-admin-test) submission, plus the viewer's own
        # submissions regardless of role, the user's own ones sorted first
        submissions = (
            base_qs.exclude(
                (Q(user__is_superuser=True) | Q(user__is_staff=True)) & ~Q(user=user)
            )
            .order_by(
                Case(When(user=user, then=Value(0)), default=Value(1), output_field=IntegerField()),
                "-created_at",
            )
        )

    report_rows = load_bactopia_report()

    history_counts = FileHistory.objects.values("submission_id", "file_type").annotate(count=Count("id"))
    history_lookup = {(e["submission_id"], e["file_type"]): e["count"] for e in history_counts}

    # collect submission/sample pairs for analysis lookup
    submission_sample_pairs = set()
    for s in submissions:
        for fq in s.prefetched_fastq_files:
            if fq.sample_id:
                submission_sample_pairs.add((s.id, fq.sample_id))

    analysis_lookup = {}
    if submission_sample_pairs:
        submission_ids = {submission_id for submission_id, _ in submission_sample_pairs}
        sample_ids = {sample_id for _, sample_id in submission_sample_pairs}
        analysis_results = (
            AnalysisResult.objects
            .filter(submission_id__in=submission_ids, sample_id__in=sample_ids)
            .order_by("-completion_date")
        )

        for r in analysis_results:
            key = (r.submission_id, r.sample_id)
            if key in submission_sample_pairs and key not in analysis_lookup:
                analysis_lookup[key] = r.status

    rows = []
    for submission in submissions:
        antibiotics_files = list(submission.prefetched_antibiotics_files)
        fastq_files = list(submission.prefetched_fastq_files)

        # metadata: prefer cleaned else raw
        cleaned_metadata = submission.files.filter(file_type="metadata_cleaned").first()
        if not cleaned_metadata:
            cleaned_metadata = submission.files.filter(file_type="metadata_raw").first()
        raw_metadata = submission.files.filter(file_type="metadata_raw").first()
        converted_metadata = submission.files.filter(file_type="metadata_converted").first()

        grouped_fastq_files = defaultdict(list)
        sample_analysis_status = {}

        for fq in fastq_files:
            sid = fq.sample_id or "unknown"
            grouped_fastq_files[sid].append(fq)
            if sid != "unknown":
                sample_analysis_status[sid] = analysis_lookup.get((submission.id, sid), "pending")

        antibiotics_info = {}
        # single upload
        if not submission.is_bulk_upload:
            sample_id = None
            if cleaned_metadata and cleaned_metadata.file:
                try:
                    sample_id = cached_parse_metadata_sample_ids(cleaned_metadata.file.path)
                except Exception:
                    sample_id = None

            if not antibiotics_files and cleaned_metadata and cleaned_metadata.file and sample_id:
                try:
                    info = parse_metadata_antibiotics_info(cleaned_metadata.file.path, target_sample_id=sample_id)
                    if info:
                        antibiotics_info = {sample_id: info}
                except Exception:
                    antibiotics_info = {}
        else:
            # bulk upload
            if cleaned_metadata and cleaned_metadata.file:
                try:
                    full_info = cached_parse_metadata_antibiotics_info(cleaned_metadata.file.path) or {}
                except Exception:
                    full_info = {}
                sample_ids_with_file = {f.sample_id for f in antibiotics_files if f.file}
                antibiotics_info = {sid: info for sid, info in full_info.items() if sid not in sample_ids_with_file}

        metadata_resub_count = history_lookup.get((submission.id, "metadata_raw"), 0)
        antibiotics_resub_count = history_lookup.get((submission.id, "antibiotics_raw"), 0)

        qc_summary = {"succeeded": 0, "failed": 0, "pending": 0, "total": 0}
        # classify_rank() reads load_bactopia_report(), which never has a row
        # for a norovirus sample id, nor (confirmed separately) a COGDAT one
        # either - 0 of 1735 "finished" COGDAT sample rows match the report
        # under any naming convention, not a naming mismatch, these samples
        # are simply absent from it. QC pass/fail has no Bactopia-report
        # meaning for either type, so skip that loop for both.
        if submission.submission_type not in ("num-sar_norovirus", "cogdat"):
            for sid, sample_status in sample_analysis_status.items():
                if sample_status != "finished":
                    continue
                outcome = classify_rank(report_rows.get(sid, {}).get("rank"))
                qc_summary[outcome] += 1
                qc_summary["total"] += 1
        else:
            # No Bactopia-report pass/fail concept applies to either type,
            # but reporting a bare "—" here reads as "nothing happened" even
            # once the real pipeline has produced output and linked it (for
            # COGDAT: its own Bactopia assembly/FastQC run, surfaced
            # separately via SubmissionResultsDashboardAPIView's own COGDAT
            # branch, not this report). "succeeded" is repurposed as
            # "AnalysisResult reports this sample as finished" (not a QC
            # judgment) so the frontend can show "N/M analysed" instead,
            # honestly, without implying a pass/fail this report never makes
            # for either type.
            qc_summary["total"] = len(sample_analysis_status)
            qc_summary["succeeded"] = sum(
                1 for status in sample_analysis_status.values() if status == "finished"
            )
            qc_summary["pending"] = qc_summary["total"] - qc_summary["succeeded"]

        rows.append({
            "submission": submission,
            "raw_metadata": raw_metadata,
            "cleaned_metadata": cleaned_metadata,
            "converted_metadata": converted_metadata,
            "antibiotics_files": antibiotics_files,
            "antibiotics_info": antibiotics_info,
            "grouped_fastq_files": dict(grouped_fastq_files),
            "sample_analysis_status": sample_analysis_status,
            "metadata_resub_count": metadata_resub_count,
            "antibiotics_resub_count": antibiotics_resub_count,
            "qc_summary": qc_summary,
        })

    return rows
