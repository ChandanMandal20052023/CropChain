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
from apps.traceability.models import MilestoneEvent
from apps.quality.models import QualityInspection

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
        "batchId": batch.batch_code,
        "cropType": batch.crop_name,
        "quantity": float(batch.quantity),
        "unit": batch.unit,
        "farmId": farm.farm_code,
        "farmerId": str(farm.owner_id),
        "harvestDate": batch.harvest_date.isoformat(),
        "landInfo": json.dumps({
            "country": farm.country,
            "region": farm.region,
            "district": farm.district,
            "village": farm.village,
        }, sort_keys=True),
        "certification": batch.variety or "",
        "cropDetails": json.dumps({
            "variety": batch.variety,
            "batchCode": batch.batch_code,
            "batchUuid": str(batch.uuid),
        }, sort_keys=True),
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
    if tx.payload_hash != _payload_hash(payload) or tx.function != function:
        raise TransactionAnchoringError(
            "The idempotency key is already associated with a different request."
        )
    return tx


def _resolve_known_transaction(tx):
    """Refresh a known tx ID before considering another submission."""
    if not tx.tx_id:
        return tx
    if tx.status in {
        FabricTransaction.TransactionStatus.PENDING,
        FabricTransaction.TransactionStatus.SUBMITTED,
        FabricTransaction.TransactionStatus.UNKNOWN,
    }:
        try:
            return query_transaction(tx.tx_id)
        except FabricAdapterError:
            return tx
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
    tx = _resolve_known_transaction(tx)

    if tx.tx_id:
        return tx

    try:
        adapter = get_adapter(role=getattr(created_by, "role", None) or "farmer")
        result = adapter.submit(
            _chaincode(),
            "CreateBatch",
            [json.dumps(payload, sort_keys=True, default=str)],
        )
    except FabricAdapterError as exc:
        tx.mark_unknown(str(exc))
        raise TransactionAnchoringError(str(exc)) from exc
    except Exception as exc:  # pragma: no cover - defensive
        tx.mark_unknown(str(exc))
        raise TransactionAnchoringError(str(exc)) from exc

    tx_id = result.get("tx_id") or result.get("transaction_id")
    if not tx_id:
        message = "The Fabric adapter returned no transaction id."
        tx.mark_failed(message)
        raise TransactionAnchoringError(message)

    reported_status = str(result.get("status", "SUBMITTED")).upper()
    tx.mark_submitted(tx_id)
    if reported_status == FabricTransaction.TransactionStatus.COMMITTED:
        tx.mark_confirmed(tx_id, result.get("outcome"))
    elif reported_status == FabricTransaction.TransactionStatus.INVALID:
        tx.status = FabricTransaction.TransactionStatus.INVALID
        tx.error_message = result.get("error", "Fabric marked the transaction invalid.")
        tx.failed_at = timezone.now()
        tx.save(
            update_fields=["status", "error_message", "failed_at", "updated_at"]
        )
    elif reported_status in {
        FabricTransaction.TransactionStatus.PENDING,
        FabricTransaction.TransactionStatus.UNKNOWN,
    }:
        tx.status = reported_status
        tx.error_message = result.get("error", "") or ""
        tx.save(update_fields=["status", "error_message", "updated_at"])
    return tx


def build_milestone_payload(event: MilestoneEvent, tx_key: str) -> Dict[str, Any]:
    """Build the versioned RecordMilestone DTO consumed by chaincode."""
    return {
        "txKey": tx_key,
        "batchId": event.batch.batch_code,
        "eventType": event.event_type,
        "data": {
            "occurredAt": event.occurred_at.isoformat(),
            "notes": event.notes,
            "quantity": str(event.quantity) if event.quantity is not None else None,
            "unit": event.unit,
            "metadata": event.metadata,
        },
    }


def submit_milestone_event(event: MilestoneEvent) -> FabricTransaction:
    """Persist an idempotent intent and submit one milestone to Fabric."""
    tx_key = f"Milestone:{event.pk}"[:128]
    payload = build_milestone_payload(event, tx_key)
    tx, _ = FabricTransaction.objects.get_or_create(
        idempotency_key=tx_key,
        defaults={
            "batch": event.batch,
            "milestone_event": event,
            "blockchain_app": _chaincode(),
            "function": "RecordMilestone",
            "payload_hash": _payload_hash(payload),
            "status": FabricTransaction.TransactionStatus.PENDING,
        },
    )
    if tx.payload_hash != _payload_hash(payload) or tx.function != "RecordMilestone":
        raise TransactionAnchoringError(
            "The idempotency key is already associated with a different request."
        )
    tx = _resolve_known_transaction(tx)
    if tx.tx_id:
        return tx
    try:
        actor_role = getattr(event.actor, "role", None) if event.actor_id else None
        result = get_adapter(role=actor_role).submit(
            _chaincode(), "RecordMilestone",
            [json.dumps(payload, sort_keys=True, default=str)],
        )
    except FabricModeDisabledError as exc:
        tx.mark_unknown(str(exc))
        event.blockchain_status = "UNKNOWN"
        event.save(update_fields=["blockchain_status", "updated_at"])
        return tx
    except FabricAdapterError as exc:
        tx.mark_unknown(str(exc))
        event.blockchain_status = "UNKNOWN"
        event.save(update_fields=["blockchain_status", "updated_at"])
        return tx
    except Exception as exc:
        tx.mark_failed(str(exc))
        event.blockchain_status = "FAILED"
        event.save(update_fields=["blockchain_status", "updated_at"])
        return tx
    tx_id = result.get("tx_id") or result.get("transaction_id")
    if not tx_id:
        tx.mark_failed("Fabric Gateway returned no transaction id.")
        event.blockchain_status = "FAILED"
        event.save(update_fields=["blockchain_status", "updated_at"])
        return tx
    tx.mark_submitted(tx_id)
    reported = str(result.get("status", "SUBMITTED")).upper()
    if reported == "COMMITTED":
        tx.mark_confirmed(tx_id, result.get("outcome"))
    elif reported in {"INVALID", "UNKNOWN", "PENDING"}:
        tx.status = reported
        tx.error_message = result.get("error", "") or ""
        tx.save(update_fields=["status", "error_message", "updated_at"])
    event.blockchain_tx_id = tx.tx_id or ""
    event.blockchain_status = tx.status
    event.submitted_to_blockchain = bool(tx.tx_id)
    event.save(update_fields=["blockchain_tx_id", "blockchain_status", "submitted_to_blockchain", "updated_at"])
    return tx


