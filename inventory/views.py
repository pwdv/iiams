"""Inventory API, including the low-stock report."""

from django.db.models import F
from rest_framework import decorators, response, viewsets

from .models import Inventory
from .serializers import InventorySerializer
from dashboard.permissions import INVENTORY_READ_ROLES, api_role_permission


class InventoryViewSet(viewsets.ModelViewSet):
    """UC-3: Receive Stock / UC-4: Issue Stock / UC-9: Cycle Count"""

    queryset = Inventory.objects.all()
    serializer_class = InventorySerializer
    permission_classes = [api_role_permission(INVENTORY_READ_ROLES)]

    @decorators.action(detail=False, methods=['get'])
    def low_stock(self, request):
        """UC-6 helper: items at/below reorder level."""
        items = self.get_queryset().filter(
            quantity_on_hand__lte=F('reorder_level')
        )
        serializer = self.get_serializer(items, many=True)
        return response.Response(serializer.data)
