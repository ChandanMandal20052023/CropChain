"""API views for the audit log."""

from django.db.models import Q
from rest_framework import generics
from rest_framework.response import Response

from .models import AuditLog
from .permissions import IsAuditAdmin
from .serializers import AuditLogSerializer


class AuditLogListView(generics.ListAPIView):
    """Return audit log entries, ordered newest first."""

    permission_classes = [IsAuditAdmin]
    serializer_class = AuditLogSerializer
    queryset = AuditLog.objects.all()
    pagination_class = None

    def get_queryset(self):
        queryset = AuditLog.objects.all()
        params = self.request.query_params

        search = params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(action__icontains=search)
                | Q(entity_type__icontains=search)
                | Q(entity_id__icontains=search)
                | Q(actor_email__icontains=search)
                | Q(request_id__icontains=search)
            )

        request_id = params.get("request_id", "").strip()
        if request_id:
            queryset = queryset.filter(request_id=request_id)

        return queryset.order_by("-created_at", "-id")


class AuditLogByRequestIDView(generics.ListAPIView):
    """Return every audit entry sharing one correlation/request ID.

    ``request_id`` is not unique in the schema, so the response is a list
    (a single-object retrieve would raise MultipleObjectsReturned).
    """

    permission_classes = [IsAuditAdmin]
    serializer_class = AuditLogSerializer
    pagination_class = None

    def get(self, request, request_id):
        entries = AuditLog.objects.filter(request_id=request_id).order_by(
            "-created_at", "-id"
        )
        if not entries.exists():
            return Response(
                {"detail": "No audit entries found for this request ID."},
                status=404,
            )
        return Response(self.get_serializer(entries, many=True).data)
