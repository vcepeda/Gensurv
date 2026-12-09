import csv
import json
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from gensurvapp.management.commands.build_cogdat_lineage_figure import build_figure
from gensurvapp.views import GlobalStatisticsAPIView
from rest_framework.test import APIRequestFactory


class CogdatLineageFigureTests(SimpleTestCase):
    def test_overlap_newer_lineage_and_thresholds(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory) / "old.csv", Path(directory) / "new.csv"]
            original = [(f"Vi_{i}_04-27-2026", "BA.2") for i in range(6)]
            newer = [("Vi_0_04-27-2026", "BF.7")] * 2
            newer += [(f"Vi_{i}_05-01-2026", "BA.2") for i in range(6, 10)]
            for path, rows in zip(paths, (original, newer)):
                with path.open("w", newline="") as handle:
                    writer = csv.writer(handle)
                    writer.writerow(["sampleID", "pangolin_recent"])
                    writer.writerows(rows)
            figure = build_figure(paths)
            self.assertEqual(figure["displayed_samples"], 6)
            self.assertEqual(figure["displayed_months"], 1)
            self.assertEqual({trace["name"]: trace["y"] for trace in figure["data"]}, {"BA.2": [5], "Other": [1]})
            self.assertNotIn("Vi_", json.dumps(figure))
            with override_settings(MEDIA_ROOT=directory):
                call_command("build_cogdat_lineage_figure", "--file", str(paths[0]), "--file", str(paths[1]))
                response = GlobalStatisticsAPIView.as_view()(
                    APIRequestFactory().get("/?type=cogdat-lineage-snapshot")
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data, figure)

    def test_unpublished_snapshot(self):
        with tempfile.TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            response = GlobalStatisticsAPIView.as_view()(
                APIRequestFactory().get("/?type=cogdat-lineage-snapshot")
            )
            self.assertEqual(response.status_code, 404)