def submit_quality_inspection(inspection: QualityInspection) -> FabricTransaction:
    """Submit an inspector report using the dedicated chaincode operation."""
    tx_key = f"Inspection:{inspection.pk}"[:128]
    payload = {
        "txKey": tx_key,
        "batchId": inspection.batch.batch_code,
        "inspectionType": inspection.inspection_type,
        "evidenceHash": inspection.evidence_hash,
        "inspectionResult": inspection.result,
        "details": inspection.details,
    }
    tx, _ = FabricTransaction.objects.get_or_create(
        idempotency_key=tx_key,
        defaults={
            "batch": inspection.batch,
            "quality_inspection": inspection,
            "blockchain_app": _chaincode(),
            "function": "RecordInspection",
            "payload_hash": _payload_hash(payload),
            "status": FabricTransaction.TransactionStatus.PENDING,
        },
    )
    if tx.payload_hash != _payload_hash(payload) or tx.function != "RecordInspection":
        raise TransactionAnchoringError(
            "The idempotency key is already associated with a different inspection."
        )
    tx = _resolve_known_transaction(tx)
    if tx.tx_id:
        return tx
    try:
        insp_role = getattr(inspection.inspector, "role", None) or "inspector"
        result = get_adapter(role=insp_role).submit(
            _chaincode(), "RecordInspection",
            [json.dumps(payload, sort_keys=True, default=str)],
        )
    except FabricAdapterError as exc:
        tx.mark_unknown(str(exc))
        inspection.blockchain_status = "UNKNOWN"
        inspection.save(update_fields=["blockchain_status", "updated_at"])
        return tx
    except Exception as exc:
        tx.mark_unknown(str(exc))
        inspection.blockchain_status = "UNKNOWN"
        inspection.save(update_fields=["blockchain_status", "updated_at"])
        return tx
    tx_id = result.get("tx_id") or result.get("transaction_id")
    if not tx_id:
        tx.mark_unknown("Fabric Gateway returned no transaction id.")
        inspection.blockchain_status = "UNKNOWN"
        inspection.save(update_fields=["blockchain_status", "updated_at"])
        return tx
    tx.mark_submitted(tx_id)
    reported = str(result.get("status", "SUBMITTED")).upper()
    if reported == "COMMITTED":
        tx.mark_confirmed(tx_id, result.get("outcome"))
    elif reported in {"INVALID", "UNKNOWN", "PENDING"}:
        tx.status = reported
        tx.error_message = result.get("error", "") or ""
        tx.save(update_fields=["status", "error_message", "updated_at"])
    inspection.blockchain_tx_id = tx.tx_id or ""
    inspection.blockchain_status = tx.status
    inspection.save(update_fields=["blockchain_tx_id", "blockchain_status", "updated_at"])
    return tx


def query_transaction(tx_id: str) -> FabricTransaction:
    """Refresh one known transaction's state from the network."""
    tx = FabricTransaction.objects.filter(tx_id=tx_id).first()
    if tx is None:
        raise FabricTransaction.DoesNotExist(tx_id)
    if tx.status == FabricTransaction.TransactionStatus.COMMITTED:
        return tx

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
    if tx.milestone_event_id:
        event = tx.milestone_event
        event.blockchain_status = status
        if tx.tx_id:
            event.blockchain_tx_id = tx.tx_id
        event.submitted_to_blockchain = bool(tx.tx_id)
        event.save(update_fields=["blockchain_status", "blockchain_tx_id", "submitted_to_blockchain", "updated_at"])
    if tx.quality_inspection_id:
        inspection = tx.quality_inspection
        inspection.blockchain_status = status
        if tx.tx_id:
            inspection.blockchain_tx_id = tx.tx_id
        inspection.save(update_fields=["blockchain_status", "blockchain_tx_id", "updated_at"])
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
    "build_milestone_payload",
    "query_transaction",
    "submit_batch_creation",
    "submit_milestone_event",
    "submit_quality_inspection",
]
