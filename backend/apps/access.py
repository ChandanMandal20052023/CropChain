"""Shared visibility helpers for farm, batch and certificate records.

The rules here are deliberately small and explicit so every endpoint uses the
same answer to "may this user see this record?".

Read access:
    * administrators see everything;
    * verified inspectors see everything (they must be able to inspect any
      batch, and there is no assignment model yet);
    * a farmer/creator sees farms they own and batches they created or that
      belong to their farm;
    * any account that has already recorded an event on a batch can still see
      that batch (it took part in the journey).
"""

from django.db.models import Q

from apps.accounts.models import User

ADMIN_ROLES = frozenset({User.Role.ADMIN})


def is_admin(user):
    return bool(user and user.is_authenticated and user.is_admin_role)


def is_verified_inspector(user):
    return bool(
        user
        and user.is_authenticated
        and user.role == User.Role.INSPECTOR
        and (user.is_verified or user.is_admin_role)
    )


def can_view_all_records(user):
    return is_admin(user) or is_verified_inspector(user)


def can_view_farm(user, farm):
    if not user or not user.is_authenticated:
        return False
    if can_view_all_records(user):
        return True
    if farm.owner_id == user.id:
        return True
    active_orgs = user.organization_memberships.filter(
        is_active=True, organization__is_active=True
    ).values_list("organization_id", flat=True)
    return farm.owner.organization_memberships.filter(
        is_active=True,
        organization__is_active=True,
        organization_id__in=active_orgs,
    ).exists()


def visible_farms(user):
    """Base queryset of farms the user is allowed to read."""
    from apps.farms.models import Farm

    queryset = Farm.objects.all()
    if can_view_all_records(user):
        return queryset
    active_orgs = user.organization_memberships.filter(
        is_active=True, organization__is_active=True
    ).values_list("organization_id", flat=True)
    return queryset.filter(
        Q(owner_id=user.id)
        | Q(
            owner__organization_memberships__is_active=True,
            owner__organization_memberships__organization__is_active=True,
            owner__organization_memberships__organization_id__in=active_orgs,
        )
    ).distinct()


def can_view_batch(user, batch):
    if not user or not user.is_authenticated:
        return False
    if can_view_all_records(user):
        return True
    if batch.created_by_id == user.id or batch.farm.owner_id == user.id:
        return True
    active_orgs = user.organization_memberships.filter(
        is_active=True, organization__is_active=True
    ).values_list("organization_id", flat=True)
    if batch.farm.owner.organization_memberships.filter(
        is_active=True,
        organization__is_active=True,
        organization_id__in=active_orgs,
    ).exists():
        return True
    return batch.events.filter(actor=user).exists()


def visible_batches(user):
    """Base queryset of batches the user is allowed to read."""
    from apps.batches.models import Batch

    queryset = Batch.objects.all()
    if can_view_all_records(user):
        return queryset
    active_orgs = user.organization_memberships.filter(
        is_active=True, organization__is_active=True
    ).values_list("organization_id", flat=True)
    return queryset.filter(
        Q(created_by=user)
        | Q(farm__owner=user)
        | Q(events__actor=user)
        | Q(
            farm__owner__organization_memberships__is_active=True,
            farm__owner__organization_memberships__organization__is_active=True,
            farm__owner__organization_memberships__organization_id__in=active_orgs,
        )
    ).distinct()


def can_manage_batch(user, batch):
    """Write access to a batch: creator, farm owner, or administrator."""
    if not user or not user.is_authenticated:
        return False
    return bool(
        user.is_admin_role
        or batch.created_by_id == user.id
        or batch.farm.owner_id == user.id
    )


def can_issue_certificate(user, batch):
    """Who may attach a quality certificate to a batch."""
    if not user or not user.is_authenticated:
        return False
    return (
        user.is_admin_role
        or is_verified_inspector(user)
        or can_manage_batch(user, batch)
    )
