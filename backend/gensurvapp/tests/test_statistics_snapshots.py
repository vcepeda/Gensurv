from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.db import transaction
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from gensurvapp.models import StatisticsSnapshot, Submission, UploadedFile
from gensurvapp.services.global_stats_service import recompute_global_statistics
from gensurvapp.services.statistics_snapshot_service import schedule_statistics_refresh
from gensurvapp.views import GlobalStatisticsAPIView


class StatisticsSnapshotTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="snapshot-user")

    def request(self, project="all"):
        return GlobalStatisticsAPIView.as_view()(APIRequestFactory().get("/", {"type": project}))

    def test_api_reads_saved_payload_without_recalculation(self):
        self.assertEqual(self.request("gensurv").status_code, 503)
        StatisticsSnapshot.objects.create(payload={
            "all": {"total_submissions": 7},
            "gensurv": {"unique_samples": 3},
            "num-sar_norovirus": {"unique_samples": 4},
            "cogdat": {"unique_samples": 5},
        })
        with patch("gensurvapp.services.global_stats_service._get_submission_metadata_df", side_effect=AssertionError("Must not read files")), patch(
            "gensurvapp.services.global_stats_service.recompute_global_statistics", side_effect=AssertionError("Must not rebuild")
        ):
            for project in ("all", "gensurv", "num-sar_norovirus", "cogdat"):
                with self.assertNumQueries(1):
                    self.assertEqual(self.request(project).status_code, 200)

    def test_backfill_rebuilds_existing_summaries_and_is_repeatable(self):
        sub = Submission.objects.create(user=self.user, submission_type="cogdat", metadata_statistics={"unique_sample_identifiers": 99})
        UploadedFile.objects.create(submission=sub, file_type="fastq", sample_id="A")
        for _ in range(2):
            call_command("backfill_statistics", "--all", stdout=StringIO())
            sub.refresh_from_db()
            self.assertEqual(sub.metadata_statistics["unique_sample_identifiers"], 1)
            self.assertEqual(self.request("cogdat").data["unique_samples"], 1)
            self.assertEqual(self.request().data["total_submissions"], 1)

    def test_failed_rebuild_keeps_previous_snapshot(self):
        recompute_global_statistics()
        before = StatisticsSnapshot.objects.get().payload
        with patch("gensurvapp.services.gensurv_statistics_service.build_gensurv_statistics", side_effect=ValueError("broken input")):
            with self.assertRaises(ValueError):
                recompute_global_statistics()
        self.assertEqual(StatisticsSnapshot.objects.get().payload, before)

    def test_refresh_runs_after_commit_and_ignores_rollback(self):
        with patch("gensurvapp.services.global_stats_service.recompute_global_statistics") as rebuild:
            with self.captureOnCommitCallbacks(execute=True):
                schedule_statistics_refresh()
                rebuild.assert_not_called()
            rebuild.assert_called_once()
            rebuild.reset_mock()
            with self.captureOnCommitCallbacks(execute=True):
                try:
                    with transaction.atomic():
                        schedule_statistics_refresh()
                        raise ValueError("cancelled upload")
                except ValueError:
                    pass
            rebuild.assert_not_called()

    def test_missing_source_preserves_existing_summary(self):
        sub = Submission.objects.create(user=self.user, submission_type="gensurv", metadata_statistics={"total_rows": 99})
        UploadedFile.objects.create(submission=sub, file_type="metadata_raw", file="missing-snapshot-test.csv")
        with self.assertRaises(CommandError):
            call_command("backfill_statistics", "--all", stdout=StringIO())
        sub.refresh_from_db()
        self.assertEqual(sub.metadata_statistics["total_rows"], 99)
