from rest_framework import viewsets

from .models import AuditLog, Department, User
from .serializers import AuditLogSerializer, DepartmentSerializer, UserSerializer
from dashboard.permissions import AUDIT_READ_ROLES, api_role_permission


class DepartmentViewSet(viewsets.ModelViewSet):
    """CRUD API for departments."""

    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    permission_classes = [api_role_permission(('ADMIN',))]


class UserViewSet(viewsets.ModelViewSet):
    """UC-8: Manage Users and Roles"""

    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [api_role_permission(('ADMIN',))]


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only API for the audit trail."""

    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    permission_classes = [api_role_permission(AUDIT_READ_ROLES, write_roles=())]
