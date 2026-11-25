"""Reconcile unresolved Fabric transaction intents.

Run periodically from a scheduler after Fabric has been enabled:
    python manage.py reconcile_fabric_transactions --limit 200
"""

from django.core.management.base import BaseCommand
from django.db.models import Q

from apps.blockchain.models import FabricTransaction
from apps.blockchain.service import (
    query_transaction,
    submit_batch_creation,
    submit_milestone_event,
    submit_quality_inspection,
)


class Command(BaseCommand):
    help = "Query or safely retry unresolved Fabric transaction intents."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = max(1, min(options["limit"], 1000))
        unresolved = FabricTransaction.objects.filter(
            status__in=[
                FabricTransaction.TransactionStatus.PENDING,
                FabricTransaction.TransactionStatus.SUBMITTED,
                FabricTransaction.TransactionStatus.UNKNOWN,
                FabricTransaction.TransactionStatus.FAILED,
            ]
        ).filter(
            Q(tx_id__isnull=False)
            | Q(milestone_event__isnull=False)
            | Q(quality_inspection__isnull=False)
            | Q(function="CreateBatch")
        ).select_related("batch", "milestone_event", "quality_inspection").order_by("id")[:limit]

        reconciled = 0
        errors = 0
        for tx in unresolved:
            try:
                if tx.tx_id:
                    query_transaction(tx.tx_id)
                elif tx.milestone_event_id:
                    submit_milestone_event(tx.milestone_event)
                elif tx.quality_inspection_id:
                    submit_quality_inspection(tx.quality_inspection)
                elif tx.function == "CreateBatch" and tx.batch_id:
                    submit_batch_creation(
                        tx.batch,
                        idempotency_key=tx.idempotency_key,
                    )
                else:
                    continue
                reconciled += 1
            except Exception as exc:  # retain batch progress if one row is bad
                errors += 1
                self.stderr.write(f"{tx.pk}: {exc}")

        self.stdout.write(
            self.style.SUCCESS(
                f"Processed {reconciled} transaction intents; {errors} errors."
            )
        )
