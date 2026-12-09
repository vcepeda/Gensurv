from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gensurvapp", "0038_cogdatsampleid_ena_accessions")]

    operations = [
        migrations.AddField(
            model_name="cogdatsampleid",
            name="pangolin_recent",
            field=models.TextField(blank=True, default=""),
        ),
    ]
