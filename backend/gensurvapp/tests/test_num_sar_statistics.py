from unittest.mock import patch

import pandas as pd
from django.contrib.auth import get_user_model
from django.test import TestCase

from gensurvapp.models import Submission, UploadedFile, AnalysisResult
from gensurvapp.services.num_sar_statistics_service import build_num_sar_statistics


class NumSarStatisticsTests(TestCase):
    def test_duplicates_dates_aliases_and_project_scope(self):
        user = get_user_model().objects.create(username="num-stats")
        sub = Submission.objects.create(user=user, submission_type="num-sar_norovirus")
        Submission.objects.create(user=user, submission_type="gensurv")
        for sid in ("A", "A", "B", "C", "D"):
            UploadedFile.objects.create(submission=sub, file_type="fastq", sample_id=sid)
        AnalysisResult.objects.create(submission=sub, sample_id="A", status="finished")
        metadata = pd.DataFrame([
            {"lab_sequence_id": "A", "date_of_sampling": "01/09/2026", "subtype": "GII.4", "sequencing_platform": "Illumina"},
            {"lab_sequence_id": "a", "date_of_sampling": "2026-09-01", "subtype": "GII.4", "sequencing_platform": "Illumina"},
            {"sample identifier": "B", "date_of_sampling": "2026-11-02", "species": "Norovirus"},
            {"lab_sequence_id": "C", "date_of_sampling": "invalid"},
            {"lab_sequence_id": "D"},
        ])
        with patch("gensurvapp.services.num_sar_statistics_service._get_submission_metadata_df", return_value=metadata):
            stats = build_num_sar_statistics()
        self.assertEqual(stats["total_submissions"], 1)
        self.assertEqual(stats["unique_samples"], 4)
        self.assertEqual(stats["metadata_rows"], 4)
        self.assertEqual(stats["analysis_status_counts"]["completed"], 1)
        self.assertEqual(stats["analysis_status_counts"]["pending"], 3)
        self.assertEqual(stats["missing_collection_dates"], 1)
        self.assertEqual(stats["invalid_collection_dates"], 1)
        self.assertEqual(stats["collection_months"], [
            {"month": "2026-09", "samples": 1},
            {"month": "2026-10", "samples": 0},
            {"month": "2026-11", "samples": 1},
        ])
        self.assertEqual(stats["distributions"]["subtype"], [
            {"label": "Unknown", "count": 3}, {"label": "GII.4", "count": 1},
        ])
