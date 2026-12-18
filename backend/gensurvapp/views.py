# gensurvapp/views_api.py
from __future__ import annotations

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.parsers import MultiPartParser, FormParser
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
import time
import logging
import csv
import re
from collections import defaultdict, Counter

from .services.upload_service import handle_single_upload, handle_bulk_upload, normalize_submission_type
from .services.upload_service_num_sar import (
    handle_single_upload as handle_num_sar_single_upload,
    handle_bulk_upload as handle_num_sar_bulk_upload,
)
from .services.upload_service_cogdat import handle_cogdat_upload
from .services.upload_service_norovirus_v2 import (
    handle_bulk_upload as handle_norovirus_v2_bulk_upload,
    handle_single_upload as handle_norovirus_v2_single_upload,
    validate_upload as validate_norovirus_v2_upload,
)
from .num_sar_constants import NUM_SAR_SUBMISSION_TYPES

from django.shortcuts import get_object_or_404
from django.http import FileResponse
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone
from pathlib import Path
import mimetypes

from gensurvapp.models import *
from gensurvapp.services.dashboard_service import build_dashboard_rows_for_user
from gensurvapp.services.global_stats_service import recompute_global_statistics, _get_submission_metadata_df, _normalize_text
from gensurvapp.services.bactopia_report_service import load_bactopia_report
from gensurvapp.services.statistics_snapshot_service import schedule_statistics_refresh
from gensurvapp.services.results_view_service import build_sample_analyses
from gensurvapp.scripts.serializers import (
    SubmissionDashboardRowSerializer,
    SubmissionSampleListSerializer,
    SingleUploadSerializer,
    BulkUploadSerializer,
    CogdatUploadSerializer,
    AdminToggleAnalysisStatusSerializer,
)
from gensurvapp.utils import admin_only_upload_test, archive_file_to_submission_history, notify_admin_of_upload

from gensurvapp.utils import (
    validate_and_save_csv,
    generate_cleaned_file,
    compare_metadata_with_uploaded_files,
    METADATA_COLUMNS,
    ESSENTIAL_METADATA_COLUMNS,
    _load_ncbi_taxonomy_lookup,
    _load_snomed_organism_lookup,
)
from gensurvapp.services.gensurv_statistics_service import _resolve_species
import os

logger = logging.getLogger(__name__)


