"""Tests for batch traceability events."""

from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.batches.models import Batch
from apps.farms.models import Farm

from .models import MilestoneEvent


class TraceabilityAPITestCase(APITestCase):
    password = "InitialPass!234"

    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="root@example.com", password=self.password
        )
        self.farmer = User.objects.create_user(
            email="farmer@example.com",
            password=self.password,
            role=User.Role.FARMER,
            is_verified=True,
        )
        self.other_farmer = User.objects.create_user(
            email="other@example.com",
            password=self.password,
            role=User.Role.FARMER,
            is_verified=True,
        )
        self.inspector = User.objects.create_user(
            email="inspector@example.com",
            password=self.password,
            role=User.Role.INSPECTOR,
            is_verified=True,
            organization="Agri Quality Lab",
        )
        self.consumer = User.objects.create_user(
            email="consumer@example.com",
            password=self.password,
            role=User.Role.CONSUMER,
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

    def url(self, batch=None):
        return reverse("batch-events", args=[(batch or self.batch).batch_code])

    def test_owner_can_record_and_list_events(self):
        self.authenticate(self.farmer)

        response = self.client.post(
            self.url(),
            {"event_type": "harvested", "quantity": "10.00"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["event_type"], "harvested")
        self.assertEqual(response.data["unit"], Batch.Unit.KG)
        self.assertEqual(response.data["actor"]["email"], "farmer@example.com")
        # A stored event is explicitly not claimed to be on the ledger.
        self.assertEqual(response.data["blockchain_status"], "NOT_SUBMITTED")
        self.assertFalse(response.data["submitted_to_blockchain"])

        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_farmer_cannot_record_events_for_another_batch(self):
        self.authenticate(self.other_farmer)

        response = self.client.post(
            self.url(), {"event_type": "harvested"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(MilestoneEvent.objects.count(), 0)

    def test_consumer_cannot_record_events(self):
        self.authenticate(self.consumer)

        response = self.client.post(
            self.url(), {"event_type": "harvested"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_inspector_can_record_an_inspection_event(self):
        self.authenticate(self.inspector)

        response = self.client.post(
            self.url(),
            {"event_type": "inspection_completed", "notes": "Passed"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["organization"], "Agri Quality Lab")

    def test_future_event_time_is_rejected(self):
        self.authenticate(self.farmer)

        response = self.client.post(
            self.url(),
            {
                "event_type": "harvested",
                "occurred_at": (
                    timezone.now() + timedelta(days=2)
                ).isoformat(),
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("occurred_at", response.data)

    def test_event_quantity_cannot_exceed_batch_quantity(self):
        self.authenticate(self.farmer)

        response = self.client.post(
            self.url(),
            {"event_type": "harvested", "quantity": "500.00"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("quantity", response.data)

    def test_unrelated_user_cannot_list_events(self):
        self.authenticate(self.other_farmer)

        response = self.client.get(self.url())

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_missing_batch_returns_404(self):
        self.authenticate(self.farmer)

        response = self.client.get(
            reverse("batch-events", args=["BATCH-DOES-NOT-EXIST"])
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
