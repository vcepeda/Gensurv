from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gensurvapp", "0039_cogdatsampleid_pangolin_recent")]

    operations = [
        migrations.AddField(
            model_name="cogdatsampleid",
            name="gisaid_id",
            field=models.CharField(max_length=100, blank=True, default=""),
        ),
    ]
