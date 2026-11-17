"""Permissions for quality inspection and certificate records."""

from rest_framework.permissions import BasePermission


class IsCertificateOwnerOrAdmin(BasePermission):
    """Allow the certificate issuer, the batch owner, or an administrator."""

    message = (
        "Only the certificate issuer, the batch owner, or an administrator "
        "may act on this certificate."
    )

    def has_permission(self, request, view):
        # Object-level rules below decide; this must not deny issuers before
        # has_object_permission() ever runs.
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        return bool(
            user.is_admin_role
            or obj.issued_by_id == user.id
            or obj.batch.created_by_id == user.id
            or obj.batch.farm.owner_id == user.id
        )
