"""Serializers for quality certificates."""

import hashlib
import uuid
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from rest_framework import serializers

from .models import Certificate, QualityInspection

#: File types we accept, and the signature bytes that must match.
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB

SIGNATURES = (
    (b"%PDF", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"GIF87a", ".gif"),
    (b"GIF89a", ".gif"),
    (b"II*\x00", ".tif"),
    (b"MM\x00*", ".tif"),
)


def sniff_content_type(content: bytes) -> str:
    """Return a media type from the file's own bytes, not its name."""
    if content.startswith(b"%PDF"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"GIF87a") or content.startswith(b"GIF89a"):
        return "image/gif"
    if content.startswith(b"II*\x00") or content.startswith(b"MM\x00*"):
        return "image/tiff"
    return ""


def _signature_matches(content: bytes) -> bool:
    return any(content.startswith(signature) for signature, _ in SIGNATURES)


class CertificateSerializer(serializers.ModelSerializer):
    """Read representation of a certificate."""

    batch_code = serializers.CharField(source="batch.batch_code", read_only=True)
    issued_by = serializers.SerializerMethodField()
    certificate_file = serializers.SerializerMethodField()
    status_label = serializers.CharField(
        source="get_status_display", read_only=True
    )
    certificate_type_label = serializers.CharField(
        source="get_certificate_type_display", read_only=True
    )

    class Meta:
        model = Certificate
        fields = (
            "id",
            "batch_code",
            "certificate_type",
            "certificate_type_label",
            "issue_date",
            "issued_by",
            "organization",
            "certificate_file",
            "original_name",
            "content_type",
            "size_bytes",
            "sha256",
            "status",
            "status_label",
            "metadata",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_issued_by(self, obj):
        return {
            "id": obj.issued_by_id,
            "email": obj.issued_by.email,
            "role": obj.issued_by.role,
        }

    def get_certificate_file(self, obj):
        # Only the storage basename is exposed, never a filesystem path.
        return Path(obj.storage_path).name if obj.storage_path else ""


class CertificateCreateSerializer(serializers.Serializer):
    """Validate and store an uploaded certificate file."""

    certificate_type = serializers.ChoiceField(
        choices=Certificate.CertificateType.choices
    )
    issue_date = serializers.DateField()
    file = serializers.FileField()
    organization = serializers.CharField(
        required=False, allow_blank=True, max_length=150
    )
    metadata = serializers.JSONField(required=False)

    def validate_file(self, value):
        if value.size == 0:
            raise serializers.ValidationError("The uploaded file is empty.")
        if value.size > MAX_UPLOAD_BYTES:
            raise serializers.ValidationError(
                f"Files larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB "
                "are not accepted."
            )

        suffix = Path(value.name or "").suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise serializers.ValidationError(
                "Unsupported file type. Upload a PDF or an image."
            )

        head = value.read(16)
        value.seek(0)
        if not _signature_matches(head):
            raise serializers.ValidationError(
                "The file content does not match a supported PDF or image."
            )
        return value

    def create(self, validated_data):
        batch = self.context["batch"]
        actor = self.context["request"].user
        uploaded = validated_data.pop("file")
        content = uploaded.read()
        sha256 = hashlib.sha256(content).hexdigest()
        suffix = Path(uploaded.name).suffix.lower()
        content_type = sniff_content_type(content)

        storage_path = default_storage.save(
            f"certificates/{batch.batch_code}/{uuid.uuid4().hex}{suffix}",
            ContentFile(content),
        )

        return Certificate.objects.create(
            batch=batch,
            issued_by=actor,
            organization=validated_data.get("organization")
            or actor.organization,
            certificate_type=validated_data["certificate_type"],
            issue_date=validated_data["issue_date"],
            metadata=validated_data.get("metadata") or {},
            storage_path=storage_path,
            original_name=uploaded.name,
            content_type=content_type,
            size_bytes=len(content),
            sha256=sha256,
            status=Certificate.Status.PENDING,
        )


class QualityInspectionSerializer(serializers.ModelSerializer):
    batch_code = serializers.CharField(source="batch.batch_code", read_only=True)
    inspector = serializers.SerializerMethodField()

    class Meta:
        model = QualityInspection
        fields = (
            "id", "batch_code", "inspector", "inspection_type", "result",
            "evidence_hash", "details", "blockchain_tx_id", "blockchain_status",
            "created_at",
        )
        read_only_fields = fields

    def get_inspector(self, obj):
        return {"id": obj.inspector_id, "email": obj.inspector.email}


class QualityInspectionCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = QualityInspection
        fields = ("inspection_type", "result", "evidence_hash", "details")
        extra_kwargs = {"evidence_hash": {"required": False, "allow_blank": True}}

    def validate_evidence_hash(self, value):
        if value and (
            len(value) != 64
            or any(character not in "0123456789abcdefABCDEF" for character in value)
        ):
            raise serializers.ValidationError("Provide a 64-character SHA-256 hex digest.")
        return value.lower()
