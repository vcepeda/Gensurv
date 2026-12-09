import csv
import gzip
import io
from datetime import datetime, timezone

import pandas as pd
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from gensurvapp.constants import METADATA_COLUMNS, ANTIBIOTICS_COLUMNS
from gensurvapp.models import Submission, UploadedFile, AnalysisResult
from gensurvapp.services.upload_service import generate_statistics
from gensurvapp.services.global_stats_service import recompute_global_statistics


def csv_content(columns, rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


class Command(BaseCommand):
    help = "Create two local Gensurv statistics demo submissions with synthetic metadata, antibiotic tests, and short FASTQ files."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)

    @transaction.atomic
    def handle(self, *args, **options):
        user = get_user_model().objects.get(username=options["username"])
        for batch, month in enumerate((9, 10), start=1):
            marker = f"gensurv-statistics-demo-{batch}"
            existing = Submission.objects.filter(user=user, metadata_statistics__local_demo=marker).first()
            if existing:
                self.stdout.write(f"Demo already exists: submission #{existing.pk}")
                continue
            submission = Submission.objects.create(user=user, submission_type="gensurv", is_bulk_upload=True)
            metadata = []
            antibiotic_frames = []
            for index in range(3):
                sid = f"DEMO_GENSURV_{batch}_{index+1}"
                row = dict.fromkeys(METADATA_COLUMNS, "")
                row.update({
                    "Sample Identifier": sid,
                    "Isolate Species": ("562", "1280", "573")[index],
                    "Collection Date": f"{index+1:02d}/{month:02d}/2026",
                    "Sampling Strategy": ("surveillance", "suspected outbreak", "sequencing for diagnostic purposes")[index],
                    "Sample Source": ("human clinical (hospital)", "environment", "human screening (hospital)")[index],
                    "Collection Method": ("swab", "other", "swab")[index],
                    "City": ("Berlin", "Hamburg", "Munich")[index],
                    "Postal Code": ("10115", "20095", "80331")[index],
                    "State": ("Berlin", "Hamburg", "Bayern")[index],
                    "Country": "Germany",
                    "Sequencing Platform": ("Illumina", "ONT", "PacBio")[index],
                    "Sequencing Type": "whole genome sequencing",
                    "Library Preparation Kit": "Synthetic demo kit",
                    "Antibiotics File": f"{sid}_antibiotics.csv",
                })
                antibiotics = []
                for drug, result, mic in (
                    ("Ciprofloxacin", ("S", "I", "R")[index], ("0.25", "0.5", ">2")[index]),
                    ("Gentamicin", ("R", "S", "I")[index], ("8", "<=1", "4")[index]),
                ):
                    antibiotics.append(dict(zip(ANTIBIOTICS_COLUMNS, ("Synthetic demo", drug, result, mic))))
                antibiotic_frames.append(pd.DataFrame(antibiotics))
                file = UploadedFile(submission=submission, sample_id=sid, file_type="antibiotics_raw")
                file.file.save(row["Antibiotics File"], ContentFile(csv_content(ANTIBIOTICS_COLUMNS, antibiotics)))
                read_fields = ("Illumina R1", "Illumina R2") if index == 0 else (("Nanopore",) if index == 1 else ("PacBio",))
                for read_index, field in enumerate(read_fields, start=1):
                    filename = f"{sid}_R{read_index}.fastq.gz"
                    row[field] = filename
                    content = gzip.compress(f"@{sid}/read{read_index}\nACGTACGT\n+\nIIIIIIII\n".encode())
                    file = UploadedFile(submission=submission, sample_id=sid, file_type="fastq")
                    file.file.save(filename, ContentFile(content))
                metadata.append(row)
                AnalysisResult.objects.create(
                    submission=submission, sample_id=sid,
                    status=("pending", "running", "failed")[index],
                    error_message="Synthetic failure for statistics testing" if index == 2 else None,
                )
            file = UploadedFile(submission=submission, file_type="metadata_raw")
            file.file.save(f"gensurv_demo_{batch}_metadata.csv", ContentFile(csv_content(METADATA_COLUMNS, metadata)))
            submission.metadata_statistics = generate_statistics(pd.DataFrame(metadata), "gensurv", antibiotic_frames)
            submission.metadata_statistics["local_demo"] = marker
            submission.save(update_fields=["metadata_statistics"])
            Submission.objects.filter(pk=submission.pk).update(created_at=datetime(2026, month, 5, 12, tzinfo=timezone.utc))
            self.stdout.write(f"Created Gensurv demo submission #{submission.pk}")
        recompute_global_statistics()
