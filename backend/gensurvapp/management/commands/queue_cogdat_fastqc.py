import subprocess
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from gensurvapp.models import AnalysisResult, UploadedFile

FASTQC_BIN = "/home/ahcepev1/.local/share/mamba/envs/gensurv/bin/fastqc"
WRAPPER_SCRIPT = str(Path(__file__).resolve().parent.parent.parent / "scripts" / "cogdat_fastqc_task.sh")


class Command(BaseCommand):
    help = (
        "Finds COGDAT fastq files with no finished (or in-flight) AnalysisResult "
        "yet and submits a Slurm array job that runs FastQC on each one, one "
        "task per file. Meant to run on a timer so new COGDAT uploads get "
        "picked up automatically. Dry-run by default."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply", action="store_true",
            help="Actually submit the Slurm job. Without this, only reports what would be queued.",
        )

    def handle(self, *args, **options):
        apply_changes = options["apply"]

        candidates = (
            UploadedFile.objects
            .filter(submission__submission_type="cogdat", file_type="fastq")
            .exclude(sample_id="")
        )

        already_tracked = set(
            AnalysisResult.objects
            .filter(submission__submission_type="cogdat", status__in=["finished", "processing"])
            .values_list("submission_id", "sample_id")
        )

        manifest_lines = []
        for uploaded in candidates.iterator():
            key = (uploaded.submission_id, uploaded.sample_id)
            if key in already_tracked:
                continue
            if not uploaded.file:
                continue
            input_path = Path(uploaded.file.path)
            if not input_path.exists():
                continue

            output_dir = Path(settings.MEDIA_ROOT) / "cogdat_fastqc" / f"submission_{uploaded.submission_id}"
            manifest_lines.append((uploaded.submission_id, uploaded.sample_id, str(input_path), str(output_dir)))
            already_tracked.add(key)  # dedupe in case of duplicate UploadedFile rows for the same sample

        if not manifest_lines:
            self.stdout.write("Nothing to queue - every COGDAT fastq file already has a result.")
            return

        self.stdout.write(f"{len(manifest_lines)} file(s) need FastQC:")
        for submission_id, sample_id, input_path, _ in manifest_lines:
            self.stdout.write(f"  submission={submission_id} sample={sample_id} -> {input_path}")

        if not apply_changes:
            self.stdout.write(self.style.WARNING(
                f"Dry run - {len(manifest_lines)} task(s) would be queued. Re-run with --apply to submit."
            ))
            return

        manifest_dir = Path(settings.MEDIA_ROOT) / "cogdat_fastqc" / "_manifests"
        manifest_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = manifest_dir / f"manifest_{timezone.now():%Y%m%d%H%M%S}.tsv"
        with manifest_path.open("w") as handle:
            for submission_id, sample_id, input_path, output_dir in manifest_lines:
                handle.write(f"{submission_id}\t{sample_id}\t{input_path}\t{output_dir}\n")

        # Mark as in-flight up front so a second timer tick (while this batch
        # is still running) doesn't queue the same files again.
        for submission_id, sample_id, _, _ in manifest_lines:
            AnalysisResult.objects.update_or_create(
                submission_id=submission_id,
                sample_id=sample_id,
                defaults={"status": "processing"},
            )

        result = subprocess.run(
            [
                "sbatch",
                f"--array=1-{len(manifest_lines)}",
                "--job-name=cogdat_fastqc",
                "--output", str(manifest_dir / "slurm_%A_%a.log"),
                WRAPPER_SCRIPT,
                str(manifest_path),
            ],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise CommandError(f"sbatch failed: {result.stderr.strip()}")

        self.stdout.write(self.style.SUCCESS(
            f"Submitted: {result.stdout.strip()} ({len(manifest_lines)} tasks, manifest={manifest_path})"
        ))
