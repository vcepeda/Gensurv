from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gensurvapp", "0037_canonical_num_sar_submission_type")]

    operations = [
        migrations.AddField(
            model_name="cogdatsampleid",
            name="ena_accessions",
            field=models.JSONField(default=list),
        ),
    ]
