from datetime import datetime, timezone

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from gensurvapp.models import Submission, UploadedFile
from gensurvapp.services.cogdat_statistics_service import build_cogdat_statistics
from gensurvapp.views import GlobalStatisticsAPIView


class CogdatStatisticsTests(TestCase):
    def test_paired_files_repeated_samples_and_calendar_gaps(self):
        user = get_user_model().objects.create(username="cogdat-stats")
        for month in (1, 3):
            submission = Submission.objects.create(user=user, submission_type="cogdat")
            Submission.objects.filter(pk=submission.pk).update(created_at=datetime(2026, month, 1, tzinfo=timezone.utc))
            for sid in (" SAMPLE_A ", "sample_a", "SAMPLE_B", "", "  "):
                UploadedFile.objects.create(submission=submission, file_type="fastq", sample_id=sid)
            UploadedFile.objects.create(submission=submission, file_type="metadata_raw", sample_id="excluded")
        other = Submission.objects.create(user=user, submission_type="gensurv")
        UploadedFile.objects.create(submission=other, file_type="fastq", sample_id="excluded")
        data = build_cogdat_statistics()
        self.assertEqual(data["total_submissions"], 2)
        self.assertEqual(data["unique_samples"], 2)
        self.assertEqual(data["sequencing_files"], 10)
        self.assertEqual(data["monthly_uploads"], [
            {"month": "2026-01", "submissions": 1},
            {"month": "2026-02", "submissions": 0},
            {"month": "2026-03", "submissions": 1},
        ])
        from gensurvapp.services.global_stats_service import recompute_global_statistics
        recompute_global_statistics()
        response = GlobalStatisticsAPIView.as_view()(APIRequestFactory().get("/?type=cogdat"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, data)

    def test_empty_database(self):
        self.assertEqual(build_cogdat_statistics(), {
            "total_submissions": 0, "unique_samples": 0,
            "sequencing_files": 0, "monthly_uploads": [],
        })
