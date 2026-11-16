"""Public batch passport endpoint for CropChain."""

import logging
import secrets

from django.db import IntegrityError
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.batches.models import Batch
from apps.blockchain.models import FabricTransaction

from .models import BatchToken

logger = logging.getLogger(__name__)


def _public_token(batch):
    """Return the opaque, non-guessable public token for a batch."""
    try:
        return BatchToken.objects.get(batch=batch)
    except BatchToken.DoesNotExist:
        pass

    for _ in range(5):
        try:
            token, _created = BatchToken.objects.get_or_create(
                batch=batch,
                defaults={"token": secrets.token_urlsafe(32)},
            )
            return token
        except IntegrityError:
            # Concurrent creation: re-read, or retry with a new token.
            try:
                return BatchToken.objects.get(batch=batch)
            except BatchToken.DoesNotExist:
                continue
    raise RuntimeError("Unable to allocate a public batch token.")


def _verification(batch):
    """Describe ledger verification strictly from recorded transactions."""
    transactions = FabricTransaction.objects.filter(batch=batch)
    committed = (
        transactions.filter(status=FabricTransaction.TransactionStatus.COMMITTED)
        .order_by("-confirmed_at", "-id")
        .first()
    )
    if committed:
        return {
            "verified": True,
            "status": "confirmed",
            "tx_id": committed.tx_id,
            "checked_at": timezone.now().isoformat(),
        }

    latest = transactions.order_by("-id").first()
    if latest is None:
        return {
            "verified": False,
            "status": "not_submitted",
            "tx_id": None,
            "checked_at": timezone.now().isoformat(),
        }

    mapped = {
        FabricTransaction.TransactionStatus.PENDING: "pending",
        FabricTransaction.TransactionStatus.SUBMITTED: "pending",
        FabricTransaction.TransactionStatus.FAILED: "failed",
        FabricTransaction.TransactionStatus.INVALID: "invalid",
        FabricTransaction.TransactionStatus.UNKNOWN: "unknown",
    }
    return {
        "verified": False,
        "status": mapped.get(latest.status, "unknown"),
        "tx_id": latest.tx_id,
        "checked_at": timezone.now().isoformat(),
    }


class BatchPublicTrackView(APIView):
    """Serve a public batch passport with sanitized fields."""

    permission_classes = [AllowAny]

    def get(self, request, batch_code):
        try:
            batch = Batch.objects.select_related("farm", "farm__owner").get(
                batch_code=batch_code
            )
        except Batch.DoesNotExist:
            return Response(
                {"detail": "No batch found with this code.", "verified": False},
                status=status.HTTP_404_NOT_FOUND,
            )

        # A batch explicitly marked private must not be reachable through the
        # public endpoint, even with a valid code.
        if not batch.is_public:
            raise Http404("No batch found with this code.")

        verification = _verification(batch)

        events = []
        for event in batch.events.select_related("actor").all()[:100]:
            actor_org = ""
            if event.actor:
                actor_org = event.actor.organization or ""
            events.append(
                {
                    # Frontend-facing keys (additive; old keys kept below).
                    "event_type": event.event_type,
                    "event_type_label": event.get_event_type_display(),
                    "event_time": event.occurred_at.isoformat(),
                    "status": (
                        "confirmed"
                        if event.blockchain_status == "CONFIRMED"
                        else "off_chain"
                    ),
                    "tx_id": event.blockchain_tx_id or None,
                    "actor_org": actor_org,
                    # Existing public keys.
                    "occurred_at": event.occurred_at.isoformat(),
                    "quantity": event.quantity,
                    "unit": event.unit,
                    "blockchain_status": event.blockchain_status,
                    "blockchain_tx_id": event.blockchain_tx_id,
                }
            )

        token = _public_token(batch)

        return Response(
            {
                "batch_code": batch.batch_code,
                "crop_name": batch.crop_name,
                "variety": batch.variety,
                "quantity": batch.quantity,
                "unit": batch.unit,
                "status": batch.status,
                "status_label": batch.get_status_display(),
                "product": {
                    "name": batch.crop_name,
                    "variety": batch.variety,
                    "quantity": str(batch.quantity),
                    "unit": batch.unit,
                },
                "origin": {
                    "farm_code": batch.farm.farm_code,
                    "name": batch.farm.name,
                    "country": batch.farm.country,
                    "region": batch.farm.region,
                    "district": batch.farm.district,
                    "is_verified": batch.farm.is_verified,
                },
                "farm": {
                    "farm_code": batch.farm.farm_code,
                    "name": batch.farm.name,
                    "region": batch.farm.region,
                    "district": batch.farm.district,
                    "is_verified": batch.farm.is_verified,
                },
                "events": events,
                "public_events": events,
                "verification": verification,
                "verified": verification["verified"],
                "public_url_token": token.token,
            },
            status=status.HTTP_200_OK,
        )
