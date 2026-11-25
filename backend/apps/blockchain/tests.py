"""Tests for the Fabric anchoring service and transaction API."""

import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.batches.models import Batch
from apps.farms.models import Farm

from .models import FabricTransaction
from .service import build_batch_creation_payload, submit_batch_creation


class _FakeAdapter:
    def __init__(self):
        self.calls = []

    def submit(self, chaincode, fcn, args):
        self.calls.append((chaincode, fcn, args))
        return {"tx_id": "TX-1"}

    def query(self, chaincode, fcn, args):
        return {"events": [], "lineage": []}

    def query_transaction(self, tx_id):
        return {"status": "COMMITTED"}


class BlockchainTests(APITestCase):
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
        self.farm = Farm.objects.create(
            owner=self.farmer, name="Green Fields", region="Oyo"
        )
        self.other_farm = Farm.objects.create(
            owner=self.other_farmer, name="Riverside", region="Lagos"
        )
        self.batch = Batch.objects.create(
            farm=self.farm,
            created_by=self.farmer,
            crop_name="Maize",
            quantity=Decimal("100.00"),
            harvest_date=date(2026, 6, 1),
        )
        self.other_batch = Batch.objects.create(
            farm=self.other_farm,
            created_by=self.other_farmer,
            crop_name="Cassava",
            quantity=Decimal("50.00"),
            harvest_date=date(2026, 6, 2),
        )

    def authenticate(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_payload_matches_the_chaincode_contract(self):
        payload = build_batch_creation_payload(self.batch, "tx-key-1")

        self.assertEqual(payload["txKey"], "tx-key-1")
        self.assertEqual(payload["cropType"], "Maize")
        self.assertEqual(payload["farmId"], self.farm.farm_code)
        self.assertEqual(payload["harvestDate"], "2026-06-01")
        self.assertIn("cropDetails", payload)

    def test_submission_uses_exported_function_and_one_json_argument(self):
        adapter = _FakeAdapter()

        with patch(
            "apps.blockchain.service.get_adapter", return_value=adapter
        ):
            tx = submit_batch_creation(self.batch)

        self.assertEqual(len(adapter.calls), 1)
        chaincode, fcn, args = adapter.calls[0]
        self.assertEqual(fcn, "CreateBatch")
        self.assertEqual(len(args), 1)
        decoded = json.loads(args[0])
        self.assertEqual(decoded["txKey"], "CreateBatch:" + self.batch.batch_code)

        self.assertEqual(tx.status, FabricTransaction.TransactionStatus.SUBMITTED)
        self.assertEqual(tx.tx_id, "TX-1")
        # Submission is not a commit.
        self.assertIsNone(tx.confirmed_at)

    def test_disabled_fabric_never_collides_on_blank_tx_id(self):
        self.authenticate(self.farmer)

        first = self.client.post(
            reverse("transaction-submit"),
            {"batch_code": self.batch.batch_code},
            format="json",
        )
        second = self.client.post(
            reverse("transaction-submit"),
            {"batch_code": self.batch.batch_code},
            format="json",
        )

        self.assertEqual(first.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(second.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(
            FabricTransaction.objects.filter(batch=self.batch).count(), 1
        )
        tx = FabricTransaction.objects.get(batch=self.batch)
        self.assertIsNone(tx.tx_id)
        self.assertEqual(tx.status, FabricTransaction.TransactionStatus.UNKNOWN)

    def test_other_users_cannot_submit_a_batch(self):
        self.authenticate(self.other_farmer)

        response = self.client.post(
            reverse("transaction-submit"),
            {"batch_code": self.batch.batch_code},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(FabricTransaction.objects.count(), 0)

    def test_transaction_detail_is_scoped(self):
        tx = FabricTransaction.objects.create(
            batch=self.other_batch,
            tx_id="TX-OTHER",
            status=FabricTransaction.TransactionStatus.SUBMITTED,
        )
        self.authenticate(self.farmer)

        response = self.client.get(
            reverse("transaction-detail", args=[tx.tx_id])
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_history_returns_503_while_the_ledger_is_disabled(self):
        self.authenticate(self.farmer)

        response = self.client.get(
            reverse("batch-history", args=[self.batch.batch_code])
        )

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.data["events"], [])
