from django.core.management.base import BaseCommand
from django.utils import timezone

from gensurvapp.models import AnalysisResult


class Command(BaseCommand):
    help = (
        "Records the outcome of one COGDAT FastQC task. Called by "
        "cogdat_fastqc_task.sh (a Slurm array task) after it runs FastQC on "
        "a single fastq file - not meant to be run by hand."
    )

    def add_arguments(self, parser):
        parser.add_argument("--submission-id", type=int, required=True)
        parser.add_argument("--sample-id", type=str, required=True)
        parser.add_argument("--result-dir", type=str, required=True)
        parser.add_argument("--status", choices=["finished", "error"], required=True)

    def handle(self, *args, **options):
        defaults = {"result_directory": options["result_dir"]}
        if options["status"] == "finished":
            defaults["status"] = "finished"
            defaults["completion_date"] = timezone.now()
            defaults["error_message"] = None
        else:
            defaults["status"] = "error"
            defaults["error_message"] = "fastqc failed; see the Slurm job log."

        AnalysisResult.objects.update_or_create(
            submission_id=options["submission_id"],
            sample_id=options["sample_id"],
            defaults=defaults,
        )

        from gensurvapp.services.statistics_snapshot_service import schedule_statistics_refresh
        schedule_statistics_refresh(options["submission_id"])

        self.stdout.write(self.style.SUCCESS(
            f"Recorded {options['status']} for submission={options['submission_id']} sample={options['sample_id']}"
        ))
