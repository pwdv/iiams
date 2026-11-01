from rest_framework import viewsets

from .models import MaintenanceRequest
from .serializers import MaintenanceRequestSerializer
from dashboard.permissions import MAINTENANCE_READ_ROLES, api_role_permission


class MaintenanceViewSet(viewsets.ModelViewSet):
    """CRUD API for maintenance work orders."""

    queryset = MaintenanceRequest.objects.all()
    serializer_class = MaintenanceRequestSerializer
    permission_classes = [api_role_permission(MAINTENANCE_READ_ROLES)]
