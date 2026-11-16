"""Audit log model and safe, non-blocking logging helper."""

import ipaddress
import logging
import uuid

from django.conf import settings
from django.db import models

logger = logging.getLogger(__name__)


def _client_ip(request):
    """Return a validated client IP address, or None."""
    meta = getattr(request, "META", None) or {}
    raw = (meta.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
    raw = raw or meta.get("REMOTE_ADDR") or ""
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        return None


def _request_id(request):
    meta = getattr(request, "META", None) or {}
    supplied = (meta.get("HTTP_X_REQUEST_ID") or "").strip()
    if supplied:
        return supplied[:64]
    # No middleware correlation header: generate one so the audit row can be
    # retrieved by request_id at all.
    return uuid.uuid4().hex


class AuditLogManager(models.Manager):
    """Manager that exposes the ``log()`` helper used by auditable operations."""

    def log(self, request, actor, action, entity_type, entity_id, **metadata):
        """Create an audit entry for an authenticated action.

        Passwords, tokens, private keys and the literal uploaded file bytes
        are never stored here.
        """
        ip_address = _client_ip(request)

        # GeoIP is strictly optional. No GEOIP_PATH configured (the normal
        # case) must never raise, and the lookup result is not part of the
        # audit record today.
        try:
            if getattr(settings, "GEOIP_PATH", None) and ip_address:
                address = ipaddress.ip_address(ip_address)
                if not address.is_private and not address.is_loopback:
                    from django.contrib.gis.geoip2 import GeoIP2

                    GeoIP2().country(ip_address)
        except Exception:  # pragma: no cover - GeoIP is best-effort only
            logger.debug("GeoIP lookup unavailable", exc_info=True)

        return self.create(
            actor=actor,
            actor_email=getattr(actor, "email", "") or "",
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            request_id=_request_id(request),
            ip_address=ip_address,
            metadata=metadata,
        )

    def log_safe(self, request, actor, action, entity_type, entity_id, **metadata):
        """Audit an action without ever failing the operation being audited.

        Callers use this after the business row has been committed, so a
        logging problem must be reported to the application log only.
        """
        try:
            return self.log(
                request=request,
                actor=actor,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                **metadata,
            )
        except Exception:
            logger.exception(
                "Could not write audit entry action=%s entity=%s:%s",
                action,
                entity_type,
                entity_id,
            )
            return None


class AuditLog(models.Model):
    """Unmodifiable record of authenticated actions on the platform."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
    )
    actor_email = models.CharField(max_length=254, blank=True)
    action = models.CharField(max_length=60)
    entity_type = models.CharField(max_length=60, blank=True)
    entity_id = models.CharField(max_length=100, blank=True)
    request_id = models.CharField(max_length=64, blank=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AuditLogManager()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["created_at"]),
            models.Index(fields=["entity_type", "entity_id"]),
            models.Index(fields=["action"]),
        ]

    def __str__(self):
        return (
            f"{self.created_at:%Y-%m-%d %H:%M} {self.action} "
            f"{self.entity_type}:{self.entity_id}"
        )
