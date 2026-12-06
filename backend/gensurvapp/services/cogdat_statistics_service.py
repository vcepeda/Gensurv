from collections import Counter

from gensurvapp.models import Submission, UploadedFile
from gensurvapp.services.gensurv_statistics_service import _calendar_months
from gensurvapp.services.global_stats_service import _normalize_text


def build_cogdat_statistics():
    submissions = Submission.objects.filter(submission_type="cogdat")
    uploads = Counter(date.strftime("%Y-%m") for date in submissions.values_list("created_at", flat=True))
    files = UploadedFile.objects.filter(submission__submission_type="cogdat", file_type="fastq")
    samples = set()
    for sid in files.values_list("sample_id", flat=True).distinct().iterator():
        normalized = _normalize_text(sid)
        if normalized:
            samples.add(normalized.lower())
    return {
        "total_submissions": sum(uploads.values()),
        "unique_samples": len(samples),
        "sequencing_files": files.count(),
        "monthly_uploads": [
            {"month": month, "submissions": uploads[month]}
            for month in _calendar_months(uploads)
        ],
    }
