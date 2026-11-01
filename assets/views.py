from rest_framework import viewsets

from .models import Asset, Category, Location
from .serializers import AssetSerializer, CategorySerializer, LocationSerializer
from dashboard.permissions import ASSET_READ_ROLES, api_role_permission


class CategoryViewSet(viewsets.ModelViewSet):
    """CRUD API for asset categories."""

    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [api_role_permission(('ADMIN', 'MANAGER', 'WAREHOUSE', 'TECHNICIAN', 'AUDITOR'))]


class LocationViewSet(viewsets.ModelViewSet):
    """CRUD API for asset locations."""

    queryset = Location.objects.all()
    serializer_class = LocationSerializer
    permission_classes = [api_role_permission(ASSET_READ_ROLES)]


class AssetViewSet(viewsets.ModelViewSet):
    """UC-1: Register New Asset / UC-2: Track Asset Location"""

    queryset = Asset.objects.all()
    serializer_class = AssetSerializer
    permission_classes = [api_role_permission(ASSET_READ_ROLES)]
