"""Procurement lists and supplier/purchase-order CRUD forms."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from procurement.models import PurchaseOrder, Supplier

from dashboard.forms import POForm, SupplierForm
from dashboard.permissions import (
    CAN_MANAGE_PROCUREMENT, PROCUREMENT_READ_ROLES, SUPPLIER_READ_ROLES,
    can_access, in_role, require_role,
)
from dashboard.reports import export_response
from dashboard.utils import form_page
from users.notify import notify


@can_access(*PROCUREMENT_READ_ROLES)
def procurement_page(request):
    qs = PurchaseOrder.objects.select_related('supplier', 'requested_by').all()
    columns = [
        'id', 'supplier', 'requested_by', 'order_date', 'expected_delivery',
        'status', 'total_value',
    ]

    export = request.GET.get('export')
    if export in ('xlsx', 'pdf'):
        return export_response(export, 'purchase_orders', 'Purchase Orders', columns, qs)

    return render(request, 'dashboard/list.html', {
        'title': 'Purchase Orders',
        'section': 'procurement',
        'items': qs,
        'columns': columns,
        'create_url': 'po_create',
        'scroll_table': True,
        'extra_url': 'invoices',
        'extra_label': 'Invoices',
        'can_edit': in_role(request.user, CAN_MANAGE_PROCUREMENT),
    })


@can_access(*SUPPLIER_READ_ROLES)
def suppliers_page(request):
    qs = Supplier.objects.all()
    columns = ['name', 'contact_person', 'email', 'phone', 'performance_score']

    export = request.GET.get('export')
    if export in ('xlsx', 'pdf'):
        return export_response(export, 'suppliers', 'Suppliers', columns, qs)

    return render(request, 'dashboard/list.html', {
        'title': 'Suppliers',
        'section': 'suppliers',
        'items': qs,
        'columns': columns,
        'create_url': 'supplier_create',
        'can_edit': in_role(request.user, CAN_MANAGE_PROCUREMENT),
    })


@login_required
@require_role(*CAN_MANAGE_PROCUREMENT)
def supplier_create(request):
    return form_page(
        request,
        SupplierForm(request.POST or None),
        'Add Supplier',
        'suppliers',
        table='Supplier',
    )


@login_required
@require_role(*CAN_MANAGE_PROCUREMENT)
def supplier_edit(request, pk):
    obj = get_object_or_404(Supplier, pk=pk)
    return form_page(
        request,
        SupplierForm(request.POST or None, instance=obj),
        'Edit Supplier',
        'suppliers',
        obj,
        'Supplier',
    )


@login_required
@require_role(*CAN_MANAGE_PROCUREMENT)
def po_create(request):
    return form_page(
        request,
        POForm(request.POST or None),
        'Create Purchase Order',
        'procurement',
        table='PurchaseOrder',
    )


@login_required
@require_role(*CAN_MANAGE_PROCUREMENT)
def po_edit(request, pk):
    """Edit a PO; notify the requester when its status moves forward."""
    obj = get_object_or_404(PurchaseOrder, pk=pk)
    old_status = obj.status

    def notify_status_change(po, is_new):
        if po.status != old_status and po.requested_by and po.status in (
            PurchaseOrder.Status.SENT,
            PurchaseOrder.Status.PARTIALLY_DELIVERED,
            PurchaseOrder.Status.DELIVERED,
        ):
            notify(
                po.requested_by,
                f'PO-{po.pk} ({po.supplier}) is now {po.get_status_display()}.',
                level='INFO',
                link='/procurement/',
            )

    return form_page(
        request,
        POForm(request.POST or None, instance=obj),
        'Edit Purchase Order',
        'procurement',
        obj,
        'PurchaseOrder',
        on_save=notify_status_change,
    )
