"""API serializers for procurement models."""

from rest_framework import serializers

from .models import PurchaseOrder, Supplier


class SupplierSerializer(serializers.ModelSerializer):
    """API serializer for supplier records."""

    class Meta:
        model = Supplier
        fields = '__all__'


class PurchaseOrderSerializer(serializers.ModelSerializer):
    """API serializer for purchase orders; the order date is server-generated."""

    class Meta:
        model = PurchaseOrder
        fields = '__all__'
        read_only_fields = ['order_date']
