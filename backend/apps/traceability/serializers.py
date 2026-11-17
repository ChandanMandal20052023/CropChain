"""Serializers for batch traceability events."""

from django.utils import timezone
from rest_framework import serializers

from .models import MilestoneEvent


class MilestoneEventSerializer(serializers.ModelSerializer):
    """Read representation of a milestone event."""

    batch_code = serializers.CharField(source="batch.batch_code", read_only=True)
    event_type_label = serializers.CharField(
        source="get_event_type_display", read_only=True
    )
    actor = serializers.SerializerMethodField()
    organization = serializers.SerializerMethodField()

    class Meta:
        model = MilestoneEvent
        fields = (
            "id",
            "batch_code",
            "event_type",
            "event_type_label",
            "occurred_at",
            "actor",
            "organization",
            "quantity",
            "unit",
            "notes",
            "metadata",
            "submitted_to_blockchain",
            "blockchain_tx_id",
            "blockchain_status",
            "created_at",
        )
        read_only_fields = fields

    def get_actor(self, obj):
        if not obj.actor:
            return None
        return {
            "id": obj.actor.pk,
            "email": obj.actor.email,
            "role": obj.actor.role,
            "organization": obj.actor.organization,
        }

    def get_organization(self, obj):
        # The legacy integer column is kept for compatibility; the readable
        # value is the actor's declared organization.
        if obj.actor and obj.actor.organization:
            return obj.actor.organization
        return str(obj.organization)


class MilestoneEventCreateSerializer(serializers.ModelSerializer):
    """Validate a new milestone event for one batch.

    The batch and the actor always come from the URL and the authenticated
    request; clients may never select another actor or organization.
    """

    class Meta:
        model = MilestoneEvent
        fields = (
            "event_type",
            "occurred_at",
            "quantity",
            "unit",
            "notes",
            "metadata",
        )
        extra_kwargs = {
            "occurred_at": {"required": False},
            "quantity": {"required": False},
            "unit": {"required": False},
        }

    def validate_occurred_at(self, value):
        # Allow a small clock skew, reject clearly future-dated events.
        if value and value > timezone.now() + timezone.timedelta(minutes=5):
            raise serializers.ValidationError(
                "The event time cannot be in the future."
            )
        return value

    def validate(self, attrs):
        batch = self.context["batch"]
        quantity = attrs.get("quantity")
        unit = attrs.get("unit")

        if quantity is not None and quantity <= 0:
            raise serializers.ValidationError(
                {"quantity": "Quantity must be greater than zero."}
            )
        if quantity is not None and not unit:
            attrs["unit"] = batch.unit
        if unit and quantity is None:
            raise serializers.ValidationError(
                {"unit": "A unit requires a quantity."}
            )
        if quantity is not None and batch.quantity is not None:
            if quantity > batch.quantity:
                raise serializers.ValidationError(
                    {
                        "quantity": (
                            "The event quantity cannot exceed the batch "
                            "quantity."
                        )
                    }
                )
        return attrs
