"""Tests for the Fabric anchoring service and transaction API."""

import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.batches.models import Batch
from apps.farms.models import Farm
from apps.traceability.models import MilestoneEvent

from .adapter import HttpFabricAdapter, get_adapter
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
        details = json.loads(payload["cropDetails"])
        self.assertEqual(details["batchCode"], self.batch.batch_code)
        self.assertEqual(details["batchUuid"], str(self.batch.uuid))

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

    @override_settings(
        FABRIC_MODE="enabled",
        FABRIC_GATEWAY_URL="http://gateway-default:8081",
        FABRIC_GATEWAY_TOKEN="secret-gateway-token",
        FABRIC_GATEWAY_URLS={"inspector": "http://gateway-inspector:8082"},
    )
    def test_role_based_gateway_routing(self):
        inspector_adapter = get_adapter(role="inspector")
        farmer_adapter = get_adapter(role="farmer")

        self.assertIsInstance(inspector_adapter, HttpFabricAdapter)
        self.assertEqual(inspector_adapter.base_url, "http://gateway-inspector:8082")
        self.assertEqual(farmer_adapter.base_url, "http://gateway-default:8081")

    @override_settings(FABRIC_GATEWAY_TOKEN="secret-gateway-token")
    def test_commit_callback_updates_transaction_and_milestone(self):
        event = MilestoneEvent.objects.create(
            batch=self.batch,
            actor=self.farmer,
            actor_email=self.farmer.email,
            organization=self.farmer.pk,
            event_type="harvested",
            blockchain_status="SUBMITTED",
            blockchain_tx_id="TX-CB-1",
        )
        tx = FabricTransaction.objects.create(
            batch=self.batch,
            milestone_event=event,
            function="RecordMilestone",
            tx_id="TX-CB-1",
            status=FabricTransaction.TransactionStatus.SUBMITTED,
        )

        # Unauthorized callback is rejected
        unauth = self.client.post(
            reverse("fabric-commit-event"),
            {"tx_id": "TX-CB-1", "status": "COMMITTED"},
            format="json",
        )
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        # Authorized callback marks tx and linked milestone committed
        resp = self.client.post(
            reverse("fabric-commit-event"),
            {"tx_id": "TX-CB-1", "status": "COMMITTED", "event_name": "RecordMilestone"},
            format="json",
            HTTP_AUTHORIZATION="Bearer secret-gateway-token",
        )
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        tx.refresh_from_db()
        event.refresh_from_db()
        self.assertEqual(tx.status, FabricTransaction.TransactionStatus.COMMITTED)
        self.assertIsNotNone(tx.confirmed_at)
        self.assertEqual(event.blockchain_status, "COMMITTED")

    def test_reconcile_command_queries_submitted_tx_and_retries_missing_tx(self):
        submitted = FabricTransaction.objects.create(
            batch=self.batch,
            function="CreateBatch",
            tx_id="TX-REC-1",
            idempotency_key=f"CreateBatch:{self.batch.batch_code}",
            status=FabricTransaction.TransactionStatus.SUBMITTED,
        )
        from .service import _payload_hash

        pending_no_id = FabricTransaction.objects.create(
            batch=self.other_batch,
            function="CreateBatch",
            payload_hash=_payload_hash(
                build_batch_creation_payload(
                    self.other_batch, f"CreateBatch:{self.other_batch.batch_code}"
                )
            ),
            idempotency_key=f"CreateBatch:{self.other_batch.batch_code}",
            status=FabricTransaction.TransactionStatus.UNKNOWN,
        )

        adapter = _FakeAdapter()
        with patch("apps.blockchain.service.get_adapter", return_value=adapter):
            call_command("reconcile_fabric_transactions")

        submitted.refresh_from_db()
        pending_no_id.refresh_from_db()
        self.assertEqual(submitted.status, FabricTransaction.TransactionStatus.COMMITTED)
        self.assertEqual(pending_no_id.tx_id, "TX-1")
        self.assertEqual(pending_no_id.status, FabricTransaction.TransactionStatus.SUBMITTED)
