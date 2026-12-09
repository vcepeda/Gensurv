from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gensurvapp", "0040_cogdatsampleid_gisaid_id")]

    operations = [
        migrations.CreateModel(
            name="StatisticsSnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("singleton_key", models.PositiveSmallIntegerField(default=1, unique=True)),
                ("payload", models.JSONField(default=dict)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
