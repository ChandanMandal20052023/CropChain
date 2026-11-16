"""Tests for certificate upload, download and verification."""

import hashlib
import shutil
import tempfile
from datetime import date
from decimal import Decimal

from django.core.files.storage import default_storage
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.batches.models import Batch
from apps.farms.models import Farm

from .models import Certificate

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class CertificateAPITestCase(APITestCase):
    password = "InitialPass!234"

    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix="cropchain-test-media-")
        self.addCleanup(shutil.rmtree, self.media_root, True)
        self.override = override_settings(MEDIA_ROOT=self.media_root)
        self.override.enable()
        self.addCleanup(self.override.disable)

        self.admin = User.objects.create_superuser(
            email="root@example.com", password=self.password
        )
        self.farmer = User.objects.create_user(
            email="farmer@example.com",
            password=self.password,
            role=User.Role.FARMER,
            is_verified=True,
            organization="Green Fields Co-op",
        )
        self.other_farmer = User.objects.create_user(
            email="other@example.com",
            password=self.password,
            role=User.Role.FARMER,
            is_verified=True,
        )
        self.farm = Farm.objects.create(
            owner=self.farmer, name="Green Fields", region="Oyo"
        )
        self.batch = Batch.objects.create(
            farm=self.farm,
            created_by=self.farmer,
            crop_name="Maize",
            quantity=Decimal("100.00"),
            harvest_date=date(2026, 6, 1),
        )

    def authenticate(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def upload(self, content=PNG_BYTES, filename="cert.png"):
        from django.core.files.uploadedfile import SimpleUploadedFile

        upload = SimpleUploadedFile(filename, content, content_type="image/png")
        return self.client.post(
            reverse("batch-certificates", args=[self.batch.batch_code]),
            {
                "certificate_type": "certificate_of_origin",
                "issue_date": "2026-06-01",
                "file": upload,
            },
            format="multipart",
        )

    def test_owner_can_upload_and_read_back_the_certificate(self):
        self.authenticate(self.farmer)

        response = self.upload()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            response.data["sha256"], hashlib.sha256(PNG_BYTES).hexdigest()
        )
        self.assertEqual(response.data["content_type"], "image/png")
        self.assertEqual(response.data["size_bytes"], len(PNG_BYTES))
        self.assertEqual(response.data["organization"], "Green Fields Co-op")
        self.assertEqual(response.data["status"], Certificate.Status.PENDING)

        cert = Certificate.objects.get(pk=response.data["id"])
        self.assertTrue(cert.storage_path)

        download = self.client.get(
            reverse("certificate-file", args=[cert.pk])
        )
        self.assertEqual(download.status_code, status.HTTP_200_OK)
        self.assertEqual(download["Content-Type"], "image/png")
        self.assertEqual(
            b"".join(download.streaming_content), PNG_BYTES
        )

    def test_verification_detects_a_tampered_file(self):
        self.authenticate(self.farmer)
        cert_id = self.upload().data["id"]
        cert = Certificate.objects.get(pk=cert_id)

        with default_storage.open(cert.storage_path, "wb") as handle:
            handle.write(b"\x89PNG\r\n\x1a\nTAMPERED")

        response = self.client.post(
            reverse("certificate-verify", args=[cert.pk])
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["verified"])
        cert.refresh_from_db()
        self.assertEqual(cert.status, Certificate.Status.FAILED)

        response = self.client.post(
            reverse("certificate-verify", args=[cert.pk])
        )
        cert.refresh_from_db()
        self.assertEqual(cert.status, Certificate.Status.FAILED)
        self.assertFalse(response.data["verified"])

    def test_untampered_file_verifies(self):
        self.authenticate(self.farmer)
        cert_id = self.upload().data["id"]

        response = self.client.post(
            reverse("certificate-verify", args=[cert_id])
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["verified"])
        self.assertEqual(response.data["status"], "Verified")

    def test_binary_content_is_rejected(self):
        self.authenticate(self.farmer)

        response = self.upload(content=b"not a real pdf", filename="fake.pdf")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("file", response.data)

    def test_unrelated_farmer_cannot_upload_or_read(self):
        self.authenticate(self.farmer)
        cert_id = self.upload().data["id"]

        self.authenticate(self.other_farmer)

        response = self.upload()
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        response = self.client.get(
            reverse("certificate-file", args=[cert_id])
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_certificate_list_is_scoped_to_the_batch(self):
        self.authenticate(self.farmer)
        self.upload()

        response = self.client.get(
            reverse("batch-certificates", args=[self.batch.batch_code])
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
