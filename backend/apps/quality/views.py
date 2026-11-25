"""API views for quality inspection and certificate management."""

import hashlib
import logging
import mimetypes

from django.core.files.storage import storages
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access import (
    can_issue_certificate,
    can_view_all_records,
    can_view_batch,
    is_verified_inspector,
    visible_batches,
)
from apps.accounts.permissions import IsVerified, role_required
from apps.audit.models import AuditLog
from apps.batches.models import Batch

from .models import Certificate, QualityInspection
from .serializers import (
    CertificateCreateSerializer,
    CertificateSerializer,
    QualityInspectionCreateSerializer,
    QualityInspectionSerializer,
)

logger = logging.getLogger(__name__)


def visible_certificates(user):
    """Certificates attached to batches the user may read, or their own."""
    queryset = Certificate.objects.all()
    if can_view_all_records(user):
        return queryset
    return queryset.filter(
        Q(issued_by=user)
        | Q(batch__in=visible_batches(user))
    ).distinct()


def _get_visible_certificate(user, pk):
    return get_object_or_404(
        visible_certificates(user).select_related(
            "batch", "batch__farm", "batch__created_by", "issued_by"
        ),
        pk=pk,
    )


class BatchCertificateListCreate(generics.ListCreateAPIView):
    """List or upload certificates for a batch."""

    permission_classes = [IsVerified]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    pagination_class = None

    def get_batch(self):
        if not hasattr(self, "_batch"):
            batch = get_object_or_404(
                Batch.objects.select_related(
                    "farm", "farm__owner", "created_by"
                ),
                batch_code=self.kwargs["batch_code"],
            )
            if not can_view_batch(self.request.user, batch):
                raise Http404
            self._batch = batch
        return self._batch

    def get_queryset(self):
        return Certificate.objects.filter(batch=self.get_batch()).select_related(
            "batch", "issued_by"
        )

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CertificateCreateSerializer
        return CertificateSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["batch"] = self.get_batch()
        return context

    def create(self, request, *args, **kwargs):
        batch = self.get_batch()
        if not can_issue_certificate(request.user, batch):
            raise PermissionDenied(
                "Only the batch owner, an inspector, or an administrator "
                "may attach a certificate."
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        certificate = serializer.save()

        AuditLog.objects.log_safe(
            request=request,
            actor=request.user,
            action="quality.certificate.created",
            entity_type="batch",
            entity_id=batch.batch_code,
            metadata={
                "certificate_id": certificate.pk,
                "certificate_type": certificate.certificate_type,
                "sha256": certificate.sha256,
            },
        )

        return Response(
            CertificateSerializer(certificate).data,
            status=status.HTTP_201_CREATED,
        )


class CertificateFileView(APIView):
    """Download the stored certificate bytes as a file response."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        cert = _get_visible_certificate(request.user, pk)

        if not cert.storage_path:
            return Response(
                {"detail": "No certificate file is stored."},
                status=status.HTTP_404_NOT_FOUND,
            )

        storage = storages["default"]
        if not storage.exists(cert.storage_path):
            return Response(
                {"detail": "The certificate file is no longer available."},
                status=status.HTTP_404_NOT_FOUND,
            )

        content_type = (
            cert.content_type
            or mimetypes.guess_type(cert.original_name or "certificate.pdf")[0]
            or "application/octet-stream"
        )
        filename = cert.original_name or f"certificate-{cert.pk}"
        try:
            handle = storage.open(cert.storage_path, "rb")
        except FileNotFoundError:
            return Response(
                {"detail": "The certificate file is no longer available."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return FileResponse(
            handle,
            as_attachment=True,
            filename=filename,
            content_type=content_type,
        )


class CertificateVerifyView(APIView):
    """Verify a certificate by recomputing the SHA-256 of its stored file."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        cert = _get_visible_certificate(request.user, pk)

        allowed = (
            request.user.is_admin_role
            or cert.issued_by_id == request.user.id
            or is_verified_inspector(request.user)
            or cert.batch.created_by_id == request.user.id
            or cert.batch.farm.owner_id == request.user.id
        )
        if not allowed:
            raise PermissionDenied(
                "Only the issuer, the batch owner, an inspector, or an "
                "administrator may verify this certificate."
            )

        if not cert.storage_path or not cert.sha256:
            return Response(
                {"detail": "This certificate has no stored file to verify."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        storage = storages["default"]
        try:
            with storage.open(cert.storage_path, "rb") as handle:
                actual_hash = hashlib.sha256(handle.read()).hexdigest()
        except FileNotFoundError:
            cert.status = Certificate.Status.FAILED
            cert.save(update_fields=["status", "updated_at"])
            return Response(
                {
                    "detail": "The stored certificate file is no longer "
                    "available.",
                    "verified": False,
                    "status": cert.status,
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        verified = actual_hash == cert.sha256
        cert.status = (
            Certificate.Status.VERIFIED
            if verified
            else Certificate.Status.FAILED
        )
        cert.save(update_fields=["status", "updated_at"])

        AuditLog.objects.log_safe(
            request=request,
            actor=request.user,
            action="quality.certificate.verified",
            entity_type="certificate",
            entity_id=cert.pk,
            metadata={"verified": verified},
        )

        return Response(
            {
                "cert_id": cert.pk,
                "certificate_type": cert.certificate_type,
                "verified": verified,
                "stored_sha256": cert.sha256,
                "actual_sha256": actual_hash,
                "status": cert.get_status_display(),
            },
            status=status.HTTP_200_OK,
        )


class BatchInspectionListCreate(generics.ListCreateAPIView):
    """List scoped inspection reports or record one as a verified inspector."""

    pagination_class = None

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsVerified(), role_required("inspector", "admin")()]

    def get_batch(self):
        batch = get_object_or_404(
            Batch.objects.select_related("farm", "created_by"),
            batch_code=self.kwargs["batch_code"],
        )
        if not can_view_batch(self.request.user, batch):
            raise Http404
        return batch

    def get_queryset(self):
        return QualityInspection.objects.filter(batch=self.get_batch()).select_related(
            "batch", "inspector"
        )

    def get_serializer_class(self):
        if self.request.method == "POST":
            return QualityInspectionCreateSerializer
        return QualityInspectionSerializer

    def create(self, request, *args, **kwargs):
        batch = self.get_batch()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        inspection = serializer.save(batch=batch, inspector=request.user)

        from apps.blockchain.service import submit_quality_inspection

        submit_quality_inspection(inspection)
        inspection.refresh_from_db()
        return Response(
            QualityInspectionSerializer(inspection).data,
            status=status.HTTP_201_CREATED,
        )


class QualityInspectionSubmitView(APIView):
    """Retry a saved inspection intent without accepting a caller identity."""

    permission_classes = [IsAuthenticated]

    def post(self, request, inspection_id):
        inspection = get_object_or_404(
            QualityInspection.objects.select_related("batch", "inspector"),
            pk=inspection_id,
        )
        if not (request.user.is_admin_role or inspection.inspector_id == request.user.pk):
            raise PermissionDenied("Only the inspector or an administrator may retry it.")
        from apps.blockchain.service import submit_quality_inspection

        tx = submit_quality_inspection(inspection)
        inspection.refresh_from_db()
        return Response(
            {
                "inspection_id": inspection.pk,
                "tx_id": tx.tx_id,
                "status": tx.status,
                "blockchain_status": inspection.blockchain_status,
            },
            status=status.HTTP_202_ACCEPTED,
        )
