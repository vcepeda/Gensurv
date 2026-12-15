from django.db import models
import os
from django.utils.text import slugify
from django.conf import settings


def user_submission_path(instance, filename):
    """
    submissions/<username>/submission_<id>/<filename>
    """
    if isinstance(instance, Submission):
        submission_id = instance.pk if instance.pk else "temp"
        username = slugify(instance.user.username)
    elif hasattr(instance, "submission") and instance.submission:
        submission_id = instance.submission.pk if instance.submission.pk else "temp"
        username = slugify(instance.submission.user.username)
    else:
        raise ValueError("Invalid instance passed to user_submission_path")

    return os.path.join(
        "submissions",
        username,
        f"submission_{submission_id}",
        filename,
    )


class Submission(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="submissions",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    is_bulk_upload = models.BooleanField(default=False)
    resubmission_allowed = models.BooleanField(default=False)
    deletion_requested = models.BooleanField(default=False)
    submit_to_pipeline = models.BooleanField(default=False)
    submission_type = models.CharField(
        max_length=20,
        choices=[("num-sar_norovirus", "NUM-SAR/Norovirus"), ("cogdat", "COGDAT"), ("gensurv", "Gensurv")],
        default="gensurv",
    )

    metadata_warnings = models.TextField(blank=True, null=True)
    antibiotics_warnings = models.TextField(blank=True, null=True)
    fastq_warnings = models.TextField(blank=True, null=True)
    metadata_statistics = models.JSONField(default=dict, blank=True)

    is_ring_trial = models.BooleanField(
        default=False,
        help_text="Inter-laboratory proficiency-testing specimens, not real surveillance cases; excluded from cohort-level statistics.",
    )

    upload_duration = models.FloatField(null=True, blank=True)
    client_total_upload_time = models.FloatField(null=True, blank=True)
    network_delay = models.FloatField(null=True, blank=True)

    def __str__(self):
        return f"Submission {self.id} ({self.user})"


class UploadedFile(models.Model):
    submission = models.ForeignKey(
        Submission,
        on_delete=models.CASCADE,
        related_name="files",
    )

    file = models.FileField(upload_to=user_submission_path)
    cleaned_file = models.FileField(
        upload_to=user_submission_path,
        null=True,
        blank=True,
    )

    # file_type = models.CharField(max_length=30) 
    file_type = models.CharField(max_length=30, choices=[
        ('metadata_raw', 'Metadata Raw'),
        ('metadata_cleaned', 'Metadata Cleaned'),
        ('metadata_converted', 'Converted NUM-SAR Metadata'),
        ('antibiotics_raw', 'Antibiotics Raw'),
        ('antibiotics_cleaned', 'Antibiotics Cleaned'),
        ('fastq', 'FASTQ'),
    ])
    sample_id = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    def __str__(self):
        return f"{self.file_type} for {self.sample_id or 'no-sample'}"


class FileHistory(models.Model):
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE)
    file_type = models.CharField(max_length=30)

    # storing paths explicitly (as you already do)
    old_file = models.FileField(max_length=500)
    cleaned_file = models.FileField(
        null=True,
        blank=True,
        max_length=500,
    )

    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.file_type} history for Submission {self.submission.id}"


class AnalysisResult(models.Model):
    submission = models.ForeignKey(
        Submission,
        on_delete=models.CASCADE,
        related_name="analysis_results",
        null=True,
        blank=True,
    )
    sample_id = models.CharField(max_length=100)

    result_directory = models.CharField(max_length=255, default="not_set")
    status = models.CharField(max_length=20)  # NO choices

    completion_date = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["submission", "sample_id"],
                condition=models.Q(submission__isnull=False),
                name="uniq_analysisresult_submission_sample",
            )
        ]
        indexes = [
            models.Index(fields=["submission", "sample_id"]),
        ]

    def __str__(self):
        if self.submission_id:
            return f"Analysis for submission {self.submission_id}/{self.sample_id} - {self.status}"
        return f"Analysis for {self.sample_id} - {self.status}"


class BactopiaResult(models.Model):
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE)
    sample_id = models.CharField(max_length=100)
    directory_path = models.TextField()


class PlasmidIdentResult(models.Model):
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE)
    sample_id = models.CharField(max_length=100)
    directory_path = models.TextField()


class GlobalStatistics(models.Model):
    singleton_key = models.PositiveSmallIntegerField(default=1, unique=True)
    stats_version = models.PositiveIntegerField(default=1)

    total_submissions = models.PositiveIntegerField(default=0)
    total_metadata_rows = models.PositiveIntegerField(default=0)
    total_fastq_files = models.PositiveIntegerField(default=0)
    total_antibiotics_files = models.PositiveIntegerField(default=0)
    total_unique_sample_identifiers = models.PositiveIntegerField(default=0)
    total_unique_isolate_species = models.PositiveIntegerField(default=0)

    platform_counts = models.JSONField(default=dict, blank=True)
    sir_counts = models.JSONField(default=dict, blank=True)
    mic_numeric_values = models.JSONField(default=list, blank=True)

    map_location_counts = models.JSONField(default=list, blank=True)

    qc_rank_counts = models.JSONField(default=dict, blank=True)

    last_recomputed_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Global Statistics v{self.stats_version}"


class StatisticsSnapshot(models.Model):
    singleton_key = models.PositiveSmallIntegerField(default=1, unique=True)
    payload = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)


class CogdatSampleId(models.Model):
    """
    Roster of valid COGDAT sample IDs, refreshed from the project's periodic
    CoGDat_<timestamp>.csv(.gz) export via the import_cogdat_roster management
    command. Used to validate FASTQ filenames on COGDAT's fastq-only uploads,
    since those submissions have no metadata file to declare sample IDs.
    """
    sample_id = models.CharField(max_length=100, unique=True)
    ena_accessions = models.JSONField(default=list)
    pangolin_recent = models.TextField(blank=True, default="")
    gisaid_id = models.CharField(max_length=100, blank=True, default="")
    imported_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.sample_id
