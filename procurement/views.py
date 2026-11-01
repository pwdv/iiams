"""API views for procurement models."""

from rest_framework import viewsets

from .models import PurchaseOrder, Supplier
from .serializers import PurchaseOrderSerializer, SupplierSerializer
from dashboard.permissions import (
    PROCUREMENT_READ_ROLES, SUPPLIER_READ_ROLES, api_role_permission,
)


class SupplierViewSet(viewsets.ModelViewSet):
    """Read/write API for supplier records."""

    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    permission_classes = [api_role_permission(SUPPLIER_READ_ROLES)]


class PurchaseOrderViewSet(viewsets.ReadOnlyModelViewSet):
    """UC-6: Generate Automatic Purchase Order"""

    queryset = PurchaseOrder.objects.all()
    serializer_class = PurchaseOrderSerializer
    permission_classes = [api_role_permission(PROCUREMENT_READ_ROLES, write_roles=())]
