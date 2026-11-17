"""API views for Fabric transaction submission and status tracking."""

import logging

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access import can_manage_batch, visible_batches
from apps.audit.models import AuditLog
from apps.batches.models import Batch
from apps.blockchain.adapter import FabricAdapterError

from .models import FabricTransaction
from .service import (
    TransactionAnchoringError,
    batch_history,
    query_transaction,
    submit_batch_creation,
)

logger = logging.getLogger(__name__)


def _visible_transactions(user):
    queryset = FabricTransaction.objects.select_related("batch").all()
    if user.is_admin_role:
        return queryset
    return queryset.filter(batch__in=visible_batches(user))


class TransactionSubmitView(APIView):
    """Submit a batch-creation transaction to Fabric and record it."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        batch_code = request.data.get("batch_code")
        if not batch_code:
            return Response(
                {"batch_code": ["This field is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        batch = get_object_or_404(
            Batch.objects.select_related("farm", "created_by"),
            batch_code=batch_code,
        )
        if not can_manage_batch(request.user, batch):
            raise PermissionDenied(
                "Only the batch owner or an administrator may submit it."
            )

        try:
            tx = submit_batch_creation(
                batch,
                batch.created_by,
                idempotency_key=request.data.get("idempotency_key"),
            )
        except TransactionAnchoringError as exc:
            AuditLog.objects.log_safe(
                request=request,
                actor=request.user,
                action="blockchain.transaction.submit.failed",
                entity_type="batch",
                entity_id=batch.batch_code,
                metadata={"error": str(exc)},
            )
            failed = FabricTransaction.objects.filter(
                batch=batch, status=FabricTransaction.TransactionStatus.FAILED
            ).first()
            return Response(
                {
                    "detail": "Transaction could not be anchored to Fabric.",
                    "status": (
                        failed.status
                        if failed
                        else FabricTransaction.TransactionStatus.FAILED
                    ),
                    "tx_id": failed.tx_id if failed else None,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        AuditLog.objects.log_safe(
            request=request,
            actor=request.user,
            action="blockchain.transaction.submitted",
            entity_type="batch",
            entity_id=batch.batch_code,
            metadata={"tx_id": tx.tx_id, "status": tx.status},
        )

        return Response(
            {
                "tx_id": tx.tx_id,
                "status": tx.status,
                "function": tx.function,
                "blockchain_app": tx.blockchain_app,
            },
            status=status.HTTP_202_ACCEPTED,
        )


class TransactionDetailView(APIView):
    """Return the persisted status of a Fabric transaction."""

    permission_classes = [IsAuthenticated]

    def get(self, request, tx_id):
        tx = get_object_or_404(_visible_transactions(request.user), tx_id=tx_id)

        if request.query_params.get("reconcile", "").lower() in {
            "1",
            "true",
            "yes",
        }:
            try:
                tx = query_transaction(tx.tx_id)
            except FabricAdapterError as exc:
                logger.warning("Fabric reconcile failed for %s: %s", tx_id, exc)
            except FabricTransaction.DoesNotExist:
                pass

        return Response(
            {
                "tx_id": tx.tx_id,
                "batch_code": tx.batch.batch_code if tx.batch else None,
                "status": tx.status,
                "outcome": tx.outcome,
                "error": tx.error_message or None,
                "retry_count": tx.retry_count,
                "submitted_at": tx.submitted_at.isoformat(),
                "confirmed_at": tx.confirmed_at.isoformat()
                if tx.confirmed_at
                else None,
                "failed_at": tx.failed_at.isoformat() if tx.failed_at else None,
            },
            status=status.HTTP_200_OK,
        )


class BatchHistoryView(APIView):
    """Return the Fabric-anchored history for a batch."""

    permission_classes = [IsAuthenticated]

    def get(self, request, batch_code):
        batch = get_object_or_404(
            Batch.objects.select_related("farm"), batch_code=batch_code
        )
        if batch not in visible_batches(request.user):
            return Response(
                {"detail": "Batch not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        result = batch_history(batch_code)
        if result.get("error"):
            return Response(
                {
                    "batch_code": batch_code,
                    "chaincode": result.get("chaincode"),
                    "events": [],
                    "lineage": [],
                    "error": "Ledger is unavailable.",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {
                "batch_code": batch_code,
                "chaincode": result.get("chaincode"),
                "events": result.get("events", []),
                "lineage": result.get("lineage", []),
                "error": None,
            },
            status=status.HTTP_200_OK,
        )
