from django.db import migrations


def canonicalize_submissions(apps, schema_editor):
    Submission = apps.get_model("gensurvapp", "Submission")
    Submission.objects.using(schema_editor.connection.alias).filter(
        submission_type="bacteria"
    ).update(submission_type="gensurv")


def restore_submissions(apps, schema_editor):
    # No-op: the canonical value cannot tell us which records used the old
    # "bacteria" identifier, so there's nothing to restore to. Matches the
    # precedent set by 0037_canonical_num_sar_submission_type.
    pass


class Migration(migrations.Migration):
    dependencies = [("gensurvapp", "0041_statisticssnapshot")]

    operations = [
        migrations.RunPython(canonicalize_submissions, restore_submissions),
    ]
