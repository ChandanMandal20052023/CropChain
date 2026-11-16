"""Tests for the public batch passport."""

from datetime import date
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.batches.models import Batch
from apps.blockchain.models import FabricTransaction
from apps.farms.models import Farm
from apps.traceability.models import MilestoneEvent


class PublicPassportTests(APITestCase):
    def setUp(self):
        self.farmer = User.objects.create_user(
            email="farmer@example.com",
            password="InitialPass!234",
            role=User.Role.FARMER,
            is_verified=True,
            organization="Green Fields Co-op",
        )
        self.farm = Farm.objects.create(
            owner=self.farmer,
            name="Green Fields",
            country="Nigeria",
            region="Oyo",
            district="Ibadan North",
            is_verified=True,
        )
        self.batch = Batch.objects.create(
            farm=self.farm,
            created_by=self.farmer,
            crop_name="Maize",
            quantity=Decimal("100.00"),
            harvest_date=date(2026, 6, 1),
            is_public=True,
        )

    def url(self):
        return reverse("public-track", args=[self.batch.batch_code])

    def test_private_batches_are_not_public(self):
        self.batch.is_public = False
        self.batch.save(update_fields=["is_public"])

        response = self.client.get(self.url())

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_business_status_alone_is_not_verification(self):
        self.batch.status = Batch.Status.HARVESTED
        self.batch.save(update_fields=["status"])

        response = self.client.get(self.url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["verified"])
        self.assertEqual(
            response.data["verification"]["status"], "not_submitted"
        )
        self.assertEqual(response.data["product"]["name"], "Maize")
        self.assertEqual(response.data["origin"]["farm_code"], self.farm.farm_code)

    def test_committed_transaction_verifies_the_passport(self):
        FabricTransaction.objects.create(
            batch=self.batch,
            tx_id="TX-COMMITTED",
            status=FabricTransaction.TransactionStatus.COMMITTED,
            confirmed_at=timezone.now(),
        )

        response = self.client.get(self.url())

        self.assertTrue(response.data["verified"])
        self.assertEqual(response.data["verification"]["status"], "confirmed")
        self.assertEqual(response.data["verification"]["tx_id"], "TX-COMMITTED")

    def test_failed_transaction_is_reported_as_failed(self):
        FabricTransaction.objects.create(
            batch=self.batch,
            status=FabricTransaction.TransactionStatus.FAILED,
            error_message="gateway down",
        )

        response = self.client.get(self.url())

        self.assertFalse(response.data["verified"])
        self.assertEqual(response.data["verification"]["status"], "failed")

    def test_actor_email_is_not_exposed(self):
        MilestoneEvent.objects.create(
            batch=self.batch,
            actor=self.farmer,
            actor_email="farmer@example.com",
            organization=self.farmer.pk,
            event_type="harvested",
        )

        response = self.client.get(self.url())

        event = response.data["events"][0]
        self.assertNotIn("actor_email", event)
        self.assertEqual(event["actor_org"], "Green Fields Co-op")
        self.assertEqual(event["event_time"], event["occurred_at"])

    def test_public_token_is_opaque_and_stable(self):
        first = self.client.get(self.url()).data["public_url_token"]
        second = self.client.get(self.url()).data["public_url_token"]

        self.assertEqual(first, second)
        self.assertGreaterEqual(len(first), 32)
        self.assertNotRegex(first, r"^\d{14}$")
