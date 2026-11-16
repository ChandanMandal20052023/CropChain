"""Tests for audit logging and the audit API."""

from unittest.mock import patch

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User

from .models import AuditLog


class _FakeRequest:
    def __init__(self, meta=None):
        self.META = meta or {}


class AuditLoggingTests(APITestCase):
    password = "InitialPass!234"

    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="root@example.com", password=self.password
        )
        self.actor = User.objects.create_user(
            email="actor@example.com", password=self.password
        )

    def authenticate(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_log_works_without_geoip_configuration(self):
        entry = AuditLog.objects.log(
            request=_FakeRequest({"REMOTE_ADDR": "203.0.113.9"}),
            actor=self.actor,
            action="test.action",
            entity_type="batch",
            entity_id="BATCH-1",
            note="ok",
        )

        self.assertEqual(entry.action, "test.action")
        self.assertEqual(entry.ip_address, "203.0.113.9")
        self.assertTrue(entry.request_id)
        self.assertEqual(entry.metadata, {"note": "ok"})

    def test_invalid_ip_does_not_break_logging(self):
        entry = AuditLog.objects.log(
            request=_FakeRequest({"HTTP_X_FORWARDED_FOR": "not-an-ip"}),
            actor=self.actor,
            action="test.action",
            entity_type="batch",
            entity_id="BATCH-1",
        )

        self.assertIsNone(entry.ip_address)

    def test_log_safe_swallows_database_failures(self):
        with patch.object(
            AuditLog.objects, "log", side_effect=RuntimeError("boom")
        ):
            result = AuditLog.objects.log_safe(
                request=_FakeRequest(),
                actor=self.actor,
                action="test.action",
                entity_type="batch",
                entity_id="BATCH-1",
            )

        self.assertIsNone(result)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_request_id_header_is_used(self):
        entry = AuditLog.objects.log(
            request=_FakeRequest(
                {"REMOTE_ADDR": "203.0.113.9", "HTTP_X_REQUEST_ID": "req-123"}
            ),
            actor=self.actor,
            action="test.action",
            entity_type="batch",
            entity_id="BATCH-1",
        )

        self.assertEqual(entry.request_id, "req-123")

    def test_search_and_request_id_lookup(self):
        first = AuditLog.objects.log(
            request=_FakeRequest({"HTTP_X_REQUEST_ID": "req-abc"}),
            actor=self.actor,
            action="quality.certificate.created",
            entity_type="certificate",
            entity_id="1",
        )
        AuditLog.objects.log(
            request=_FakeRequest({"HTTP_X_REQUEST_ID": "req-def"}),
            actor=self.actor,
            action="traceability.event.created",
            entity_type="batch",
            entity_id="BATCH-2",
        )

        self.authenticate(self.admin)

        response = self.client.get(reverse("audit-log-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)

        response = self.client.get(
            reverse("audit-log-list"), {"search": "certificate"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

        response = self.client.get(
            reverse("audit-log-request", args=[first.request_id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

        response = self.client.get(
            reverse("audit-log-request", args=["missing"])
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
