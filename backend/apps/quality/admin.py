from django.contrib import admin

from .models import Certificate, QualityInspection


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = ("batch", "certificate_type", "issued_by", "status", "created_at")
    list_filter = ("status", "certificate_type", "created_at")
    search_fields = ("batch__batch_code", "issued_by__email", "sha256")


@admin.register(QualityInspection)
class QualityInspectionAdmin(admin.ModelAdmin):
    list_display = (
        "batch", "inspector", "inspection_type", "result",
        "blockchain_status", "created_at",
    )
    list_filter = ("result", "blockchain_status", "inspection_type")
    search_fields = ("batch__batch_code", "inspector__email", "evidence_hash")
