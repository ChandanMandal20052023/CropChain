from django.urls import path

from . import views

urlpatterns = [
    path(
        "inspections/<int:inspection_id>/submit/",
        views.QualityInspectionSubmitView.as_view(),
        name="inspection-submit",
    ),
    path(
        "batches/<str:batch_code>/inspections/",
        views.BatchInspectionListCreate.as_view(),
        name="batch-inspections",
    ),
    # Certificates for a specific batch.
    path(
        "batches/<str:batch_code>/certificates/",
        views.BatchCertificateListCreate.as_view(),
        name="batch-certificates",
    ),
    # Verify an uploaded certificate by its stored hash.
    path(
        "certificates/<int:pk>/verify/",
        views.CertificateVerifyView.as_view(),
        name="certificate-verify",
    ),
    # Download the stored certificate bytes.
    path(
        "certificates/<int:pk>/file/",
        views.CertificateFileView.as_view(),
        name="certificate-file",
    ),
]