class SingleUploadAPIView(APIView):
    """
    API endpoint for single sample upload.
    
    POST /api/upload/single/
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = SingleUploadSerializer(data=request.data)
        submission_type = request.query_params.get("type", "gensurv")
        dry_run = request.query_params.get("dry_run", "").strip().lower() in ("1", "true", "yes")

        try:
            submission_type = normalize_submission_type(submission_type)
        except ValueError as ve:
            return Response(
                {"success": False, "error": str(ve)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not serializer.is_valid():
            return Response(
                {
                    "success": False,
                    "errors": serializer.errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Extract validated data
            metadata_file = serializer.validated_data['metadata_file']
            antibiotics_file = serializer.validated_data.get('antibiotics_file')
            fastq_files = serializer.validated_data['fastq_files']
            submit_to_pipeline = serializer.validated_data.get('submit_to_pipeline', False)
            upload_start_time = serializer.validated_data.get('upload_start_time')

            if submission_type in NUM_SAR_SUBMISSION_TYPES:
                result = handle_norovirus_v2_single_upload(
                    user=request.user,
                    metadata_file=metadata_file,
                    fastq_files=fastq_files,
                    submit_to_pipeline=submit_to_pipeline,
                    submission_type=submission_type,
                    dry_run=dry_run,
                )
            else:
                result = handle_single_upload(
                    user=request.user,
                    metadata_file=metadata_file,
                    uploaded_antibiotics_file=antibiotics_file,
                    fastq_files=fastq_files,
                    submit_to_pipeline=submit_to_pipeline,
                    submission_type=submission_type,
                    dry_run=dry_run,
                )

            if not result.get("dry_run"):
                notify_admin_of_upload(Submission.objects.get(id=result["submission_id"]))

            response_data = {
                "success": True,
                "submission_id": result["submission_id"],
                "resubmission_allowed": result["resubmission_allowed"],
                "message": result["message"],
                "upload_duration": result["upload_duration"],
                "dry_run": result.get("dry_run", False),
            }

            if upload_start_time:
                now = time.time()
                client_total = now - upload_start_time
                network_delay = client_total - result["upload_duration"]
                response_data.update({
                    "client_total_upload_time": client_total,
                    "network_delay": network_delay
                })

            return Response(response_data, status=status.HTTP_200_OK if dry_run else status.HTTP_201_CREATED)

        except ValueError as ve:
            # Validation errors from business logic
            logger.warning(f"Single upload validation error: {str(ve)}")
            return Response(
                {
                    "success": False,
                    "error": str(ve),
                    "error_type": "validation_error"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        except Exception as e:
            # Unexpected errors
            logger.error(f"Single upload error: {str(e)}", exc_info=True)
            return Response(
                {
                    "success": False,
                    "error": f"An unexpected error occurred: {str(e)}",
                    "error_type": "server_error"
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class BulkUploadAPIView(APIView):
    """
    API endpoint for bulk sample upload.
    
    POST /api/upload/bulk/
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = BulkUploadSerializer(data=request.data)
        submission_type = request.query_params.get("type", "gensurv")
        dry_run = request.query_params.get("dry_run", "").strip().lower() in ("1", "true", "yes")

        try:
            submission_type = normalize_submission_type(submission_type)
        except ValueError as ve:
            return Response(
                {"success": False, "error": str(ve)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not serializer.is_valid():
            return Response(
                {
                    "success": False,
                    "errors": serializer.errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Extract validated data
            metadata_file = serializer.validated_data['metadata_file']
            antibiotics_files = serializer.validated_data.get('antibiotics_files', [])
            fastq_files = serializer.validated_data['fastq_files']
            submit_to_pipeline = serializer.validated_data.get('submit_to_pipeline', False)
            upload_start_time = serializer.validated_data.get('upload_start_time')

            # Call the business logic handler
            if submission_type in NUM_SAR_SUBMISSION_TYPES:
                result = handle_norovirus_v2_bulk_upload(
                    user=request.user,
                    metadata_file=metadata_file,
                    fastq_files=fastq_files,
                    submit_to_pipeline=submit_to_pipeline,
                    dry_run=dry_run,
                )
            else:
                result = handle_bulk_upload(
                    user=request.user,
                    metadata_file=metadata_file,
                    antibiotics_files=antibiotics_files,
                    fastq_files=fastq_files,
                    submit_to_pipeline=submit_to_pipeline,
                    submission_type=submission_type,
                    dry_run=dry_run,
                )

            if not result.get("dry_run"):
                notify_admin_of_upload(Submission.objects.get(id=result["submission_id"]))

            # Calculate timing metrics if client sent start time
            response_data = {
                "success": True,
                "submission_id": result["submission_id"],
                "resubmission_allowed": result["resubmission_allowed"],
                "message": result["message"],
                "upload_duration": result["upload_duration"],
                "dry_run": result.get("dry_run", False),
            }

            if upload_start_time:
                now = time.time()
                client_total = now - upload_start_time
                network_delay = client_total - result["upload_duration"]
                response_data.update({
                    "client_total_upload_time": client_total,
                    "network_delay": network_delay
                })

            return Response(response_data, status=status.HTTP_200_OK if dry_run else status.HTTP_201_CREATED)

        except ValueError as ve:
            # Validation errors from business logic
            logger.warning(f"Bulk upload validation error: {str(ve)}")
            return Response(
                {
                    "success": False,
                    "error": str(ve),
                    "error_type": "validation_error"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        except Exception as e:
            # Unexpected errors
            logger.error(f"Bulk upload error: {str(e)}", exc_info=True)
            return Response(
                {
                    "success": False,
                    "error": f"An unexpected error occurred: {str(e)}",
                    "error_type": "server_error"
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class CogdatUploadAPIView(APIView):
    """
    API endpoint for COGDAT fastq-only uploads (no metadata file; sample IDs
    are derived from filenames and checked against the COGDAT sample roster).

    POST /api/upload/cogdat/
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = CogdatUploadSerializer(data=request.data)
        dry_run = request.query_params.get("dry_run", "").strip().lower() in ("1", "true", "yes")

        if not serializer.is_valid():
            return Response(
                {
                    "success": False,
                    "errors": serializer.errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            fastq_files = serializer.validated_data['fastq_files']
            upload_start_time = serializer.validated_data.get('upload_start_time')

            result = handle_cogdat_upload(
                user=request.user,
                fastq_files=fastq_files,
                dry_run=dry_run,
            )

            if not result.get("dry_run"):
                notify_admin_of_upload(Submission.objects.get(id=result["submission_id"]))

            response_data = {
                "success": True,
                "submission_id": result["submission_id"],
                "resubmission_allowed": result["resubmission_allowed"],
                "message": result["message"],
                "upload_duration": result["upload_duration"],
                "dry_run": result.get("dry_run", False),
            }

            if upload_start_time:
                now = time.time()
                client_total = now - upload_start_time
                network_delay = client_total - result["upload_duration"]
                response_data.update({
                    "client_total_upload_time": client_total,
                    "network_delay": network_delay
                })

            return Response(response_data, status=status.HTTP_200_OK if dry_run else status.HTTP_201_CREATED)

        except ValueError as ve:
            logger.warning(f"COGDAT upload validation error: {str(ve)}")
            return Response(
                {
                    "success": False,
                    "error": str(ve),
                    "error_type": "validation_error"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        except Exception as e:
            logger.error(f"COGDAT upload error: {str(e)}", exc_info=True)
            return Response(
                {
                    "success": False,
                    "error": f"An unexpected error occurred: {str(e)}",
                    "error_type": "server_error"
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class DashboardAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        scope = (request.query_params.get("scope") or "all").strip().lower()
        if scope not in {"mine", "others", "all"}:
            scope = "all"

        rows = build_dashboard_rows_for_user(request.user, scope=scope)

        payload = []
        for r in rows:
            s = r["submission"]
            raw = r["raw_metadata"]
            cleaned = r["cleaned_metadata"]
            converted = r["converted_metadata"]

            def file_obj(upl):
                if not upl:
                    return None
                out = {}
                if upl.file:
                    out["raw_url"] = request.build_absolute_uri(upl.file.url)
                    out["raw_name"] = os.path.basename(upl.file.name)
                if upl.cleaned_file:
                    out["cleaned_url"] = request.build_absolute_uri(upl.cleaned_file.url)
                    out["cleaned_name"] = os.path.basename(upl.cleaned_file.name)
                return out or None

            antibiotics_files_payload = []
            for f in r["antibiotics_files"]:
                if not f.file:
                    continue
                antibiotics_files_payload.append({
                    "sample_id": f.sample_id or "Unnamed Sample",
                    "raw_url": request.build_absolute_uri(f.file.url),
                    "raw_name": os.path.basename(f.file.name),
                    "cleaned_url": request.build_absolute_uri(f.cleaned_file.url) if f.cleaned_file else None,
                    "cleaned_name": os.path.basename(f.cleaned_file.name) if f.cleaned_file else None,
                })

            grouped_fastq_payload = {}
            for sid, files in r["grouped_fastq_files"].items():
                grouped_fastq_payload[sid] = [
                    {
                        "url": request.build_absolute_uri(f.file.url) if f.file else None,
                        "name": os.path.basename(f.file.name) if f.file else None,
                    }
                    for f in files
                    if f.file
                ]

            metadata_files = file_obj(cleaned) or file_obj(raw) or {}
            if converted and converted.file:
                metadata_files["converted_url"] = request.build_absolute_uri(converted.file.url)
                metadata_files["converted_name"] = os.path.basename(converted.file.name)

            payload.append({
                "username": s.user.username,
                "institution": getattr(s.user, "institution", "") or "",
                "submission_id": s.id,
                "created_at": s.created_at,
                "submission_type": s.submission_type,
                "is_own": s.user_id == request.user.id,
                "is_ring_trial": bool(s.is_ring_trial),

                "metadata": {
                    "files": metadata_files or None,
                    "warnings": s.metadata_warnings or "",
                    "resub_count": r["metadata_resub_count"],
                    "can_resubmit": bool(s.resubmission_allowed),
                },
                "antibiotics": {
                    "files": antibiotics_files_payload,
                    "info": r["antibiotics_info"],
                    "warnings": s.antibiotics_warnings or "",
                },
                "fastq": {
                    "grouped": grouped_fastq_payload,
                    #"extra_warning": s.extra_fastq_warning if hasattr(s, "extra_fastq_warning") else "",
                    "extra_warning": s.fastq_warnings or "",

                },
                "analysis": {
                    "statuses": r["sample_analysis_status"],
                },
                "qc": r["qc_summary"],
                "deletion": {
                    "requested": bool(s.deletion_requested),
                }
            })

        # validate shape (optional)
        ser = SubmissionDashboardRowSerializer(data=payload, many=True)
        ser.is_valid(raise_exception=True)
        return Response(ser.data)


class AdminToggleAnalysisStatusAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not admin_only_upload_test(request.user):
            return Response({"detail": "Forbidden"}, status=403)

        serializer = AdminToggleAnalysisStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        submission_id = serializer.validated_data["submission_id"]
        sample_id = serializer.validated_data["sample_id"].strip()

        if not sample_id:
            return Response({"detail": "sample_id is required."}, status=400)

        submission = get_object_or_404(Submission, id=submission_id)

        analysis_result = (
            AnalysisResult.objects
            .filter(submission=submission, sample_id=sample_id)
            .order_by("-completion_date", "-id")
            .first()
        )

        current_status = (analysis_result.status if analysis_result else "pending").strip().lower()
        is_finished_like = current_status in {"finished", "completed", "done"}
        new_status = "pending" if is_finished_like else "finished"

        defaults = {"status": new_status}
        if new_status == "finished":
            defaults["completion_date"] = timezone.now()

        updated_result, _ = AnalysisResult.objects.update_or_create(
            submission=submission,
            sample_id=sample_id,
            defaults=defaults,
        )
        schedule_statistics_refresh()

        return Response(
            {
                "ok": True,
                "submission_id": submission.id,
                "sample_id": sample_id,
                "status": updated_result.status,
            },
            status=200,
        )


class RequestSubmissionDeletionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, submission_id):
        submission = get_object_or_404(Submission, id=submission_id)

        # enforce owner unless admin
        if not admin_only_upload_test(request.user) and submission.user_id != request.user.id:
            return Response({"detail": "Forbidden"}, status=403)

        if submission.deletion_requested:
            return Response({"ok": True, "message": "Deletion already requested."})

        admin_email = settings.ADMINS[0][1] if settings.ADMINS else settings.DEFAULT_FROM_EMAIL
        send_mail(
            subject=f"🚨 Deletion Request: Submission #{submission.id}",
            message=(
                f"User {request.user.email} has requested deletion of submission #{submission.id}.\n\n"
                f"Submission created at: {submission.created_at}\n"
                f"Bulk upload: {submission.is_bulk_upload}\n"
                f"Submission ID: {submission.id}"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[admin_email],
        )
        submission.deletion_requested = True
        submission.save(update_fields=["deletion_requested"])
        return Response({"ok": True, "message": "Deletion request sent."})


class ResubmissionHistoryAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id, file_type):
        submission = get_object_or_404(Submission, id=submission_id)

        if not admin_only_upload_test(request.user) and submission.user_id != request.user.id:
            return Response({"detail": "Forbidden"}, status=403)

        history = (
            FileHistory.objects
            .filter(submission=submission, file_type=f"{file_type}_raw")
            .order_by("-timestamp")
        )

        out = []
        for h in history:
            out.append({
                "timestamp": h.timestamp,
                "raw_url": request.build_absolute_uri(h.old_file.url) if h.old_file else None,
                "cleaned_url": request.build_absolute_uri(h.cleaned_file.url) if h.cleaned_file else None,
            })
        return Response({"submission_id": submission.id, "file_type": file_type, "history": out})


class ResubmitFileAPIView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, submission_id, file_type):
        submission = get_object_or_404(Submission, id=submission_id)

        if not admin_only_upload_test(request.user) and submission.user_id != request.user.id:
            return Response({"detail": "Forbidden"}, status=403)

        if not submission.resubmission_allowed:
            return Response({"detail": "Resubmission no longer allowed."}, status=400)

        new_file = request.FILES.get("file")
        if not new_file:
            return Response({"detail": "Missing file."}, status=400)

        old = submission.files.filter(file_type=f"{file_type}_raw").first()
        if not old:
            return Response({"detail": f"No existing {file_type}_raw file found."}, status=400)

        norovirus_validation = None
        if file_type == "metadata" and submission.submission_type in NUM_SAR_SUBMISSION_TYPES:
            stored_fastq_files = [
                uploaded.file
                for uploaded in submission.files.filter(file_type="fastq")
                if uploaded.file
            ]
            try:
                norovirus_validation = validate_norovirus_v2_upload(
                    metadata_file=new_file,
                    fastq_files=stored_fastq_files,
                    max_rows=None if submission.is_bulk_upload else 1,
                )
            except ValueError as exc:
                return Response({"ok": False, "detail": str(exc)}, status=400)

            replacement_sample_ids = {
                str(value).strip()
                for value in norovirus_validation["metadata_df"]["lab_sequence_id"]
                if str(value).strip()
            }
            stored_sample_ids = {
                uploaded.sample_id.strip()
                for uploaded in submission.files.filter(file_type="fastq")
                if uploaded.sample_id and uploaded.sample_id.strip()
            }
            if replacement_sample_ids != stored_sample_ids:
                return Response(
                    {
                        "ok": False,
                        "detail": (
                            "Replacement LAB_SEQUENCE_ID values must match the existing "
                            "submission samples. Expected: "
                            f"{', '.join(sorted(stored_sample_ids)) or 'none'}; received: "
                            f"{', '.join(sorted(replacement_sample_ids)) or 'none'}."
                        ),
                    },
                    status=400,
                )

        # compute count once
        current_resubmission_count = FileHistory.objects.filter(
            submission=submission,
            file_type__endswith="_raw"
        ).count() + 1

        old_file_history_path = archive_file_to_submission_history(
            submission, old.file, os.path.basename(old.file.name), f"{file_type}_raw", current_resubmission_count
        )

        cleaned_file_history_path = None
        if old.cleaned_file and old.cleaned_file.name:
            cleaned_file_history_path = archive_file_to_submission_history(
                submission, old.cleaned_file, os.path.basename(old.cleaned_file.name), f"{file_type}_cleaned", current_resubmission_count
            )
            old.cleaned_file.delete(save=False)
            old.cleaned_file = None

        FileHistory.objects.create(
            submission=submission,
            file_type=f"{file_type}_raw",
            old_file=old_file_history_path,
            cleaned_file=cleaned_file_history_path,
        )

        # assign new raw
        old.file = new_file

        warnings = False
        message = ""
        if file_type == "metadata":
            if norovirus_validation is not None:
                df = norovirus_validation["metadata_df"]
                warnings = norovirus_validation["has_warnings"]
                message = norovirus_validation["message"]
            else:
                valid, warnings, message, delimiter, df = validate_and_save_csv(
                    new_file, METADATA_COLUMNS, ESSENTIAL_METADATA_COLUMNS
                )
                if valid and df is not None:
                    mismatch, mismatch_msg = compare_metadata_with_uploaded_files(submission, df)
                    if mismatch:
                        return Response({"ok": False, "detail": mismatch_msg}, status=400)

                if not valid:
                    return Response({"ok": False, "detail": message}, status=400)

            if df is not None:
                cleaned = generate_cleaned_file(new_file.name, df)
                old.cleaned_file = cleaned

        new_file.seek(0)
        old.save()
        schedule_statistics_refresh(submission.pk)

        if warnings:
            submission.metadata_warnings = message
            submission.save(update_fields=["metadata_warnings"])
            return Response({"ok": True, "warnings": True, "message": message})
        else:
            submission.resubmission_allowed = False
            submission.metadata_warnings = ""
            submission.save(update_fields=["resubmission_allowed", "metadata_warnings"])
            return Response({"ok": True, "warnings": False, "message": "File resubmitted successfully."})


class SubmissionSamplesAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id: int):
        submission = get_object_or_404(Submission, id=submission_id)

        sample_ids = sorted(
            set(
                AnalysisResult.objects.filter(submission=submission, status="finished")
                .values_list("sample_id", flat=True)
            )
        )

        fastq_files_qs = UploadedFile.objects.filter(
            submission=submission,
            file_type="fastq",
        ).exclude(file="")

        antibiotics_files_qs = UploadedFile.objects.filter(
            submission=submission,
            file_type__in=["antibiotics_raw", "antibiotics_cleaned"],
        ).exclude(file="")

        fastq_files = [
            {
                "name": os.path.basename(f.file.name),
                "sample_id": f.sample_id or "",
                "file_type": f.file_type,
            }
            for f in fastq_files_qs
            if f.file and f.file.name
        ]

        antibiotics_files = [
            {
                "name": os.path.basename(f.file.name),
                "sample_id": f.sample_id or "",
                "file_type": f.file_type,
            }
            for f in antibiotics_files_qs
            if f.file and f.file.name
        ]

        payload = {
            "submission_id": submission.id,
            "submission_type": submission.submission_type,
            "sample_ids": sample_ids,
            "fastq_files": fastq_files,
            "antibiotics_files": antibiotics_files,
        }
        return Response(SubmissionSampleListSerializer(payload).data)


PREVIEWABLE_RESULT_FILE_EXTENSIONS = {".html", ".htm", ".csv", ".tsv", ".txt"}
MAX_PREVIEW_BYTES = 50 * 1024 * 1024


def _resolve_result_root_candidates(raw_directory: str) -> list[Path]:
    project_root = Path(__file__).resolve().parents[2]
    normalized = str(raw_directory or "").strip()
    normalized_unix = normalized.replace("\\", "/")

    candidates: list[Path] = []

    if normalized:
        raw_path = Path(normalized).expanduser()
        if raw_path.is_absolute():
            candidates.append(raw_path)
        else:
            candidates.append((project_root / raw_path))

        # Some batches' Bactopia output has an extra same-named nesting
        # level - confirmed against real data that submission 25's stored
        # result_directory points one level too shallow, with the actual
        # main/ and tools/ directories living in <dir>/<dir>/ instead of
        # directly inside <dir>/. Try that nested form too.
        candidates.append(candidates[-1] / raw_path.name)

        marker = "/runs/all_results/"
        if marker in normalized_unix:
            tail = normalized_unix.split(marker, 1)[1].lstrip("/")
            if tail:
                candidates.append(project_root / "runs" / "all_results" / tail)

        # Fallback: map by terminal directory name (sample folder)
        name = raw_path.name
        if name:
            candidates.append(project_root / "runs" / "all_results" / name)

    deduped: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped


def _directory_has_files(directory: Path) -> bool:
    # A Bactopia isolate is identified by its main/ directory. Avoid recursively
    # walking very large analysis folders merely to validate the result root.
    if (directory / "main").is_dir():
        return True
    return any(entry.is_file() for entry in directory.iterdir())


def _discover_result_root_by_sample(sample_id: str) -> Path | None:
    project_root = Path(__file__).resolve().parents[2]
    runs_root = project_root / "runs"
    if not runs_root.exists() or not runs_root.is_dir():
        return None

    # Prefer top-level batch folders like runs/jena_batch/<sample_id>
    for batch_dir in sorted(runs_root.iterdir(), key=lambda p: p.name.lower()):
        if not batch_dir.is_dir():
            continue

        direct_candidate = batch_dir / sample_id
        if direct_candidate.exists() and direct_candidate.is_dir() and _directory_has_files(direct_candidate):
            return direct_candidate.resolve()

        # Also support one extra nesting level like runs/all_batches/<batch>/<sample_id>
        try:
            nested_dirs = sorted(batch_dir.iterdir(), key=lambda p: p.name.lower())
        except PermissionError:
            continue

        for nested in nested_dirs:
            if not nested.is_dir():
                continue
            nested_candidate = nested / sample_id
            if nested_candidate.exists() and nested_candidate.is_dir() and _directory_has_files(nested_candidate):
                return nested_candidate.resolve()

    return None


def _get_result_root_for_sample(submission: Submission, sample_id: str) -> Path:
    analysis = (
        AnalysisResult.objects.filter(submission=submission, sample_id=sample_id)
        .exclude(result_directory__in=["", "not_set"])
        .order_by("-id")
        .first()
    )
    if not analysis:
        raise FileNotFoundError("No result directory found for this sample.")

    existing_dirs: list[Path] = []
    for candidate in _resolve_result_root_candidates(analysis.result_directory):
        resolved = candidate.resolve()
        if resolved.exists() and resolved.is_dir():
            existing_dirs.append(resolved)
        if resolved.exists() and resolved.is_dir() and _directory_has_files(resolved):
            corrected = str(resolved)
            if analysis.result_directory != corrected:
                analysis.result_directory = corrected
                analysis.save(update_fields=["result_directory"])
            return resolved

    discovered = _discover_result_root_by_sample(sample_id)
    if discovered:
        corrected = str(discovered)
        if analysis.result_directory != corrected:
            analysis.result_directory = corrected
            analysis.save(update_fields=["result_directory"])
        return discovered

    # If an existing directory is found but empty, keep using it so UI can still render an empty tree.
    if existing_dirs:
        return existing_dirs[0]

    raise FileNotFoundError("Result directory does not exist on disk.")


def _safe_result_file_path(root: Path, relative_path: str) -> Path:
    candidate = (root / relative_path).resolve()
    candidate.relative_to(root)
    return candidate


def _read_assembly_stats(root: Path, sample_id: str) -> dict | None:
    """Contig count, total assembly length and N50, read from the same file
    the per-sample analyses accordion uses (main/assembler/{sample}.tsv)."""
    path = root / "main" / "assembler" / f"{sample_id}.tsv"
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            row = next(reader, None)
        if not row:
            return None
        contigs = int(row["total_contig"])
        total_length_bp = int(row["total_contig_length"])
        n50 = int(row["n50_contig_length"]) if row.get("n50_contig_length") else None
    except (KeyError, ValueError, StopIteration):
        return None
    return {"contigs": contigs, "total_length_mb": round(total_length_bp / 1_000_000, 2), "n50": n50}


def _read_circularity(root: Path, sample_id: str) -> dict | None:
    """Per-contig circularity from Flye's own info file (main/assembler/
    flye-info.txt), written only for long-read/hybrid assemblies that go
    through Dragonflye - short-read Shovill assemblies never produce this
    file, so None here means "not applicable", not "0 circular"."""
    path = root / "main" / "assembler" / "flye-info.txt"
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            rows = list(reader)
    except csv.Error:
        return None
    if not rows:
        return None
    circ_key = next((k for k in rows[0] if k and k.strip().lstrip("#") == "circ."), None)
    if circ_key is None:
        return None
    circular = sum(1 for row in rows if (row.get(circ_key) or "").strip().upper() == "Y")
    return {"circular": circular, "total": len(rows)}


def _read_sequence_type(root: Path, sample_id: str) -> str | None:
    """GTDB-scheme sequence type, read from tools/mlst_gtdb/{sample}.tsv."""
    path = root / "tools" / "mlst_gtdb" / f"{sample_id}.tsv"
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            row = next(reader, None)
        st = row.get("ST") if row else None
    except (KeyError, StopIteration):
        return None
    st = (st or "").strip()
    return st if st and st != "-" else None


def _read_kleborate_typing(root: Path, sample_id: str) -> dict | None:
    """Kleborate's own resistance/virulence scores and K/O-locus calls, read
    from tools/kleborate/{sample}.txt (tab-delimited despite the extension).
    Kleborate writes "Not Tested" for these fields on non-Klebsiella samples."""
    path = root / "tools" / "kleborate" / f"{sample_id}.txt"
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            row = next(reader, None)
    except StopIteration:
        return None
    if not row:
        return None

    def field(key):
        value = (row.get(key) or "").strip()
        return value if value and value != "Not Tested" else None

    resistance_score = field("klebsiella_pneumo_complex__resistance_score__resistance_score")
    virulence_score = field("klebsiella_pneumo_complex__virulence_score__virulence_score")
    k_locus = field("klebsiella_pneumo_complex__kaptive__K_locus")
    o_locus = field("klebsiella_pneumo_complex__kaptive__O_locus")
    if resistance_score is None and virulence_score is None and k_locus is None and o_locus is None:
        return None
    return {
        "kind": "kleborate",
        "resistance_score": resistance_score,
        "virulence_score": virulence_score,
        "k_locus": k_locus,
        "o_locus": o_locus,
    }


def _read_ecoli_typing(root: Path, sample_id: str) -> dict | None:
    """ClermonTyping phylogroup + ECTyper serotype. Either file can be
    legitimately missing for a given sample (e.g. ECTyper found nothing) -
    render whichever half is available rather than hiding the whole cell."""
    phylogroup = None
    phylogroups_path = root / "tools" / "clermontyping" / f"{sample_id}.phylogroups.txt"
    if phylogroups_path.is_file() and phylogroups_path.stat().st_size > 0:
        try:
            with phylogroups_path.open(newline="", encoding="utf-8", errors="replace") as handle:
                reader = csv.DictReader(handle, delimiter="\t")
                row = next(reader, None)
            phylogroup = (row.get("phylogroup") or "").strip() or None if row else None
        except StopIteration:
            phylogroup = None

    serotype = None
    ectyper_path = root / "tools" / "ectyper" / f"{sample_id}.tsv"
    if ectyper_path.is_file() and ectyper_path.stat().st_size > 0:
        try:
            with ectyper_path.open(newline="", encoding="utf-8", errors="replace") as handle:
                reader = csv.DictReader(handle, delimiter="\t")
                row = next(reader, None)
            serotype = (row.get("Serotype") or "").strip() or None if row else None
        except StopIteration:
            serotype = None

    if phylogroup is None and serotype is None:
        return None
    return {"kind": "ecoli_group", "phylogroup": phylogroup, "serotype": serotype}


def _read_typing(root: Path, sample_id: str) -> dict | None:
    """Species-specific typing, tool-output-driven rather than matching on
    the species string: try Kleborate's own fields first, then the
    ClermonTyping/ECTyper pair, else None."""
    return _read_kleborate_typing(root, sample_id) or _read_ecoli_typing(root, sample_id)


def _read_amr_rows(root: Path, sample_id: str) -> list[dict]:
    """AMR-type rows (gene/class/subclass) from tools/amrfinderplus/{sample}.tsv,
    shared by the dashboard's gene-tag column and the resistance heatmap."""
    path = root / "tools" / "amrfinderplus" / f"{sample_id}.tsv"
    if not path.is_file() or path.stat().st_size == 0:
        return []
    try:
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            rows = [
                {
                    "gene": row.get("Element symbol", ""),
                    "class": row.get("Class", ""),
                    "subclass": row.get("Subclass", ""),
                }
                for row in reader
                if row.get("Type") == "AMR"
            ]
    except KeyError:
        return []
    return rows


KEY_RESISTANCE_SUBCLASS_BUCKETS = {
    "CARBAPENEM": "Carbapenemase",
    "CEPHALOSPORIN": "ESBL",
    "COLISTIN": "Colistin (mcr)",
}

# 16S rRNA methyltransferases confer pan-aminoglycoside resistance - clinically
# distinct from routine aminoglycoside-modifying enzymes (aac/aph/ant genes),
# which AMRFinderPlus's own Subclass field doesn't separate out on its own.
SIXTEEN_S_METHYLTRANSFERASE_GENES = {
    "arma", "rmta", "rmtb", "rmtb2", "rmtc", "rmtd", "rmtd2", "rmte", "rmtf", "rmtg", "rmth",
    "npma", "npma2",
}


def _key_resistance_bucket(row: dict) -> str | None:
    """Carbapenemase / ESBL / Colistin (mcr) via AMRFinderPlus's own Subclass
    field, plus 16S methyltransferases via gene name (not derivable from
    Class/Subclass alone). Everything else (efflux, chromosomal/intrinsic
    genes) falls out of this allow-list for free."""
    subclass = (row.get("subclass") or "").upper()
    if subclass in KEY_RESISTANCE_SUBCLASS_BUCKETS:
        return KEY_RESISTANCE_SUBCLASS_BUCKETS[subclass]
    gene = (row.get("gene") or "").lower()
    if gene in SIXTEEN_S_METHYLTRANSFERASE_GENES:
        return "Aminoglycoside (16S)"
    return None


def _read_key_resistance(root: Path, sample_id: str) -> dict:
    """Carbapenemase/ESBL/colistin/16S-methyltransferase genes only - the
    genes that actually change clinical management - plus the full AMR gene
    count. Replaces the old "first 3 genes AMRFinderPlus happens to list"
    approach, which mostly surfaced efflux pumps and intrinsic genes."""
    rows = _read_amr_rows(root, sample_id)
    genes = []
    for row in rows:
        bucket = _key_resistance_bucket(row)
        if bucket and row.get("gene"):
            genes.append({"gene": row["gene"], "bucket": bucket})
    return {"genes": genes, "total": len(rows)}


def _amr_display_class(row: dict) -> str:
    """Carbapenem is clinically distinct enough to split out of Beta-lactam."""
    if (row.get("subclass") or "").upper() == "CARBAPENEM":
        return "Carbapenem"
    return (row.get("class") or "").title()


def _read_genes_by_class(root: Path, sample_id: str) -> list[dict]:
    """All of this sample's AMR genes grouped by drug class (same
    classification the resistance heatmap uses) - unlike the Key resistance
    column, nothing is filtered out here; this is the full breakdown for the
    row-expand panel."""
    rows = _read_amr_rows(root, sample_id)
    groups: dict[str, list[str]] = {}
    for row in rows:
        gene = row.get("gene") or ""
        if not gene:
            continue
        groups.setdefault(_amr_display_class(row), []).append(gene)
    return [
        {"class": cls, "genes": genes}
        for cls, genes in sorted(groups.items(), key=lambda kv: len(kv[1]), reverse=True)
    ]


def _read_plasmid_genes(root: Path, sample_id: str) -> list[dict]:
    """AMR genes located on a plasmid/MGE, grouped by plasmid, from
    tools/plasmid_mge/amr_mge_location_overview.tsv. Every row in this file
    is already a plasmid-positive hit (confirmed against real output across
    several samples) - there's no chromosomal row to filter out, but blank
    Plasmid values are skipped defensively anyway."""
    path = root / "tools" / "plasmid_mge" / "amr_mge_location_overview.tsv"
    if not path.is_file() or path.stat().st_size == 0:
        return []
    groups: dict[str, list[str]] = {}
    try:
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            for row in reader:
                plasmid = (row.get("Plasmid") or "").strip()
                gene = (row.get("AMR Name") or "").strip()
                if not plasmid or plasmid == "-" or not gene:
                    continue
                bucket = groups.setdefault(plasmid, [])
                if gene not in bucket:
                    bucket.append(gene)
    except KeyError:
        return []
    return [{"plasmid": plasmid, "genes": genes} for plasmid, genes in groups.items()]


def _read_cluster_info(root: Path, sample_id: str) -> dict | None:
    """Near-neighbour cluster info already computed by snippy_st, read from
    tools/snippy_st/{sample}.tsv. No new distance computation happens here."""
    path = root / "tools" / "snippy_st" / f"{sample_id}.tsv"
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            row = next(reader, None)
        if not row:
            return None
        cluster_size = int(row.get("cluster_size_le20") or 0)
        members_raw = row.get("cluster_members") or ""
        cluster_members = [m for m in members_raw.split(";") if m]
        nearest_snps_raw = row.get("nearest_snps")
        return {
            "group": row.get("group") or None,
            "cluster_size": cluster_size,
            "nearest_sample": row.get("nearest_sample") or None,
            "nearest_snps": int(nearest_snps_raw) if nearest_snps_raw not in (None, "") else None,
            "cluster_members": cluster_members,
        }
    except (KeyError, ValueError):
        return None


def _finished_samples_with_species(submission: Submission) -> list[tuple[str, str | None, Path | None]]:
    """(sample_id, species, result_root) for every finished, non-COGDAT sample
    in this submission. Shared by the resistance-heatmap and clustering views."""
    sample_ids = sorted(
        set(
            AnalysisResult.objects.filter(submission=submission, status="finished")
            .values_list("sample_id", flat=True)
        )
    )
    report_rows = load_bactopia_report()
    metadata_lookup = _sample_metadata_lookup(submission)

    results = []
    for sample_id in sample_ids:
        report = report_rows.get(sample_id)
        report_species = report.get("species") if report else None
        submitted_meta = metadata_lookup.get(sample_id, {})
        species = report_species or submitted_meta.get("species")
        try:
            root = _get_result_root_for_sample(submission, sample_id)
        except FileNotFoundError:
            root = None
        results.append((sample_id, species, root))
    return results


# Pipeline stage order, used to sort result folders instead of alphabetically.
# Folders not listed here (e.g. "main", "tools", reference files) fall back to
# alphabetical order after the known stages.
PIPELINE_STAGE_ORDER = [
    "gather",
    "qc",
    "gtdbtk",
    "assembler",
    "annotator",
    #"sketcher",
    "snippy_st",
    "mlst",
    "amrfinderplus",
    "plasmid_mge",
    "merlin"
]
PIPELINE_STAGE_PRIORITY = {name: idx for idx, name in enumerate(PIPELINE_STAGE_ORDER)}
OPTIONAL_PIPELINE_STAGES = {"snippy_st", "plasmid_mge", "merlin"}

PIPELINE_STAGE_PATHS = {
    "gather": "main/gather",
    "qc": "main/qc",
    "gtdbtk": "tools/gtdbtk",
    "assembler": "main/assembler",
    "annotator": "main/annotator",
    #"sketcher": "main/sketcher",
    "snippy_st": "tools/snippy_st",
    "mlst": "tools/mlst",
    "amrfinderplus": "tools/amrfinderplus",
    "plasmid_mge": "tools/plasmid_mge",
}


def _stage_dirs_for_sample(root: Path) -> dict[str, Path]:
    """
    Finds configured pipeline stage folders at their known Bactopia locations.
    """
    return {
        stage: path
        for stage, relative_path in PIPELINE_STAGE_PATHS.items()
        if (path := root / relative_path).is_dir()
    }


# Stages whose underlying tool is fixed by Bactopia's own design, not
# dependent on platform/species - safe to label statically.
STATIC_STAGE_TOOLS = {
    "gather": "FASTQ-Scan",
    "gtdbtk": "GTDB-Tk",
    "sketcher": "Mash + Sourmash",
    "snippy_st": "Snippy",
    "mlst": "MLST",
    "amrfinderplus": "AMRFinderPlus",
    "plasmid_mge": "Plasmid MGE",
}

# Merlin dispatches different species-specific typing tools per sample; these
# live as their own top-level tools/<name>/ folders (not nested under a
# "merlin" folder), alongside mlst/amrfinderplus which get their own columns.
MERLIN_TOOL_DISPLAY_NAMES = {
    "kleborate": "Kleborate",
    "clermontyping": "ClermonTyping",
    "shigatyper": "ShigaTyper",
    "shigeifinder": "ShigEiFinder",
    "stecfinder": "STECFinder",
    "shigapass": "ShigaPass",
    "ectyper": "ECTyper",
    "seqsero2": "SeqSero2",
    "genotyphi": "GenoTyphi",
    "pasty": "PAsty",
}

def _merlin_display_name(folder_name: str) -> str:
    return MERLIN_TOOL_DISPLAY_NAMES.get(folder_name.lower(), folder_name.replace("_", " ").title())


def _merlin_tools_for_sample_old(root: Path, sample_id: str) -> tuple[Path | None, str | None]:
    analyses = build_sample_analyses(root, sample_id)["analyses"]
    found = [
        root / entry["folder"]
        for entry in analyses
        if entry["status"] == "available" and Path(entry["folder"]).name.lower() in MERLIN_TOOL_DISPLAY_NAMES
    ]
    if not found:
        return None, None

    label = " + ".join(_merlin_display_name(d.name) for d in sorted(found, key=lambda d: d.name.lower()))
    return found[0], label
def _merlin_tools_for_sample(root: Path, sample_id: str) -> list[dict]:
    analyses = build_sample_analyses(root, sample_id)["analyses"]
    tools = [
        {
            "name": _merlin_display_name(Path(entry["folder"]).name),
            "path": entry["folder"],
        }
        for entry in analyses
        if entry["status"] == "available" and Path(entry["folder"]).name.lower() in MERLIN_TOOL_DISPLAY_NAMES
    ]
    return sorted(tools, key=lambda t: t["name"].lower())


def _detect_assembler_tool(stage_dir: Path) -> str | None:
    """
    Reports the tool Bactopia's assembler stage actually invokes (Shovill for
    short reads, Dragonflye for long reads, Unicycler for hybrid) - not the
    inner engine that wrapper happens to pick (e.g. Shovill choosing Skesa
    internally), which is an implementation detail of the wrapper itself.
    """
    logs_dir = stage_dir / "logs"
    if not logs_dir.is_dir():
        return None

    log_names = {p.name.lower() for p in logs_dir.glob("*.log")}
    if any("shovill" in name for name in log_names):
        return "Shovill"
    if any("dragonflye" in name for name in log_names):
        return "Dragonflye"
    if any("unicycler" in name for name in log_names):
        return "Unicycler"
    return None


def _detect_qc_tools(stage_dir: Path) -> str | None:
    summary_dir = stage_dir / "summary"
    if not summary_dir.is_dir():
        return None

    names = [p.name.lower() for p in summary_dir.iterdir()]
    tools_found = []
    if any("fastp" in n for n in names):
        tools_found.append("Fastp")
    if any("nanoplot" in n for n in names):
        tools_found.append("NanoPlot")
    return " + ".join(tools_found) if tools_found else None


def _detect_annotator_tool(stage_dir: Path) -> str | None:
    for child in stage_dir.iterdir():
        if child.is_dir() and child.name.lower() in {"prokka", "bakta"}:
            return child.name.capitalize()
    return None


def _detect_stage_tool(stage: str, stage_dir: Path) -> str | None:
    if stage in STATIC_STAGE_TOOLS:
        return STATIC_STAGE_TOOLS[stage]
    if stage == "assembler":
        return _detect_assembler_tool(stage_dir)
    if stage == "qc":
        return _detect_qc_tools(stage_dir)
    if stage == "annotator":
        return _detect_annotator_tool(stage_dir)
    return None


def _sample_metadata_lookup(submission) -> dict:
    """
    Maps sample_id -> {"species": ..., "platform": ...} from the submission's
    own submitted metadata (user-declared, not Bactopia-computed) - the only
    reliable source for sequencing technology, since Bactopia's own report
    doesn't distinguish e.g. PacBio from ONT (both show up as "ont").
    """
    df = _get_submission_metadata_df(submission)
    if df is None or "sample identifier" not in df.columns:
        return {}

    taxonomy, _ = _load_ncbi_taxonomy_lookup()
    snomed, _ = _load_snomed_organism_lookup()

    def platform_for_row(row):
        # Prefer an explicit platform column, but it's often left blank even
        # when it exists - fall back to whichever platform-specific file
        # column is actually populated for this sample.
        platform = _normalize_text(row.get("sequencing platform")) if "sequencing platform" in df.columns else None
        if platform:
            return platform
        if _normalize_text(row.get("illumina r1")) or _normalize_text(row.get("illumina r2")):
            return "Illumina"
        if "pacbio" in df.columns and _normalize_text(row.get("pacbio")):
            return "PacBio"
        if "nanopore" in df.columns and _normalize_text(row.get("nanopore")):
            return "Nanopore"
        return None

    lookup = {}
    for _, row in df.iterrows():
        sample_id = _normalize_text(row.get("sample identifier"))
        if not sample_id:
            continue
        species = _normalize_text(row.get("isolate species"))
        if species:
            species = _resolve_species(species, taxonomy, snomed)
        lookup[sample_id] = {
            "species": species,
            "platform": platform_for_row(row),
        }
    return lookup


def _sample_location_lookup(submission) -> dict:
    """Maps sample_id -> {"city", "postal_code", "state", "country"} from
    the submission's own submitted metadata. Like _sample_metadata_lookup,
    must be called once per distinct submission (not once per sample) -
    _get_submission_metadata_df re-parses the uploaded file from disk on
    every call, with no caching of its own."""
    df = _get_submission_metadata_df(submission)
    if df is None or "sample identifier" not in df.columns:
        return {}

    lookup = {}
    for _, row in df.iterrows():
        sample_id = _normalize_text(row.get("sample identifier"))
        if not sample_id:
            continue
        lookup[sample_id] = {
            "city": _normalize_text(row.get("city")) if "city" in df.columns else None,
            "postal_code": _normalize_text(row.get("postal code")) if "postal code" in df.columns else None,
            "state": _normalize_text(row.get("state")) if "state" in df.columns else None,
            "country": _normalize_text(row.get("country")) if "country" in df.columns else None,
        }
    return lookup


class SubmissionResultsDashboardAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id: int):
        submission = get_object_or_404(Submission, id=submission_id)

        sample_ids = sorted(
            set(
                AnalysisResult.objects.filter(submission=submission, status="finished")
                .values_list("sample_id", flat=True)
            )
        )
        if submission.submission_type == "cogdat":
            import re
            from gensurvapp.services.cogdat_variant_service import variant_for_lineage
            from gensurvapp.services.cogdat_fastqc_service import fastqc_report_url
            uploaded_ids = submission.files.filter(file_type="fastq").exclude(
                sample_id=""
            ).values_list("sample_id", flat=True).distinct()
            sample_ids = sorted(set(sample_ids).union(uploaded_ids))
            roster = CogdatSampleId.objects.in_bulk(sample_ids, field_name="sample_id")
            analysis_by_sample = {
                row.sample_id: row
                for row in AnalysisResult.objects.filter(submission=submission)
            }

            # COGDAT fastq uploads are named by ENA run accession (e.g.
            # "ERR11500644.fastq.gz"), not by the roster's own sample_id
            # format (e.g. "Vi_10018_01-25-2023") - fall back to matching via
            # the roster's ena_accessions when the direct sample_id lookup misses.
            accession_index = {}
            for record in CogdatSampleId.objects.exclude(ena_accessions=[]):
                for accession in record.ena_accessions:
                    accession_index[accession] = record

            samples = []
            for number, sample_id in enumerate(sample_ids, start=1):
                record = roster.get(sample_id)
                if record is None:
                    match = re.search(r"(?:ERR|ERS|ERX)[0-9]+", sample_id)
                    if match:
                        record = accession_index.get(match.group(0))

                analysis = analysis_by_sample.get(sample_id)
                report_url = None
                if analysis and analysis.status == "finished":
                    relative_url = fastqc_report_url(analysis.result_directory, sample_id)
                    if relative_url:
                        report_url = request.build_absolute_uri(relative_url)

                samples.append({
                    "sample_number": number,
                    "lineage": record.pangolin_recent if record else "",
                    "variant": variant_for_lineage(record.pangolin_recent) if record else "",
                    "ena_accessions": record.ena_accessions if record else [],
                    "gisaid_id": record.gisaid_id if record else "",
                    "fastqc": {"report_url": report_url},
                })
            return Response({
                "submission_id": submission.id,
                "submission_type": submission.submission_type,
                "is_ring_trial": submission.is_ring_trial,
                "total": len(samples),
                "samples": samples,
            })

        report_rows = load_bactopia_report()
        metadata_lookup = _sample_metadata_lookup(submission)

        succeeded = failed = pending = 0
        samples_payload = []

        for sample_id in sample_ids:
            report = report_rows.get(sample_id)
            if report is None:
                rank, reason, report_species, coverage = None, None, None, None
                pending += 1
            elif report["rank"] == "exclude":
                rank, reason, report_species = report["rank"], report["reason"], report.get("species")
                coverage = report.get("coverage")
                failed += 1
            else:
                rank, reason, report_species = report["rank"], report["reason"], report.get("species")
                coverage = report.get("coverage")
                succeeded += 1

            submitted_meta = metadata_lookup.get(sample_id, {})
            species = report_species or submitted_meta.get("species")
            sequencing_technology = submitted_meta.get("platform")

            try:
                root = _get_result_root_for_sample(submission, sample_id)
                stage_dirs = _stage_dirs_for_sample(root)
            except FileNotFoundError:
                root = None
                stage_dirs = {}

            # Per-tool output files are named after whatever sample name
            # Bactopia was actually invoked with, which isn't always this
            # submission's own sample_id (e.g. a ring-trial batch run with a
            # site suffix like "-FR") - root.name is always that real,
            # on-disk name, since result_directory resolution matches it.
            file_sample_id = root.name if root else sample_id

            assembly = _read_assembly_stats(root, file_sample_id) if root else None
            circularity = _read_circularity(root, file_sample_id) if root else None
            sequence_type = _read_sequence_type(root, file_sample_id) if root else None
            key_resistance = _read_key_resistance(root, file_sample_id) if root else {"genes": [], "total": 0}
            typing = _read_typing(root, file_sample_id) if root else None
            genes_by_class = _read_genes_by_class(root, file_sample_id) if root else []
            plasmids = _read_plasmid_genes(root, file_sample_id) if root else []

            stages = {}
            for stage in PIPELINE_STAGE_ORDER:
                if stage == "merlin":
                    merlin_tools = _merlin_tools_for_sample(root, sample_id) if root else []
                    stages[stage] = {
                        "available": bool(merlin_tools),
                        "optional": stage in OPTIONAL_PIPELINE_STAGES,
                        "tools": merlin_tools,
                    }
                    continue

                stage_dir = stage_dirs.get(stage)
                tool = _detect_stage_tool(stage, stage_dir) if stage_dir else None

                stages[stage] = {
                    "available": stage_dir is not None,
                    "path": stage_dir.relative_to(root).as_posix() if stage_dir and root else None,
                    "optional": stage in OPTIONAL_PIPELINE_STAGES,
                    "tool": tool,
                }

            zip_name = f"{sample_id}_results.zip"
            zip_exists = bool(root) and (root / zip_name).is_file()

            samples_payload.append(
                {
                    "sample_id": sample_id,
                    "rank": rank,
                    "reason": reason,
                    "coverage": coverage,
                    "species": species,
                    "sequence_type": sequence_type,
                    "key_resistance": key_resistance,
                    "typing": typing,
                    "genes_by_class": genes_by_class,
                    "plasmids": plasmids,
                    "sequencing_technology": sequencing_technology,
                    "assembly": assembly,
                    "circularity": circularity,
                    "stages": stages,
                    "download": {
                        "available": zip_exists,
                        "filename": zip_name,
                    },
                }
            )

        return Response(
            {
                "submission_id": submission.id,
                "total": len(sample_ids),
                "submission_type": submission.submission_type,
                "is_ring_trial": submission.is_ring_trial,
                "succeeded": succeeded,
                "failed": failed,
                "pending": pending,
                "stage_order": PIPELINE_STAGE_ORDER,
                "samples": samples_payload,
            }
        )


class SubmissionSampleAnalysesAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id: int, sample_id: str):
        submission = get_object_or_404(Submission, id=submission_id)
        sample_exists = AnalysisResult.objects.filter(
            submission=submission,
            sample_id=sample_id,
            status="finished",
        ).exists()
        if not sample_exists:
            return Response({"detail": "Sample is not part of this submission's finished results."}, status=404)

        try:
            root = _get_result_root_for_sample(submission, sample_id)
        except FileNotFoundError as exc:
            return Response({"detail": str(exc)}, status=404)

        payload = build_sample_analyses(root, sample_id)
        payload["submission_id"] = submission.id

        stage_dirs = _stage_dirs_for_sample(root)
        pipeline_stages = []
        for stage in ("assembler", "annotator"):
            stage_dir = stage_dirs.get(stage)
            pipeline_stages.append(
                {
                    "stage": stage,
                    "available": stage_dir is not None,
                    "path": stage_dir.relative_to(root).as_posix() if stage_dir else None,
                    "tool": _detect_stage_tool(stage, stage_dir) if stage_dir else None,
                }
            )
        payload["pipeline_stages"] = pipeline_stages

        return Response(payload)


class SubmissionResistanceHeatmapAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id: int):
        submission = get_object_or_404(Submission, id=submission_id)
        samples = _finished_samples_with_species(submission)

        species_totals = defaultdict(int)
        species_class_counts = defaultdict(lambda: defaultdict(int))
        class_totals = defaultdict(int)

        for sample_id, species, root in samples:
            if not species:
                continue
            species_totals[species] += 1
            if not root:
                continue
            amr_rows = _read_amr_rows(root, sample_id)
            classes_present = {
                _amr_display_class(r) for r in amr_rows if r.get("class") or r.get("subclass")
            }
            for cls in classes_present:
                species_class_counts[species][cls] += 1
                class_totals[cls] += 1

        species_list = sorted(species_totals.keys())
        classes_list = sorted(class_totals.keys(), key=lambda c: -class_totals[c])

        cells = []
        for species in species_list:
            total = species_totals[species]
            for cls in classes_list:
                n = species_class_counts[species].get(cls, 0)
                cells.append({
                    "species": species,
                    "class": cls,
                    "n": n,
                    "total": total,
                    "percent": round(100 * n / total, 1) if total else 0,
                })

        return Response({
            "submission_id": submission.id,
            "species": species_list,
            "classes": classes_list,
            "cells": cells,
        })


class SubmissionClusteringAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id: int):
        submission = get_object_or_404(Submission, id=submission_id)
        samples = _finished_samples_with_species(submission)
        submission_sample_ids = {sample_id for sample_id, _, _ in samples}

        seen_keys = set()
        clusters = []
        for sample_id, species, root in samples:
            if not root:
                continue
            # Same reasoning as the dashboard's file_sample_id fix: cluster
            # info is read from a file named after whatever Bactopia was
            # actually invoked with (root.name), not necessarily this
            # submission's own sample_id (e.g. a ring-trial site suffix).
            info = _read_cluster_info(root, root.name)
            if not info or info["cluster_size"] <= 1:
                continue
            all_members = tuple(sorted({sample_id, *info["cluster_members"]}))
            if all_members in seen_keys:
                continue
            seen_keys.add(all_members)
            members_in_submission = sorted(m for m in all_members if m in submission_sample_ids)
            clusters.append({
                "group": info["group"],
                "species": species,
                "cluster_size": info["cluster_size"],
                "nearest_sample": info["nearest_sample"],
                "nearest_snps": info["nearest_snps"],
                "members_in_submission": members_in_submission,
                "all_members": list(all_members),
            })

        clusters.sort(key=lambda c: -c["cluster_size"])
        return Response({"submission_id": submission.id, "clusters": clusters})


class _UnionFind:
    """Minimal union-find over arbitrary hashable keys (here, on-disk sample
    names) - used to merge each sample's own near-neighbour view (its
    cluster_members/nearest_sample) into one connected-component cluster,
    across submissions and submitters."""

    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def _all_finished_gensurv_samples(ring_trial_only: bool = False) -> dict[str, dict]:
    """One entry per distinct, resolvable finished gensurv sample across every
    submission, keyed by the real on-disk sample name (root.name), which
    isn't always the same string as the owning submission's sample_id (e.g.
    a ring-trial site suffix). When the same on-disk sample is linked under
    more than one submission (a resubmission/re-run of the same isolate),
    the most recently completed one wins - every cross-submission
    aggregation should count one isolate once, not once per submission it
    happens to be linked to. Shared by the epidemiology cluster graph and
    the resistance-mechanism-by-species breakdown.

    Ring-trial submissions are excluded here by default, not just at the
    call sites: proficiency-testing specimens are the same reference strain
    shipped to multiple sites on purpose, which would otherwise read as a
    fabricated transmission cluster, geographic spread, and resistance-trend
    signal - mirrors the is_ring_trial=False filter already used in
    global_stats_service.py, gensurv_statistics_service.py and
    statistics_overview_service.py.

    ring_trial_only=True flips that to the complement: only ring-trial
    submissions. That "fabricated cluster" risk is the whole point there -
    the same specimen resequenced by independent sites landing in one
    near-zero-SNP cluster is the proficiency-test concordance signal itself,
    not noise to exclude. Backs the Epidemiology page's "Ring trial" scope."""
    report_rows = load_bactopia_report()
    base_qs = AnalysisResult.objects.filter(status="finished", submission__submission_type="gensurv")
    base_qs = (
        base_qs.filter(submission__is_ring_trial=True)
        if ring_trial_only
        else base_qs.exclude(submission__is_ring_trial=True)
    )
    rows = (
        base_qs
        .select_related("submission", "submission__user")
        .order_by("sample_id", "submission_id", "-id")
    )

    seen_pairs = set()
    samples: dict[str, dict] = {}
    for r in rows:
        pair_key = (r.sample_id, r.submission_id)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        try:
            root = _get_result_root_for_sample(r.submission, r.sample_id)
        except FileNotFoundError:
            continue

        file_sample_id = root.name
        existing = samples.get(file_sample_id)
        if existing and existing["completion_date"] and r.completion_date and existing["completion_date"] >= r.completion_date:
            continue

        # bactopia-report.tsv's own "sample" column matches the DB sample_id
        # for every ring-trial sample checked, not the on-disk/root.name
        # form - confirmed against real submission 27 data, so this lookup
        # intentionally uses r.sample_id, not file_sample_id.
        report = report_rows.get(r.sample_id)
        samples[file_sample_id] = {
            "sample_id": r.sample_id,
            "submission_id": r.submission_id,
            "submission": r.submission,
            "username": r.submission.user.username,
            "species": report.get("species") if report else None,
            "created_at": r.submission.created_at,
            "completion_date": r.completion_date,
            "root": root,
            "file_sample_id": file_sample_id,
        }
    return samples


def _all_finished_cluster_nodes(ring_trial_only: bool = False) -> dict[str, dict]:
    """Cluster-ready subset of _all_finished_gensurv_samples(): only samples
    with real snippy_st cluster_info, which is what the Union-Find needs."""
    nodes: dict[str, dict] = {}
    for file_sample_id, sample in _all_finished_gensurv_samples(ring_trial_only=ring_trial_only).items():
        cluster_info = _read_cluster_info(sample["root"], file_sample_id)
        if not cluster_info:
            continue
        nodes[file_sample_id] = {**sample, "cluster_info": cluster_info}
    return nodes


_RING_TRIAL_SUFFIX_RE = re.compile(r"(-FR|RV)$", re.IGNORECASE)
_RING_TRIAL_ID_RE = re.compile(r"^NRZ-?(.+)$", re.IGNORECASE)


def _normalize_ring_trial_specimen(sample_id: str) -> str:
    """Strips each lab's own ID suffix (SandraReuter's "-FR", mellmann's
    "RV") and normalizes to the shared "NRZ-xxxxx" form dlehmenk's bare IDs
    already use, so the same physical specimen lines up across labs
    regardless of who submitted it."""
    stripped = _RING_TRIAL_SUFFIX_RE.sub("", sample_id.strip())
    match = _RING_TRIAL_ID_RE.match(stripped)
    return f"NRZ-{match.group(1)}" if match else stripped


def _build_ring_trial_concordance() -> dict:
    """Per-specimen inter-lab concordance for the Ring trial proficiency
    panel: groups each lab's own copy of a reference specimen back together
    by normalized ID, then shows what each lab's own pipeline called it -
    species, MLST (GTDB scheme ST), key-resistance genes - side by side.
    This is a calls-agreement check, answerable today from each lab's own
    independently-run pipeline; unlike genomic cluster detection it needs no
    joint cross-batch snippy_st run."""
    samples = _all_finished_gensurv_samples(ring_trial_only=True)

    by_specimen: dict[str, dict[str, dict]] = {}
    labs: set[str] = set()
    for sample in samples.values():
        specimen = _normalize_ring_trial_specimen(sample["sample_id"])
        username = sample["username"]
        labs.add(username)
        key_resistance = _read_key_resistance(sample["root"], sample["file_sample_id"])
        by_specimen.setdefault(specimen, {})[username] = {
            "sample_id": sample["sample_id"],
            "submission_id": sample["submission_id"],
            "species": sample["species"],
            "st": _read_sequence_type(sample["root"], sample["file_sample_id"]),
            "genes": sorted({g["gene"] for g in key_resistance["genes"]}),
        }

    rows = []
    for specimen in sorted(by_specimen):
        calls = by_specimen[specimen]
        species_values = {c["species"] for c in calls.values() if c["species"]}
        st_values = {c["st"] for c in calls.values() if c["st"]}
        rows.append({
            "specimen": specimen,
            "labs": calls,
            "species_agree": len(species_values) <= 1,
            "st_agree": len(st_values) <= 1,
        })

    return {"labs": sorted(labs), "specimens": rows}


_chromosomal_mechanisms_cache = {"mtime": None, "rows": {}}


def _load_chromosomal_mechanisms() -> dict[str, dict]:
    """AMRGenSurv's own merge of AMRFinderPlus --organism point calls and
    Kleborate's porin-truncation detection (chromosomal_mechanisms.py),
    keyed by the on-disk/pipeline-invocation sample name - confirmed against
    real data to use that convention, unlike bactopia-report.tsv. This is a
    manually re-run analysis stage (see AMRGenSurv's own species/genome-size
    workflow), not regenerated per-submission, so samples submitted after
    this file was last produced won't appear here at all."""
    path = Path(getattr(settings, "CHROMOSOMAL_MECHANISMS_PATH", ""))
    if not path.exists():
        return {}

    mtime = path.stat().st_mtime
    if _chromosomal_mechanisms_cache["mtime"] == mtime:
        return _chromosomal_mechanisms_cache["rows"]

    rows: dict[str, dict] = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            sample = (row.get("sample") or "").strip()
            if sample:
                rows[sample] = {
                    "porin_status": (row.get("porin_status") or "").strip(),
                    "quinolone_mutations": (row.get("quinolone_mutations") or "").strip(),
                    "colistin_mutations": (row.get("colistin_mutations") or "").strip(),
                }

    _chromosomal_mechanisms_cache["mtime"] = mtime
    _chromosomal_mechanisms_cache["rows"] = rows
    return rows


def _carbapenem_mechanism(sample: dict) -> str:
    """Per the Epidemiology mockup's own scoping ("carbapenem resistance
    only"): "acquired" if a real carbapenemase gene is present (AMRFinderPlus
    Subclass CARBAPENEM - blaKPC/blaNDM/blaOXA-48 etc.), else "chromosomal"
    if porin loss was found (OmpK35/36 truncation etc., from the merge table
    above), else "undetermined" - which also covers samples that stage never
    covered at all, since there's no way to tell "tested, nothing found"
    apart from "never tested" without a real phenotypic AST result."""
    amr_rows = _read_amr_rows(sample["root"], sample["file_sample_id"])
    if any((row.get("subclass") or "").upper() == "CARBAPENEM" for row in amr_rows):
        return "acquired"
    chrom = _load_chromosomal_mechanisms().get(sample["file_sample_id"])
    if chrom and chrom["porin_status"] == "loss":
        return "chromosomal"
    return "undetermined"


def _build_resistance_mechanism_by_species(
    usernames: set[str] | None = None, ring_trial_only: bool = False
) -> list[dict]:
    """Per-species breakdown of carbapenem-resistance mechanism: % acquired
    (plasmid-mediated carbapenemase) vs. % chromosomal (porin loss) vs. %
    undetermined, across every finished isolate with a known species. When
    `usernames` is given, only isolates submitted by one of those users are
    counted (species rows with none of them simply don't appear)."""
    by_species: dict[str, Counter] = defaultdict(Counter)
    for sample in _all_finished_gensurv_samples(ring_trial_only=ring_trial_only).values():
        species = sample["species"]
        if not species:
            continue
        if usernames is not None and sample["username"] not in usernames:
            continue
        by_species[species][_carbapenem_mechanism(sample)] += 1

    results = []
    for species, counts in by_species.items():
        total = sum(counts.values())
        if total == 0:
            continue
        results.append({
            "species": species,
            "isolates": total,
            "acquired_pct": round(100 * counts["acquired"] / total, 1),
            "chromosomal_pct": round(100 * counts["chromosomal"] / total, 1),
            "undetermined_pct": round(100 * counts["undetermined"] / total, 1),
        })
    results.sort(key=lambda r: -r["isolates"])
    return results


def _build_epidemiology_clusters(ring_trial_only: bool = False) -> list[dict]:
    """Cross-submission near-neighbour clusters: connects every sample to
    its own cluster_members/nearest_sample (both already computed by
    snippy_st at a <=20-SNP cutoff), then groups into connected components.
    Each returned cluster spans >=2 distinct isolates, which may belong to
    different submissions and submitters.

    ring_trial_only=True restricts this to proficiency-testing submissions,
    where a cluster is the actual concordance signal: the same specimen,
    resequenced independently by each participating site, should land in
    one near-zero-SNP cluster spanning all of them."""
    nodes = _all_finished_cluster_nodes(ring_trial_only=ring_trial_only)
    uf = _UnionFind()
    edges: list[tuple[str, str, int | None]] = []

    for file_id, node in nodes.items():
        uf.find(file_id)
        info = node["cluster_info"]
        members = info["cluster_members"]
        nearest = info["nearest_sample"]
        nearest_snps = info["nearest_snps"]
        for m in members:
            if m in nodes:
                uf.union(file_id, m)
                # nearest_snps is only the measured distance to nearest_sample
                # specifically, not to every cluster_members entry - only
                # attribute it as this edge's weight when that's who it is.
                edges.append((file_id, m, nearest_snps if m == nearest else None))
        # Only trust nearest_sample as a cluster edge when it's actually
        # within the same <=20 SNP cutoff snippy_st used for cluster_members
        # itself - every sample has "a" nearest sample even when it's
        # thousands of SNPs away, and unioning on that unconditionally
        # chains unrelated isolates into one mega-cluster.
        if nearest and nearest in nodes and nearest not in members and nearest_snps is not None and nearest_snps <= 20:
            uf.union(file_id, nearest)
            edges.append((file_id, nearest, nearest_snps))

    groups: dict[str, list[str]] = defaultdict(list)
    for file_id in nodes:
        groups[uf.find(file_id)].append(file_id)

    clusters = []
    for member_ids in groups.values():
        if len(member_ids) < 2:
            continue
        members = [nodes[m] for m in member_ids]
        member_id_set = set(member_ids)

        group_labels = [m["cluster_info"]["group"] for m in members if m["cluster_info"]["group"]]
        group_label = Counter(group_labels).most_common(1)[0][0] if group_labels else None

        max_snps = None
        for a, b, snps in edges:
            if snps is not None and a in member_id_set and b in member_id_set:
                max_snps = snps if max_snps is None else max(max_snps, snps)

        usernames = {m["username"] for m in members}
        clusters.append({
            "group": group_label,
            "isolates": len(members),
            "submitters": len(usernames),
            "max_snps": max_snps,
            "first_seen": min(m["created_at"] for m in members).date().isoformat(),
            "usernames": sorted(usernames),
            "members": [
                {
                    "sample_id": m["sample_id"],
                    "submission_id": m["submission_id"],
                    "username": m["username"],
                    "species": m["species"],
                }
                for m in members
            ],
        })

    clusters.sort(key=lambda c: -c["isolates"])
    return clusters


class EpidemiologyClustersAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        scope = (request.query_params.get("scope") or "all").strip().lower()
        clusters = _build_epidemiology_clusters(ring_trial_only=(scope == "ring_trial"))
        if scope == "mine":
            clusters = [c for c in clusters if request.user.username in c["usernames"]]
        for c in clusters:
            c.pop("usernames", None)
        return Response({"clusters": clusters})


class EpidemiologyRingTrialConcordanceAPIView(APIView):
    """Specimen-level inter-lab concordance for Ring trial scope - available
    independent of the cross-batch snippy_st run that genomic cluster
    detection is waiting on."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_build_ring_trial_concordance())


class EpidemiologyResistanceMechanismAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        scope = (request.query_params.get("scope") or "all").strip().lower()
        ring_trial_only = scope == "ring_trial"
        usernames = {request.user.username} if scope == "mine" else None
        return Response({"species": _build_resistance_mechanism_by_species(usernames, ring_trial_only)})


_PLASMID_CONTIG_SUFFIX_RE = re.compile(r"_(\d+)$")


def _plasmid_mobile_elements_for_sample(sample: dict) -> list[dict]:
    """(gene, plasmid lineage) pairs for one isolate: AMRFinderPlus's own
    gene symbol, joined to tools/plasmid_mge/amr_mge_location_overview.tsv's
    plasmid-positive hits by contig+position (the two files use different
    contig-naming/padding conventions - "gnl|Bactopia|{sample}_{n}" vs
    "{sample}_{00n}" - but identical Start/Stop values, confirmed against
    real data), then tagged with pling's plasmid-lineage label
    (community/subcommunity, from one DCJ-indel clustering run across many
    samples' plasmids jointly - so the same label on two different isolates
    is a genuine claim of shared lineage, not coincidence - confirmed
    against the real pling run script). Both the pling file and a clean
    AMRFinderPlus-symbol match are only available for a minority of
    samples; returns [] rather than guessing when either is missing."""
    root = sample["root"]
    name = sample["file_sample_id"]
    mge_path = root / "tools" / "plasmid_mge" / "amr_mge_location_overview.tsv"
    pling_path = root / "tools" / "pling" / f"{name}.tsv"
    amr_path = root / "tools" / "amrfinderplus" / f"{name}.tsv"
    if not (mge_path.is_file() and mge_path.stat().st_size and pling_path.is_file() and pling_path.stat().st_size):
        return []

    symbol_by_position: dict[tuple, str] = {}
    if amr_path.is_file():
        with amr_path.open(newline="", encoding="utf-8", errors="replace") as handle:
            for row in csv.DictReader(handle, delimiter="\t"):
                m = _PLASMID_CONTIG_SUFFIX_RE.search(row.get("Contig id") or "")
                if not m:
                    continue
                key = (int(m.group(1)), (row.get("Start") or "").strip(), (row.get("Stop") or "").strip())
                symbol_by_position[key] = row.get("Element symbol", "")

    plasmid_type_by_contig: dict[str, str] = {}
    with pling_path.open(newline="", encoding="utf-8", errors="replace") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            plasmid_key = row.get("plasmid") or ""
            parts = plasmid_key.split("__", 1)
            contig = parts[1] if len(parts) == 2 else plasmid_key
            plasmid_type_by_contig[contig] = row.get("type") or ""

    results = []
    with mge_path.open(newline="", encoding="utf-8", errors="replace") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            contig = (row.get("Contig ID") or "").strip()
            if not contig:
                continue
            plasmid_type = plasmid_type_by_contig.get(contig)
            if not plasmid_type:
                continue
            m = _PLASMID_CONTIG_SUFFIX_RE.search(contig)
            key = (int(m.group(1)), (row.get("AMR Start") or "").strip(), (row.get("AMR End") or "").strip()) if m else None
            gene = symbol_by_position.get(key) if key else None
            if not gene:
                continue
            results.append({"gene": gene, "plasmid_type": plasmid_type})
    return results


def _build_plasmid_spread(
    usernames: set[str] | None = None, ring_trial_only: bool = False
) -> list[dict]:
    """Resistance genes carried on the same plasmid lineage (per pling's own
    joint clustering across isolates, not just a per-isolate replicon guess)
    appearing in more than one species or more than one submitter - direct
    evidence of horizontal spread, not just co-occurring resistance. When
    `usernames` is given, only groups that include at least one isolate from
    one of those users are kept (but every member isolate still shows, same
    as the cluster view's "mine" scope)."""
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for sample in _all_finished_gensurv_samples(ring_trial_only=ring_trial_only).values():
        for element in _plasmid_mobile_elements_for_sample(sample):
            groups[(element["gene"], element["plasmid_type"])].append(sample)

    results = []
    for (gene, plasmid_type), members in groups.items():
        species_set = {m["species"] for m in members if m["species"]}
        username_set = {m["username"] for m in members}
        if len(species_set) <= 1 and len(username_set) <= 1:
            continue
        if usernames is not None and not (username_set & usernames):
            continue
        results.append({
            "gene": gene,
            "plasmid_type": plasmid_type,
            "isolates": len(members),
            "species": sorted(species_set),
            "submitters": len(username_set),
            "members": [
                {
                    "sample_id": m["sample_id"],
                    "submission_id": m["submission_id"],
                    "username": m["username"],
                    "species": m["species"],
                }
                for m in members
            ],
        })
    results.sort(key=lambda r: -r["isolates"])
    return results


class EpidemiologyPlasmidSpreadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        scope = (request.query_params.get("scope") or "all").strip().lower()
        ring_trial_only = scope == "ring_trial"
        usernames = {request.user.username} if scope == "mine" else None
        return Response({"groups": _build_plasmid_spread(usernames, ring_trial_only)})


_KLEBORATE_VIRULENCE_LOCI = [
    ("klebsiella__ybst__Yersiniabactin", "ybt"),
    ("klebsiella__cbst__Colibactin", "clb"),
    ("klebsiella__abst__Aerobactin", "iuc"),
    ("klebsiella__smst__Salmochelin", "smo"),
    ("klebsiella__rmst__RmpADC", "rmp"),
]


def _read_kleborate_virulence(root: Path, sample_id: str) -> dict | None:
    """Kleborate's own virulence score (0-5), acquired-virulence loci, and
    acquired-resistance-class calls, all from the same tools/kleborate/
    {sample}.txt run _read_kleborate_typing already reads - kept as its own
    helper since it returns a different shape for the Epidemiology
    virulence-convergence table. Returns None for non-Klebsiella-pneumoniae-
    complex samples (Kleborate's own "Not Tested" sentinel) or when no
    virulence score was produced at all."""
    path = root / "tools" / "kleborate" / f"{sample_id}.txt"
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            row = next(reader, None)
    except StopIteration:
        return None
    if not row:
        return None

    def field(key):
        value = (row.get(key) or "").strip()
        return value if value and value not in ("Not Tested", "-") else None

    virulence_score_raw = field("klebsiella_pneumo_complex__virulence_score__virulence_score")
    if virulence_score_raw is None or not virulence_score_raw.isdigit():
        return None

    loci = [label for key, label in _KLEBORATE_VIRULENCE_LOCI if field(key)]
    # Kleborate's own species call, not GTDB-Tk's - confirmed against real
    # data that these can disagree (one real sample: GTDB-Tk says
    # Escherichia coli, Kleborate says Klebsiella pneumoniae "strong" match
    # - and Kleborate only produces real virulence/ST data, not "Not
    # Tested", when it believes a sample is in the K. pneumoniae complex).
    # Using GTDB-Tk's label here would mislabel exactly the rows this table
    # cares most about.
    species = field("enterobacterales__species__species")

    resistance_present = []
    carb = field("klebsiella_pneumo_complex__amr__Bla_Carb_acquired")
    esbl = field("klebsiella_pneumo_complex__amr__Bla_ESBL_acquired")
    col = field("klebsiella_pneumo_complex__amr__Col_acquired")
    if carb:
        resistance_present.append(f"Carbapenem ({carb})")
    if esbl:
        resistance_present.append(f"ESBL ({esbl})")
    if col:
        resistance_present.append(f"Colistin ({col})")

    return {
        "species": species,
        "st": field("klebsiella_pneumo_complex__mlst__ST"),
        "virulence_score": int(virulence_score_raw),
        "loci": loci,
        "resistance_present": resistance_present,
    }


def _build_virulence_convergence(
    usernames: set[str] | None = None, ring_trial_only: bool = False
) -> list[dict]:
    """Per (species, Kleborate ST) group: the highest-virulence-score
    isolate's profile (score 0-5, acquired-virulence loci, acquired-
    resistance classes present), plus isolate count - a convergence watch
    list ARS has no equivalent of, since it does no virulence genotyping at
    all. Only isolates with a nonzero virulence score are counted, since
    this table is specifically about virulence convergence, not a general
    per-ST census. When `usernames` is given, only groups that include at
    least one isolate from one of those users are kept (full group
    membership still shows, same as the cluster and plasmid-spread views)."""
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for sample in _all_finished_gensurv_samples(ring_trial_only=ring_trial_only).values():
        virulence = _read_kleborate_virulence(sample["root"], sample["file_sample_id"])
        if not virulence or not virulence["virulence_score"]:
            continue
        species = virulence["species"] or "Unknown species"
        st = virulence["st"] or "Unknown ST"
        groups[(species, st)].append({**sample, "virulence": virulence})

    results = []
    for (species, st), members in groups.items():
        username_set = {m["username"] for m in members}
        if usernames is not None and not (username_set & usernames):
            continue
        best = max(members, key=lambda m: m["virulence"]["virulence_score"])
        results.append({
            "species": species,
            "st": st,
            "virulence_score": best["virulence"]["virulence_score"],
            "loci": best["virulence"]["loci"],
            "resistance_present": best["virulence"]["resistance_present"],
            "isolates": len(members),
            "members": [
                {
                    "sample_id": m["sample_id"],
                    "submission_id": m["submission_id"],
                    "username": m["username"],
                    "species": m["virulence"]["species"],
                }
                for m in members
            ],
        })
    results.sort(key=lambda r: (-r["virulence_score"], -r["isolates"]))
    return results


class EpidemiologyVirulenceConvergenceAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        scope = (request.query_params.get("scope") or "all").strip().lower()
        ring_trial_only = scope == "ring_trial"
        usernames = {request.user.username} if scope == "mine" else None
        return Response({"groups": _build_virulence_convergence(usernames, ring_trial_only)})


_RESISTANCE_TREND_CLASSES = ["Carbapenem", "Beta-lactam", "Fluoroquinolone", "Aminoglycoside"]


def _resistance_trend_bucket_flags(amr_rows: list[dict]) -> dict[str, bool]:
    """Which of the 4 headline drug classes this isolate has >=1 acquired
    AMRFinderPlus gene for - independent flags, not mutually exclusive (a
    gene's own Class can legitimately span two of them, e.g. the real
    "AMINOGLYCOSIDE/QUINOLONE" Class value)."""
    flags = {name: False for name in _RESISTANCE_TREND_CLASSES}
    for row in amr_rows:
        subclass = (row.get("subclass") or "").upper()
        cls = (row.get("class") or "").upper()
        if subclass == "CARBAPENEM":
            flags["Carbapenem"] = True
        elif cls == "BETA-LACTAM":
            flags["Beta-lactam"] = True
        if "QUINOLONE" in cls:
            flags["Fluoroquinolone"] = True
        if "AMINOGLYCOSIDE" in cls:
            flags["Aminoglycoside"] = True
    return flags


def _calendar_months(keys) -> list[str]:
    """Continuous "YYYY-MM" month list spanning min(keys)..max(keys), same
    gap-filling convention as gensurv_statistics_service's own
    _calendar_months (kept local rather than cross-imported, per this
    page's own established convention of not reaching into services/*.py)."""
    if not keys:
        return []
    year, month = map(int, min(keys).split("-"))
    months = []
    while f"{year:04d}-{month:02d}" <= max(keys):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def _build_resistance_rate_trend(
    usernames: set[str] | None = None, ring_trial_only: bool = False
) -> dict:
    """% of finished isolates with an acquired resistance gene for each of 4
    headline drug classes, by the month their submission was uploaded (same
    created_at convention the Statistics page's own uploads-over-time chart
    uses). Unlike the sections above, RKI's own AntibioResDE tool already
    shows a comparable per-class rate view from phenotypic antibiogram data
    - this one is supporting context, not a genomic-only signal."""
    totals: dict[str, int] = defaultdict(int)
    hits: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for sample in _all_finished_gensurv_samples(ring_trial_only=ring_trial_only).values():
        if usernames is not None and sample["username"] not in usernames:
            continue
        # Skip isolates whose AMRFinderPlus file isn't reachable at all
        # (confirmed against real data: a whole submission can have a
        # one-level-too-shallow result_directory, making every per-tool
        # read come back empty) - counting those as "0% resistant" would
        # misreport a data gap as a real finding.
        amr_path = sample["root"] / "tools" / "amrfinderplus" / f"{sample['file_sample_id']}.tsv"
        if not amr_path.is_file():
            continue
        month = sample["created_at"].strftime("%Y-%m")
        totals[month] += 1
        amr_rows = _read_amr_rows(sample["root"], sample["file_sample_id"])
        for name, present in _resistance_trend_bucket_flags(amr_rows).items():
            if present:
                hits[month][name] += 1

    months = _calendar_months(totals.keys())
    series = [
        {
            "class": name,
            "points": [
                {
                    "month": month,
                    # None (not 0.0) for months with no finished isolates at
                    # all - the real upload cadence is bursty with several
                    # zero-submission months, and a flat 0% there would
                    # misleadingly read as "no resistance that month".
                    "pct": round(100 * hits[month][name] / totals[month], 1) if totals.get(month) else None,
                }
                for month in months
            ],
        }
        for name in _RESISTANCE_TREND_CLASSES
    ]
    return {"months": months, "series": series, "totals": {m: totals[m] for m in months}}


class EpidemiologyResistanceTrendAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        scope = (request.query_params.get("scope") or "all").strip().lower()
        ring_trial_only = scope == "ring_trial"
        usernames = {request.user.username} if scope == "mine" else None
        return Response(_build_resistance_rate_trend(usernames, ring_trial_only))


def _build_geographic_spread(
    mode: str,
    cluster_index: int | None,
    usernames: set[str] | None = None,
    ring_trial_only: bool = False,
) -> dict:
    """Per-location breakdown for the Geographic spread map, grouped by
    (city, postal_code, state, country) the same way global_stats_service's
    own map_location_counts is grouped, so the frontend can reuse that map's
    rendering as-is. Two modes: "resistant" = % of isolates at each location
    with >=1 key-resistance gene (the ARS-overlap view); "cluster" = isolate
    counts at each location restricted to one specific cluster's members
    (the genomic-only view - ARS has no equivalent, since it can't know
    these isolates share a strain). cluster_index selects into
    _build_epidemiology_clusters()'s own sort order.

    ring_trial_only=True has no meaningful location at all - the submitting
    lab's address isn't epidemiology, and the real patient-city origin is
    withheld by design to keep the proficiency test blind - so this just
    returns an empty map rather than plotting anything."""
    if ring_trial_only:
        return {"mode": mode, "cluster_label": None, "locations": []}

    samples = _all_finished_gensurv_samples(ring_trial_only=ring_trial_only)

    member_keys = None
    cluster_label = None
    if mode == "cluster":
        clusters = _build_epidemiology_clusters(ring_trial_only=ring_trial_only)
        if cluster_index is None or not (0 <= cluster_index < len(clusters)):
            return {"mode": mode, "cluster_label": None, "locations": []}
        cluster = clusters[cluster_index]
        cluster_label = cluster["group"]
        member_keys = {(m["sample_id"], m["submission_id"]) for m in cluster["members"]}

    location_lookup_cache: dict[int, dict] = {}
    counter: dict[tuple, dict] = {}

    for sample in samples.values():
        if usernames is not None and sample["username"] not in usernames:
            continue
        if mode == "cluster" and (sample["sample_id"], sample["submission_id"]) not in member_keys:
            continue

        submission = sample["submission"]
        loc_lookup = location_lookup_cache.get(submission.id)
        if loc_lookup is None:
            loc_lookup = _sample_location_lookup(submission)
            location_lookup_cache[submission.id] = loc_lookup
        loc = loc_lookup.get(sample["sample_id"])
        if not loc or not any(loc.values()):
            continue

        key = (loc.get("city") or "", loc.get("postal_code") or "", loc.get("state") or "", loc.get("country") or "")
        entry = counter.get(key)
        if entry is None:
            entry = counter[key] = {
                "city": loc.get("city"),
                "postal_code": loc.get("postal_code"),
                "state": loc.get("state"),
                "country": loc.get("country"),
                "count": 0,
                "resistant_count": 0,
            }
        entry["count"] += 1
        if mode == "resistant":
            key_resistance = _read_key_resistance(sample["root"], sample["file_sample_id"])
            if key_resistance["genes"]:
                entry["resistant_count"] += 1

    locations = []
    for entry in counter.values():
        row = dict(entry)
        if mode == "resistant":
            row["pct_resistant"] = round(100 * entry["resistant_count"] / entry["count"], 1)
        else:
            row.pop("resistant_count", None)
        locations.append(row)
    locations.sort(key=lambda r: -r["count"])

    return {"mode": mode, "cluster_label": cluster_label, "locations": locations}


class EpidemiologyGeographicSpreadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        scope = (request.query_params.get("scope") or "all").strip().lower()
        ring_trial_only = scope == "ring_trial"
        usernames = {request.user.username} if scope == "mine" else None

        mode = (request.query_params.get("mode") or "resistant").strip().lower()
        if mode not in ("resistant", "cluster"):
            mode = "resistant"

        cluster_index = None
        if mode == "cluster":
            try:
                cluster_index = int(request.query_params.get("cluster_index"))
            except (TypeError, ValueError):
                cluster_index = None

        return Response(_build_geographic_spread(mode, cluster_index, usernames, ring_trial_only))


class SubmissionSampleResultFilesAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id: int, sample_id: str):
        submission = get_object_or_404(Submission, id=submission_id)

        try:
            root = _get_result_root_for_sample(submission, sample_id)
        except FileNotFoundError as exc:
            return Response({"detail": str(exc)}, status=404)

        def sort_key(item: Path):
            name_lower = item.name.lower()
            priority = PIPELINE_STAGE_PRIORITY.get(name_lower, len(PIPELINE_STAGE_ORDER))
            return (item.is_file(), priority, name_lower)

        def build_tree(directory: Path):
            nodes = []
            children = sorted(directory.iterdir(), key=sort_key)
            for child in children:
                rel_path = child.relative_to(root).as_posix()
                node = {
                    "name": child.name,
                    "path": rel_path,
                    "type": "directory" if child.is_dir() else "file",
                }
                if child.is_dir():
                    node["children"] = build_tree(child)
                else:
                    node["size"] = child.stat().st_size
                nodes.append(node)
            return nodes

        return Response(
            {
                "submission_id": submission.id,
                "sample_id": sample_id,
                "result_root": root.name,
                "tree": build_tree(root),
            }
        )


class SubmissionSampleResultFileContentAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id: int, sample_id: str):
        submission = get_object_or_404(Submission, id=submission_id)

        relative_path = (request.query_params.get("path") or "").strip()
        if not relative_path:
            return Response({"detail": "Query parameter 'path' is required."}, status=400)

        try:
            root = _get_result_root_for_sample(submission, sample_id)
            file_path = _safe_result_file_path(root, relative_path)
        except FileNotFoundError as exc:
            return Response({"detail": str(exc)}, status=404)
        except ValueError:
            return Response({"detail": "Invalid file path."}, status=400)

        if not file_path.exists() or not file_path.is_file():
            return Response({"detail": "File not found."}, status=404)

        extension = file_path.suffix.lower()
        if extension in PREVIEWABLE_RESULT_FILE_EXTENSIONS:
            file_size = file_path.stat().st_size
            if file_size > MAX_PREVIEW_BYTES:
                return Response(
                    {
                        "detail": "File is too large to preview in browser.",
                        "download_only": True,
                    },
                    status=413,
                )

            with file_path.open("r", encoding="utf-8", errors="replace") as handle:
                content = handle.read()

            mime_type = mimetypes.guess_type(file_path.name)[0] or "text/plain"
            return Response(
                {
                    "mode": "preview",
                    "name": file_path.name,
                    "path": file_path.relative_to(root).as_posix(),
                    "extension": extension,
                    "mime_type": mime_type,
                    "content": content,
                }
            )

        return FileResponse(
            file_path.open("rb"),
            as_attachment=True,
            filename=file_path.name,
        )


class SubmissionStatisticsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id: int):
        submission = get_object_or_404(Submission, id=submission_id)

        # Keep lightweight compatibility summary fields
        fastq_files = UploadedFile.objects.filter(submission=submission, file_type="fastq")
        sample_ids = sorted(set(f.sample_id for f in fastq_files if f.sample_id))

        # Count antibiotics files
        antibiotics_files = UploadedFile.objects.filter(
            submission=submission,
            file_type__in=["antibiotics_raw", "antibiotics_cleaned"]
        )

        metadata_statistics = submission.metadata_statistics or {}

        return Response({
            "submission_id": submission.id,
            "username": submission.user.username,
            "created_at": submission.created_at,
            "submission_type": submission.submission_type,
            "is_bulk_upload": submission.is_bulk_upload,
            "metadata_statistics": metadata_statistics,
            "total_samples": len(sample_ids),
            "sample_ids": sample_ids,
            "total_fastq_files": fastq_files.count(),
            "total_antibiotics_files": antibiotics_files.count(),
        })


class GlobalStatisticsAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        if request.query_params.get("type") == "cogdat-lineage-snapshot":
            import json
            snapshot = Path(settings.MEDIA_ROOT) / "statistics" / "cogdat_lineages.json"
            try:
                with snapshot.open(encoding="utf-8") as source:
                    return Response(json.load(source))
            except FileNotFoundError:
                return Response({"detail": "The lineage chart has not been published yet."}, status=404)
        project = request.query_params.get("type") or "all"
        if project not in {"all", "gensurv", "num-sar_norovirus", "cogdat"}:
            return Response({"detail": "Unknown statistics type."}, status=400)
        snapshot = StatisticsSnapshot.objects.filter(singleton_key=1).first()
        if not snapshot or project not in snapshot.payload:
            return Response({"detail": "Statistics have not been initialized. Run backfill_statistics --all."}, status=503)
        return Response(snapshot.payload[project])
