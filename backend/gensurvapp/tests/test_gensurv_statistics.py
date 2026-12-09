from unittest.mock import patch

import pandas as pd
from django.contrib.auth import get_user_model
from django.test import TestCase

from gensurvapp.models import Submission, UploadedFile, AnalysisResult
from gensurvapp.services.gensurv_statistics_service import build_gensurv_statistics


class GensurvStatisticsTests(TestCase):
    def test_duplicates_missing_fields_and_project_scope(self):
        user = get_user_model().objects.create(username="stats-test")
        sub = Submission.objects.create(user=user, submission_type="gensurv")
        other = Submission.objects.create(user=user, submission_type="cogdat")
        for sid in ("S1", "S1", "S2"):
            UploadedFile.objects.create(submission=sub, file_type="fastq", sample_id=sid)
        UploadedFile.objects.create(submission=other, file_type="fastq", sample_id="excluded")
        AnalysisResult.objects.create(submission=sub, sample_id="S1", status="finished")
        metadata = pd.DataFrame([
            {"sample identifier": "S1", "isolate species": "562", "collection date": "01/09/2026"},
            {"sample identifier": "s1", "isolate species": "562", "collection date": "01/09/2026"},
            {"sample identifier": "S2", "collection date": "invalid"},
        ])
        with patch("gensurvapp.services.gensurv_statistics_service._get_submission_metadata_df", return_value=metadata), patch(
            "gensurvapp.services.gensurv_statistics_service.load_bactopia_report", return_value={"S1": {"rank": "gold"}}
        ):
            stats = build_gensurv_statistics()
        self.assertEqual(stats["total_submissions"], 1)
        self.assertEqual(stats["unique_samples"], 2)
        self.assertEqual(stats["metadata_rows"], 2)
        self.assertEqual(stats["analysis_status_counts"]["completed"], 1)
        self.assertEqual(stats["analysis_status_counts"]["pending"], 1)
        self.assertEqual(stats["qc_counts"]["gold"], 1)
        self.assertEqual(stats["invalid_collection_dates"], 1)
        self.assertEqual(stats["collection_months"], [{"month": "2026-09", "samples": 1}])
        species = next(row for row in stats["completeness"] if row["field"] == "Isolate Species")
        self.assertEqual(species["present"], 1)

    def test_cleaned_antibiotics_and_censored_mic(self):
        user = get_user_model().objects.create(username="stats-test")
        sub = Submission.objects.create(user=user, submission_type="bacteria")
        UploadedFile.objects.create(submission=sub, sample_id="S1", file_type="antibiotics_raw", file="raw.csv")
        UploadedFile.objects.create(submission=sub, sample_id="S1", file_type="antibiotics_cleaned", file="clean.csv")
        metadata = pd.DataFrame([{"sample identifier": "S1", "isolate species": "562"}])
        antibiotics = pd.DataFrame([
            {"tested antibiotic": "Drug", "observed antibiotic resistance sir": "R", "observed antibiotic resistance mic (mg/l)": ">2"},
            {"tested antibiotic": "Drug", "observed antibiotic resistance sir": "S", "observed antibiotic resistance mic (mg/l)": "8.0"},
            {"tested antibiotic": "Drug", "observed antibiotic resistance sir": "S", "observed antibiotic resistance mic (mg/l)": "8"},
        ])
        with patch("gensurvapp.services.gensurv_statistics_service._get_submission_metadata_df", return_value=metadata), patch(
            "gensurvapp.services.gensurv_statistics_service._read_uploaded_file_df", return_value=antibiotics
        ) as reader, patch("gensurvapp.services.gensurv_statistics_service.load_bactopia_report", return_value={}):
            stats = build_gensurv_statistics()
        self.assertEqual(reader.call_count, 1)
        self.assertEqual(reader.call_args.args[0].name, "clean.csv")
        self.assertEqual(stats["mic_distributions"], [
            {"antibiotic": "Drug", "mic": "8", "count": 2},
            {"antibiotic": "Drug", "mic": ">2", "count": 1},
        ])
        self.assertEqual(stats["susceptibility"][0]["R"], 1)
