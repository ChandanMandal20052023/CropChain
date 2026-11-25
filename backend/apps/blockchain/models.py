"""Persisted Fabric transaction state for CropChain.

The model separates "we asked the network" from "the ledger committed": a
transaction is never CONFIRMED unless a commit was observed.
"""

from django.db import models
from django.utils import timezone


class FabricTransaction(models.Model):
    """A single submission to, and result of, the Fabric network."""

    class TransactionStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUBMITTED = "SUBMITTED", "Submitted"
        COMMITTED = "COMMITTED", "Committed"
        FAILED = "FAILED", "Failed"
        INVALID = "INVALID", "Invalid"
        UNKNOWN = "UNKNOWN", "Unknown"

    class Outcome(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        COMMITTED = "COMMITTED", "Committed"
        VALIDATED = "VALIDATED", "Validated"
        EXECUTED = "EXECUTED", "Executed"

    class SubmissionSource(models.TextChoices):
        API = "api", "API submission"
        MIGRATION = "migration", "Migration/seed"
        REPLAY = "replay", "Idempotent replay"

    batch = models.ForeignKey(
        "batches.Batch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="blockchain_transactions",
    )
    milestone_event = models.ForeignKey(
        "traceability.MilestoneEvent",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="blockchain_transactions",
    )
    quality_inspection = models.ForeignKey(
        "quality.QualityInspection",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="blockchain_transactions",
    )
    blockchain_app = models.CharField(max_length=100, blank=True)
    function = models.CharField(max_length=100, blank=True)
    payload_hash = models.CharField(max_length=64, blank=True)
    # A transaction id only exists after the network accepts the submission.
    tx_id = models.CharField(
        max_length=128, unique=True, null=True, blank=True, db_index=True
    )
    # Stable client-side key so retries reuse the same intent instead of
    # creating a second row (and a second blank/duplicate tx id).
    idempotency_key = models.CharField(
        max_length=128, unique=True, null=True, blank=True, db_index=True
    )
    status = models.CharField(
        max_length=20,
        choices=TransactionStatus.choices,
        default=TransactionStatus.PENDING,
        db_index=True,
    )
    outcome = models.CharField(
        max_length=20, choices=Outcome.choices, blank=True
    )
    event_query = models.TextField(blank=True)
    event_query_result = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    last_error_at = models.DateTimeField(null=True, blank=True)
    source = models.CharField(
        max_length=20,
        choices=SubmissionSource.choices,
        default=SubmissionSource.API,
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    failed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-confirmed_at", "-id"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["batch", "-confirmed_at"]),
        ]

    def __str__(self):
        return f"{self.tx_id or self.idempotency_key} ({self.get_status_display()})"

    def mark_submitted(self, tx_id):
        self.tx_id = tx_id
        self.status = self.TransactionStatus.SUBMITTED
        self.outcome = self.Outcome.SUBMITTED
        self.submitted_at = timezone.now()
        self.error_message = ""
        self.save(
            update_fields=[
                "tx_id",
                "status",
                "outcome",
                "submitted_at",
                "error_message",
                "updated_at",
            ]
        )

    def mark_confirmed(self, tx_id=None, outcome=None):
        self.status = self.TransactionStatus.COMMITTED
        if tx_id:
            self.tx_id = tx_id
        self.outcome = outcome or self.Outcome.COMMITTED
        self.confirmed_at = timezone.now()
        self.save(
            update_fields=[
                "status",
                "tx_id",
                "outcome",
                "confirmed_at",
                "updated_at",
            ]
        )

    def mark_failed(self, message):
        self.status = self.TransactionStatus.FAILED
        self.error_message = message
        self.last_error_at = timezone.now()
        self.failed_at = timezone.now()
        self.retry_count += 1
        self.save(
            update_fields=[
                "status",
                "error_message",
                "last_error_at",
                "failed_at",
                "retry_count",
                "updated_at",
            ]
        )

    def mark_unknown(self, message):
        """Record an unresolved submission without claiming it failed."""
        self.status = self.TransactionStatus.UNKNOWN
        self.error_message = message
        self.last_error_at = timezone.now()
        self.retry_count += 1
        self.save(
            update_fields=[
                "status", "error_message", "last_error_at", "retry_count", "updated_at"
            ]
        )
