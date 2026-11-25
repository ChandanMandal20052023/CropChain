"""API views for batch traceability and milestone events."""

import logging

from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.access import can_view_batch
from apps.accounts.models import User
from apps.accounts.permissions import IsVerified
from apps.audit.models import AuditLog
from apps.batches.models import Batch
from apps.blockchain.service import submit_milestone_event

from .models import MilestoneEvent
from .permissions import IsBatchEventActorOrAdmin
from .serializers import (
    MilestoneEventCreateSerializer,
    MilestoneEventSerializer,
)

logger = logging.getLogger(__name__)


class BatchEventListCreate(generics.ListCreateAPIView):
    """Record and list traceability milestone events for a batch."""

    permission_classes = [IsAuthenticated, IsVerified, IsBatchEventActorOrAdmin]
    pagination_class = None

    def get_batch(self):
        if not hasattr(self, "_batch"):
            self._batch = get_object_or_404(
                Batch.objects.select_related("farm", "farm__owner", "created_by"),
                batch_code=self.kwargs["batch_code"],
            )
        return self._batch

    def get_queryset(self):
        batch = self.get_batch()
        if not can_view_batch(self.request.user, batch):
            raise Http404
        return (
            MilestoneEvent.objects.filter(batch=batch)
            .select_related("actor", "batch")
            .order_by("-occurred_at", "-id")
        )

    def get_serializer_class(self):
        if self.request.method == "POST":
            return MilestoneEventCreateSerializer
        return MilestoneEventSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["batch"] = self.get_batch()
        return context

    def create(self, request, *args, **kwargs):
        batch = self.get_batch()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        actor = request.user
        organization = self._resolve_organization(actor, batch)

        with transaction.atomic():
            event = serializer.save(
                batch=batch,
                actor=actor,
                actor_email=actor.email,
                organization=organization,
            )

        # An event is stored off-chain first; it is explicitly NOT_SUBMITTED
        # until a ledger transaction for it exists. Audit failures must never
        # turn a committed event into a 500.
        AuditLog.objects.log_safe(
            request=request,
            actor=actor,
            action="traceability.event.created",
            entity_type="batch",
            entity_id=batch.batch_code,
            metadata={"event_id": event.pk, "event_type": event.event_type},
        )

        # The database event is durable even when Fabric is unavailable. Its
        # response carries the separate ledger state; callers must not infer
        # ledger verification from the HTTP create result.
        submit_milestone_event(event)
        event.refresh_from_db()

        return Response(
            MilestoneEventSerializer(event).data,
            status=status.HTTP_201_CREATED,
        )

    def _resolve_organization(self, actor, batch):
        """Resolve the acting organization without trusting the client.

        Farmers act for the farm they own; every other role acts for its own
        account. The legacy integer column keeps this value for compatibility.
        """
        if actor.role == User.Role.FARMER:
            return batch.farm.owner_id
        return actor.pk
