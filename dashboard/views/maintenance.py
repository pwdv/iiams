"""Maintenance work orders, including the parts consumed from inventory."""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from inventory.models import Inventory
from maintenance.models import MaintenanceRequest
from simulation.models import InventoryTransaction

from dashboard.forms import MaintenanceForm, PartForm
from dashboard.permissions import CAN_MANAGE_MAINTENANCE, MAINTENANCE_READ_ROLES, can_access, in_role, require_role
from dashboard.reports import export_response
from dashboard.utils import form_page, record_audit
from users.notify import notify, notify_many

User = get_user_model()


@can_access(*MAINTENANCE_READ_ROLES)
def maintenance_page(request):
    qs = MaintenanceRequest.objects.select_related('asset', 'technician').all()
    columns = [
        'id', 'title', 'asset', 'maintenance_type', 'priority', 'technician',
        'scheduled_date', 'status', 'cost',
    ]

    export = request.GET.get('export')
    if export in ('xlsx', 'pdf'):
        return export_response(export, 'maintenance', 'Maintenance Work Orders', columns, qs)

    return render(request, 'dashboard/list.html', {
        'title': 'Maintenance Work Orders',
        'section': 'maintenance',
        'items': qs,
        'scroll_table': True,
        'columns': columns,
        'can_edit': in_role(request.user, CAN_MANAGE_MAINTENANCE),
    })


@can_access(*MAINTENANCE_READ_ROLES)
def maintenance_detail(request, pk):
    """Work order detail, including the Parts Used sub-feature.

    Recording a part consumes it from Inventory (with the same over-issue
    guard used by the Inventory Issue flow) and logs an InventoryTransaction
    for the trail.
    """
    wo = get_object_or_404(MaintenanceRequest.objects.select_related('asset', 'technician'), pk=pk)
    can_manage = in_role(request.user, CAN_MANAGE_MAINTENANCE)
    parts = wo.parts_used.select_related('item').all()
    part_errors = []

    if request.method == 'POST':
        if not can_manage:
            return HttpResponseForbidden()

        part_form = PartForm(request.POST)
        if part_form.is_valid():
            item = part_form.cleaned_data['item']
            quantity = part_form.cleaned_data['quantity']

            if quantity > item.quantity_on_hand:
                part_errors.append(
                    f'Only {item.quantity_on_hand} units of {item.item_name} '
                    'are currently available.'
                )
            else:
                with transaction.atomic():
                    item = Inventory.objects.select_for_update().get(pk=item.pk)
                    if quantity > item.quantity_on_hand:
                        part_errors.append(
                            f'Only {item.quantity_on_hand} units of {item.item_name} '
                            'are currently available.'
                        )
                    else:
                        was_above_reorder = item.quantity_on_hand > item.reorder_level
                        item.quantity_on_hand -= quantity
                        item.save(update_fields=['quantity_on_hand'])

                        part = part_form.save(commit=False)
                        part.maintenance = wo
                        part.save()

                        InventoryTransaction.objects.create(
                            item=item,
                            movement=InventoryTransaction.Movement.OUTBOUND,
                            quantity=quantity,
                            reference=f'Used on WO-{wo.pk}',
                            actor_name=request.user.get_full_name() or request.user.username,
                        )
                        record_audit(request, 'CREATE', 'MaintenancePart', part)
                        if was_above_reorder and item.needs_reorder:
                            recipients = User.objects.filter(
                                role__in=['ADMIN', 'MANAGER', 'WAREHOUSE', 'PROCUREMENT'],
                                is_active=True,
                            )
                            notify_many(
                                recipients,
                                f'{item.item_name} dropped to {item.quantity_on_hand} units '
                                '— at or below reorder level.',
                                level='WARNING',
                                link=f'/inventory/{item.pk}/',
                            )
                        messages.success(
                            request,
                            f'{quantity} x {item.item_name} recorded on WO-{wo.pk}.',
                        )
                        return redirect('maintenance_detail', pk=wo.pk)
        else:
            part_errors = [e for errs in part_form.errors.values() for e in errs]
    else:
        part_form = PartForm()

    return render(request, 'dashboard/maintenance_detail.html', {
        'title': 'Work Order Detail',
        'section': 'maintenance',
        'wo': wo,
        'parts': parts,
        'parts_cost': sum((p.total_cost for p in parts), Decimal('0')),
        'part_form': part_form,
        'part_errors': part_errors,
        'can_manage': can_manage,
    })


@login_required
@require_role(*CAN_MANAGE_MAINTENANCE)
def maintenance_create(request):
    def notify_technician(wo, is_new):
        if wo.technician:
            notify(
                wo.technician,
                f'You were assigned to work order "{wo.title}".',
                level='WARNING' if wo.priority == wo.Priority.CRITICAL else 'INFO',
                link=f'/maintenance/{wo.pk}/',
            )

    return form_page(
        request,
        MaintenanceForm(request.POST or None),
        'Create Work Order',
        'maintenance',
        table='Maintenance',
        on_save=notify_technician,
    )


@login_required
@require_role(*CAN_MANAGE_MAINTENANCE)
def maintenance_edit(request, pk):
    obj = get_object_or_404(MaintenanceRequest, pk=pk)
    old_technician_id = obj.technician_id

    def notify_technician(wo, is_new):
        if wo.technician and wo.technician_id != old_technician_id:
            notify(
                wo.technician,
                f'You were assigned to work order "{wo.title}".',
                level='WARNING' if wo.priority == wo.Priority.CRITICAL else 'INFO',
                link=f'/maintenance/{wo.pk}/',
            )

    return form_page(
        request,
        MaintenanceForm(request.POST or None, instance=obj),
        'Edit Work Order',
        'maintenance',
        obj,
        'Maintenance',
        on_save=notify_technician,
    )
