from django.urls import path

from . import views

urlpatterns = [
    path(
        "public/track/<str:batch_code>/qr/",
        views.BatchPublicQRView.as_view(),
        name="public-track-qr",
    ),
    # Public batch passport / QR tracking endpoint.
    path(
        "public/track/<str:batch_code>/",
        views.BatchPublicTrackView.as_view(),
        name="public-track",
    ),
]
