"""Business logic for anchoring CropChain records to Hyperledger Fabric.

Contract compatibility (from ``blockchain/chaincode``):
    * transaction functions are exported names (``CreateBatch``, ...);
    * every write receives exactly one JSON string argument;
    * input DTOs use camelCase keys and carry ``txKey`` for idempotency.
"""

import hashlib
import json
import logging
from typing import Any, Dict, Optional

from django.conf import settings
from django.utils import timezone

from apps.batches.models import Batch

from .adapter import (
    FabricAdapterError,
    FabricModeDisabledError,
    get_adapter,
)
from .models import FabricTransaction

logger = logging.getLogger(__name__)


class TransactionAnchoringError(Exception):
    """Raised when an operation cannot be safely anchored to Fabric."""


def _setting(name, default=None):
    return getattr(settings, name, default)


def _chaincode():
    return _setting("FABRIC_CHAINCODE_NAME", "cropchain")


def _payload_hash(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_batch_creation_payload(batch: Batch, tx_key: str) -> Dict[str, Any]:
    """Build the camelCase DTO expected by ``CreateBatch``."""
    farm = batch.farm
    return {
        "txKey": tx_key,
        "cropType": batch.crop_name,
        "quantity": str(batch.quantity),
        "unit": batch.unit,
        "farmId": farm.farm_code,
        "farmerId": str(farm.owner_id),
        "harvestDate": batch.harvest_date.isoformat(),
        "landInfo": {
            "country": farm.country,
            "region": farm.region,
            "district": farm.district,
            "village": farm.village,
        },
        "certification": batch.variety or "",
        "cropDetails": {
            "variety": batch.variety,
            "batchCode": batch.batch_code,
        },
    }


def _intent(batch, function, payload, tx_key):
    """Create (or reuse) the durable submission intent before any I/O."""
    tx, _created = FabricTransaction.objects.get_or_create(
        idempotency_key=tx_key,
        defaults={
            "batch": batch,
            "blockchain_app": _chaincode(),
            "function": function,
            "payload_hash": _payload_hash(payload),
            "status": FabricTransaction.TransactionStatus.PENDING,
            "source": FabricTransaction.SubmissionSource.API,
        },
    )
    return tx


def submit_batch_creation(
    batch: Batch,
    created_by: Any = None,
    *,
    idempotency_key: Optional[str] = None,
) -> FabricTransaction:
    """Submit ``CreateBatch`` and record the honest outcome.

    Reuses an existing intent for the same idempotency key: a retry never
    creates a second row or a second network submission for a transaction
    that already reached the ledger.
    """
    tx_key = (idempotency_key or f"CreateBatch:{batch.batch_code}")[:128]
    payload = build_batch_creation_payload(batch, tx_key)
    tx = _intent(batch, "CreateBatch", payload, tx_key)

    if tx.status in {
        FabricTransaction.TransactionStatus.SUBMITTED,
        FabricTransaction.TransactionStatus.COMMITTED,
    }:
        return tx

    try:
        adapter = get_adapter()
        result = adapter.submit(
            _chaincode(),
            "CreateBatch",
            [json.dumps(payload, sort_keys=True, default=str)],
        )
    except FabricAdapterError as exc:
        tx.mark_failed(str(exc))
        raise TransactionAnchoringError(str(exc)) from exc
    except Exception as exc:  # pragma: no cover - defensive
        tx.mark_failed(str(exc))
        raise TransactionAnchoringError(str(exc)) from exc

    tx_id = result.get("tx_id") or result.get("transaction_id")
    if not tx_id:
        message = "The Fabric adapter returned no transaction id."
        tx.mark_failed(message)
        raise TransactionAnchoringError(message)

    tx.mark_submitted(tx_id)
    return tx


def query_transaction(tx_id: str) -> FabricTransaction:
    """Refresh one known transaction's state from the network."""
    tx = FabricTransaction.objects.filter(tx_id=tx_id).first()
    if tx is None:
        raise FabricTransaction.DoesNotExist(tx_id)

    result = get_adapter().query_transaction(tx_id)

    status = str(result.get("status", "UNKNOWN")).upper()
    if status not in FabricTransaction.TransactionStatus.values:
        status = FabricTransaction.TransactionStatus.UNKNOWN

    tx.status = status
    tx.outcome = result.get("outcome", "") or ""
    tx.event_query_result = result.get("result", {}) or {}
    if status == FabricTransaction.TransactionStatus.COMMITTED:
        tx.confirmed_at = tx.confirmed_at or timezone.now()
    tx.save(
        update_fields=[
            "status",
            "outcome",
            "event_query_result",
            "confirmed_at",
            "updated_at",
        ]
    )
    return tx


def batch_history(batch_code: str) -> Dict[str, Any]:
    """Retrieve events and lineage for a batch from the ledger."""
    app = _chaincode()
    try:
        adapter = get_adapter()
        events = adapter.query(app, "GetBatchEvents", [batch_code])
        lineage = adapter.query(app, "GetBatchLineage", [batch_code])
    except FabricAdapterError as exc:
        return {
            "batch_code": batch_code,
            "chaincode": app,
            "events": [],
            "lineage": [],
            "error": str(exc),
        }

    return {
        "batch_code": batch_code,
        "chaincode": app,
        "events": events.get("events", events) if isinstance(events, dict) else events,
        "lineage": lineage.get("lineage", lineage)
        if isinstance(lineage, dict)
        else lineage,
        "error": None,
    }


__all__ = [
    "TransactionAnchoringError",
    "batch_history",
    "build_batch_creation_payload",
    "query_transaction",
    "submit_batch_creation",
]
