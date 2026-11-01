"""Admin registration for procurement models."""

from django.contrib import admin

from .models import PurchaseOrder, Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    """Admin view for supplier records."""

    list_display = ('name', 'contact_person', 'email', 'performance_score')
    search_fields = ('name',)


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    """Admin view for purchase orders."""

    list_display = ('id', 'supplier', 'status', 'order_date', 'expected_delivery', 'total_value')
    list_filter = ('status', 'supplier')
