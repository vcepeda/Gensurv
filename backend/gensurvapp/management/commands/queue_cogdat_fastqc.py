import subprocess
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from gensurvapp.models import AnalysisResult, UploadedFile

FASTQC_BIN = "/home/ahcepev1/.local/share/mamba/envs/gensurv/bin/fastqc"
WRAPPER_SCRIPT = str(Path(__file__).resolve().parent.parent.parent / "scripts" / "cogdat_fastqc_task.sh")

# Slurm's MaxArraySize is 1001 on this cluster; stay safely under it so a
# large backlog doesn't make sbatch itself fail.
MAX_ARRAY_SIZE = 1000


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
        parser.add_argument(
            "--submission-id", type=int, default=None,
            help="Only consider fastq files belonging to this submission (for testing on a subset).",
        )
        parser.add_argument(
            "--limit", type=int, default=None,
            help="Queue at most this many files (for testing on a subset).",
        )
        parser.add_argument(
            "--concurrency", type=int, default=8,
            help=(
                "Max number of FastQC tasks running at once per batch (Slurm "
                "--array %%K throttle). This host also runs the live site, "
                "and Slurm here doesn't enforce the --mem/--cpus-per-task "
                "requests, so keep this conservative. Default: 8."
            ),
        )

    def handle(self, *args, **options):
        apply_changes = options["apply"]
        submission_id = options["submission_id"]
        limit = options["limit"]
        concurrency = options["concurrency"]
        if concurrency < 1:
            raise CommandError("--concurrency must be at least 1.")

        candidates = (
            UploadedFile.objects
            .filter(submission__submission_type="cogdat", file_type="fastq")
            .exclude(sample_id="")
            .order_by("id")
        )
        if submission_id is not None:
            candidates = candidates.filter(submission_id=submission_id)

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

            if limit is not None and len(manifest_lines) >= limit:
                break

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

        # Mark as in-flight up front so a second timer tick (while this batch
        # is still running) doesn't queue the same files again.
        for submission_id, sample_id, _, _ in manifest_lines:
            AnalysisResult.objects.update_or_create(
                submission_id=submission_id,
                sample_id=sample_id,
                defaults={"status": "processing"},
            )

        chunks = [
            manifest_lines[i:i + MAX_ARRAY_SIZE]
            for i in range(0, len(manifest_lines), MAX_ARRAY_SIZE)
        ]
        if len(chunks) > 1:
            self.stdout.write(
                f"{len(manifest_lines)} files exceeds the {MAX_ARRAY_SIZE}-task array limit - "
                f"splitting into {len(chunks)} separate Slurm jobs."
            )

        timestamp = timezone.now().strftime("%Y%m%d%H%M%S")
        for chunk_index, chunk in enumerate(chunks, start=1):
            manifest_path = manifest_dir / f"manifest_{timestamp}_{chunk_index}.tsv"
            with manifest_path.open("w") as handle:
                for submission_id, sample_id, input_path, output_dir in chunk:
                    handle.write(f"{submission_id}\t{sample_id}\t{input_path}\t{output_dir}\n")

            result = subprocess.run(
                [
                    "sbatch",
                    f"--array=1-{len(chunk)}%{concurrency}",
                    "--job-name=cogdat_fastqc",
                    "--output", str(manifest_dir / "slurm_%A_%a.log"),
                    WRAPPER_SCRIPT,
                    str(manifest_path),
                ],
                capture_output=True, text=True,
            )
            if result.returncode != 0:
                raise CommandError(f"sbatch failed for chunk {chunk_index}/{len(chunks)}: {result.stderr.strip()}")

            self.stdout.write(self.style.SUCCESS(
                f"Submitted chunk {chunk_index}/{len(chunks)}: {result.stdout.strip()} "
                f"({len(chunk)} tasks, max {concurrency} concurrent, manifest={manifest_path})"
            ))
