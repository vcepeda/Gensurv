"""
Fires queue_bactopia_assembly right after a new gensurv bacteria submission's
files commit, so base assembly starts without waiting on a periodic scan.
Mirrors statistics_snapshot_service.schedule_statistics_refresh's
transaction.on_commit pattern.
"""
import logging
from io import StringIO

from django.core.management import call_command
from django.db import transaction

logger = logging.getLogger(__name__)

# Highest concurrency actually validated against this host's live site via a
# stepped 1->2->4 escalation test (see docs/amrgensurv_sample_automation_
# integration.md) -- do not raise without re-running that test. The command
# itself further caps this against whatever's already in flight from an
# earlier submission's job, so back-to-back uploads can't stack past it.
_ASSEMBLY_CONCURRENCY = 4


def schedule_bactopia_assembly(submission_id):
    def run():
        output = StringIO()
        try:
            call_command(
                "queue_bactopia_assembly",
                submission_id=submission_id,
                apply=True,
                concurrency=_ASSEMBLY_CONCURRENCY,
                stdout=output,
                stderr=output,
            )
        except Exception:
            logger.exception(
                "Automatic bactopia assembly queueing failed for submission %s "
                "-- it will be picked up next time queue_bactopia_assembly runs.",
                submission_id,
            )
            return
        text = output.getvalue().strip()
        if text:
            logger.info("Automatic bactopia assembly queueing for submission %s:\n%s", submission_id, text)

    transaction.on_commit(run)
