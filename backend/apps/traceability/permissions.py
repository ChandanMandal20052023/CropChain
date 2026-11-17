"""Permissions for batch traceability events."""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.batches.models import Batch

#: Roles that participate in the supply chain and may record events.
OPERATIONAL_ROLES = frozenset(
    {
        "supplier",
        "warehouse",
        "transporter",
        "processor",
        "inspector",
        "retailer",
    }
)


class IsBatchEventActorOrAdmin(BasePermission):
    """Only verified supply-chain actors (or administrators) may submit events."""

    message = (
        "Only a verified supply-chain account may record traceability events."
    )

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_admin_role:
            return True
        if not user.is_verified:
            return False

        # Reads are additionally scoped to visible batches by the view.
        if request.method in SAFE_METHODS:
            return True

        batch_code = (view.kwargs or {}).get("batch_code", "")
        batch = (
            Batch.objects.select_related("farm")
            .filter(batch_code=batch_code)
            .first()
        )
        if batch is None:
            # Let the view answer with a 404 rather than a misleading 403.
            return True

        if user.role == "farmer":
            return (
                batch.created_by_id == user.id
                or batch.farm.owner_id == user.id
            )
        return user.role in OPERATIONAL_ROLES

    def has_object_permission(self, request, view, obj):
        return bool(
            request.user.is_admin_role
            or obj.actor_id == request.user.id
            or obj.batch.created_by_id == request.user.id
            or obj.batch.farm.owner_id == request.user.id
        )
