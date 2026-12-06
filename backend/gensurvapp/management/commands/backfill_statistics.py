from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gensurvapp.models import StatisticsSnapshot, Submission
from gensurvapp.services.global_stats_service import recompute_global_statistics
from gensurvapp.services.statistics_snapshot_service import refresh_submission_summary


class Command(BaseCommand):
    help = "Backfill submission summaries and rebuild saved statistics for all tabs."

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="Rebuild summaries for every submission, including existing summaries.")

    @transaction.atomic
    def handle(self, *args, **options):
        snapshot, _ = StatisticsSnapshot.objects.get_or_create(singleton_key=1)
        StatisticsSnapshot.objects.select_for_update().get(pk=snapshot.pk)
        submissions = Submission.objects.all().order_by("id")
        if not options["all"]:
            submissions = submissions.filter(metadata_statistics={})
        count = 0
        for submission in submissions.iterator():
            try:
                refresh_submission_summary(submission)
            except ValueError as error:
                raise CommandError(f"{error} Backfill rolled back; previous statistics preserved.")
            count += 1
            self.stdout.write(f"Updated submission #{submission.pk}")
        recompute_global_statistics()
        self.stdout.write(self.style.SUCCESS(
            f"Updated {count} submission summaries and saved statistics for All, Gensurv, NUM-SAR, and COGDAT."
        ))
