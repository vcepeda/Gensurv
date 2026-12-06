import csv
import gzip
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


ENA_COLUMNS = {
    "rawData_ENA_sample_accession": r"ERS[0-9]+",
    "rawData_ENA_run_accession": r"ERR[0-9]+",
    "rawData_ENA_experiment_accession": r"ERX[0-9]+",
}


class Command(BaseCommand):
    help = (
        "Import the valid sample ID roster from a CoGDat_<timestamp>.csv(.gz) export, "
        "replacing whatever roster is currently stored. Used to validate FASTQ filenames "
        "on COGDAT's fastq-only uploads, since those have no metadata file of their own."
    )

    def add_arguments(self, parser):
        parser.add_argument("--file", required=True, help="Path to a CoGDat_<timestamp>.csv or .csv.gz export")

    def handle(self, *args, **options):
        from gensurvapp.models import CogdatSampleId

        path = Path(options["file"]).expanduser().resolve()
        if not path.exists():
            raise CommandError(f"File not found: {path}")

        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle)
            if "sampleID" not in (reader.fieldnames or []):
                raise CommandError(f"'sampleID' column not found in {path}. Columns seen: {reader.fieldnames}")
            has_ena_columns = any(column in reader.fieldnames for column in ENA_COLUMNS)
            has_lineage = "pangolin_recent" in reader.fieldnames
            has_gisaid = "GISAIDISL" in reader.fieldnames
            roster = {}
            lineages = {}
            gisaid_ids = {}
            for row in reader:
                sample_id = (row.get("sampleID") or "").strip()
                if not sample_id:
                    continue
                accessions = roster.setdefault(sample_id, set())
                lineage = (row.get("pangolin_recent") or "").strip()
                if lineage:
                    lineages[sample_id] = lineage
                gisaid_id = (row.get("GISAIDISL") or "").strip()
                if re.fullmatch(r"EPI_ISL_[0-9]+", gisaid_id):
                    gisaid_ids[sample_id] = gisaid_id
                for column, pattern in ENA_COLUMNS.items():
                    value = (row.get(column) or "").strip()
                    if re.fullmatch(pattern, value):
                        accessions.add(value)

        if not roster:
            raise CommandError(f"No sample IDs found in {path}.")

        with transaction.atomic():
            if not has_ena_columns or not has_lineage or not has_gisaid:
                for record in CogdatSampleId.objects.iterator():
                    if record.sample_id in roster:
                        if not has_ena_columns:
                            roster[record.sample_id].update(record.ena_accessions)
                        if not has_lineage:
                            lineages[record.sample_id] = record.pangolin_recent
                        if not has_gisaid:
                            gisaid_ids[record.sample_id] = record.gisaid_id
            CogdatSampleId.objects.all().delete()
            CogdatSampleId.objects.bulk_create(
                [CogdatSampleId(sample_id=sid, ena_accessions=sorted(accessions),
                                pangolin_recent=lineages.get(sid, ""),
                                gisaid_id=gisaid_ids.get(sid, ""))
                 for sid, accessions in roster.items()]
            )

        self.stdout.write(self.style.SUCCESS(f"Imported {len(roster)} COGDAT sample ID(s) from {path.name}."))
