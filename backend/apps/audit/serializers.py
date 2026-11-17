"""Serializers for the audit log API."""

from rest_framework import serializers

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = (
            "id",
            "actor",
            "actor_email",
            "action",
            "entity_type",
            "entity_id",
            "request_id",
            "ip_address",
            "metadata",
            "created_at",
        )
        read_only_fields = fields
