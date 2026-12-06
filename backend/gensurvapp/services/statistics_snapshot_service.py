import logging

from django.db import transaction

from gensurvapp.models import StatisticsSnapshot, Submission


logger = logging.getLogger(__name__)


def refresh_submission_summary(submission):
    from gensurvapp.services.global_stats_service import (
        _get_submission_metadata_df, _read_uploaded_file_df, _normalize_text,
    )
    from gensurvapp.services.upload_service import generate_statistics

    metadata = _get_submission_metadata_df(submission)
    if metadata is None and submission.files.filter(
        file_type__in=["metadata_raw", "metadata_cleaned"]
    ).exclude(file="").exists():
        raise ValueError(f"Submission #{submission.pk}: metadata is unreadable. Check MEDIA_ROOT and file availability.")
    if submission.submission_type in {"gensurv", "bacteria"}:
        # Match the upload summary's antibiotic inputs, preferring cleaned files.
        antibiotic_files = {}
        for file in submission.files.filter(file_type__in=["antibiotics_raw", "antibiotics_cleaned"]).order_by("id"):
            key = file.sample_id.strip().lower()
            if key not in antibiotic_files or file.cleaned_file or file.file_type == "antibiotics_cleaned":
                antibiotic_files[key] = file
        frames = []
        for file in antibiotic_files.values():
            frame = _read_uploaded_file_df(file.cleaned_file or file.file)
            if frame is None:
                raise ValueError(f"Submission #{submission.pk}: an antibiotic file is unreadable.")
            frames.append(frame)
        summary = generate_statistics(metadata, submission.submission_type, frames)
    else:
        ids = set()
        if metadata is not None:
            columns = ["lab_sequence_id", "sample identifier"] if submission.submission_type == "num-sar_norovirus" else ["sampleid"]
            columns = [column for column in columns if column in metadata.columns]
            for values in metadata[columns].itertuples(index=False, name=None):
                sid = next(filter(None, map(_normalize_text, values)), None)
                if sid:
                    ids.add(sid.lower())
        for sid in submission.files.filter(file_type="fastq").values_list("sample_id", flat=True):
            sid = _normalize_text(sid)
            if sid:
                ids.add(sid.lower())
        summary = {
            "submission_type": submission.submission_type,
            "total_rows": len(metadata) if metadata is not None else 0,
            "unique_sample_identifiers": len(ids),
        }
    # Keep auxiliary metadata such as demo markers.
    submission.metadata_statistics = {**(submission.metadata_statistics or {}), **summary}
    submission.save(update_fields=["metadata_statistics"])


def save_statistics_snapshot(snapshot, global_stats):
    from gensurvapp.services.statistics_overview_service import build_statistics_overview
    from gensurvapp.services.gensurv_statistics_service import build_gensurv_statistics
    from gensurvapp.services.num_sar_statistics_service import build_num_sar_statistics
    from gensurvapp.services.cogdat_statistics_service import build_cogdat_statistics

    snapshot.payload = {
        "all": {
            "overview": build_statistics_overview(),
            "stats_version": global_stats.stats_version,
            "last_recomputed_at": global_stats.last_recomputed_at.isoformat(),
            **{field: getattr(global_stats, field) for field in (
                "total_submissions", "total_metadata_rows", "total_fastq_files",
                "total_antibiotics_files", "total_unique_sample_identifiers",
                "total_unique_isolate_species", "platform_counts", "sir_counts",
                "mic_numeric_values", "map_location_counts", "qc_rank_counts",
            )},
        },
        "gensurv": build_gensurv_statistics(),
        "num-sar_norovirus": build_num_sar_statistics(),
        "cogdat": build_cogdat_statistics(),
    }
    snapshot.save(update_fields=["payload", "updated_at"])


def schedule_statistics_refresh(submission_id=None):
    """Rebuild once this operation commits; a failed refresh preserves the last snapshot."""
    def refresh():
        try:
            with transaction.atomic():
                # All rebuild paths take this lock before reading source records.
                snapshot, _ = StatisticsSnapshot.objects.get_or_create(singleton_key=1)
                StatisticsSnapshot.objects.select_for_update().get(pk=snapshot.pk)
                if submission_id is not None:
                    submission = Submission.objects.filter(pk=submission_id).first()
                    if submission:
                        refresh_submission_summary(submission)
                from gensurvapp.services.global_stats_service import recompute_global_statistics
                recompute_global_statistics()
        except Exception:
            logger.exception("Statistics refresh failed; rerun backfill_statistics --all to retry.")

    transaction.on_commit(refresh)
