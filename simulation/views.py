"""API views for simulation models."""

from rest_framework import viewsets

from .models import SensorReading
from .serializers import SensorReadingSerializer
from dashboard.permissions import api_role_permission


class SensorReadingViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only simulation readings exposed through the API."""

    queryset = SensorReading.objects.all()
    serializer_class = SensorReadingSerializer
    permission_classes = [api_role_permission(('ADMIN', 'TECHNICIAN'), write_roles=())]
