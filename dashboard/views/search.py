"""Global search across the modules, grouped by record type."""

from django.db.models import Q
from django.shortcuts import render

from assets.models import Asset
from inventory.models import Inventory
from maintenance.models import MaintenanceRequest
from procurement.models import PurchaseOrder, Supplier
from dashboard.permissions import (
    ASSET_READ_ROLES, INVENTORY_READ_ROLES, MAINTENANCE_READ_ROLES,
    PROCUREMENT_READ_ROLES, SUPPLIER_READ_ROLES, can_access, in_role,
)


@can_access('ADMIN', 'MANAGER', 'WAREHOUSE', 'PROCUREMENT', 'TECHNICIAN', 'AUDITOR')
def global_search(request):
    """One search box, results grouped by module.

    Every group links straight to that record's real detail/list page - this
    view does no editing.
    """
    q = request.GET.get('q', '').strip()
    results = {
        'assets': [],
        'inventory': [],
        'maintenance': [],
        'procurement': [],
        'suppliers': [],
    }

    if q:
        if in_role(request.user, ASSET_READ_ROLES):
            results['assets'] = Asset.objects.select_related('category', 'location').filter(
                Q(name__icontains=q) | Q(serial_number__icontains=q) | Q(tag_code__icontains=q)
            )[:15]

        if in_role(request.user, INVENTORY_READ_ROLES):
            results['inventory'] = Inventory.objects.select_related('category').filter(
                Q(item_name__icontains=q) | Q(sku__icontains=q)
            )[:15]

        if in_role(request.user, MAINTENANCE_READ_ROLES):
            results['maintenance'] = MaintenanceRequest.objects.select_related('asset').filter(
                Q(title__icontains=q) | Q(description__icontains=q) | Q(asset__name__icontains=q)
            )[:15]

        if in_role(request.user, PROCUREMENT_READ_ROLES):
            results['procurement'] = PurchaseOrder.objects.select_related('supplier').filter(
                Q(supplier__name__icontains=q) | Q(id__icontains=q)
            )[:15]

        if in_role(request.user, SUPPLIER_READ_ROLES):
            results['suppliers'] = Supplier.objects.filter(
                Q(name__icontains=q) | Q(contact_person__icontains=q) | Q(email__icontains=q)
            )[:15]

    total = sum(len(v) for v in results.values())

    return render(request, 'dashboard/search_results.html', {
        'title': 'Search',
        'section': 'search',
        'q': q,
        'results': results,
        'total': total,
    })
