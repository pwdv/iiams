"""Inventory list, detail, and the receive/issue stock movements."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from inventory.models import Inventory
from simulation.models import InventoryTransaction

from dashboard.forms import InventoryForm
from dashboard.permissions import CAN_MANAGE_INVENTORY, INVENTORY_READ_ROLES, can_access, in_role, require_role
from dashboard.reports import export_response
from dashboard.utils import form_page, record_audit
from users.notify import notify_many

User = get_user_model()


@can_access(*INVENTORY_READ_ROLES)
def inventory_page(request):
    """Inventory list with search, stock-status filter and export."""
    qs = Inventory.objects.select_related('category', 'supplier').all().order_by('item_name')
    q = request.GET.get('q', '').strip()
    status = request.GET.get('status', '').strip()

    if q:
        qs = qs.filter(
            Q(item_name__icontains=q)
            | Q(sku__icontains=q)
            | Q(category__name__icontains=q)
            | Q(supplier__name__icontains=q)
        )

    if status == 'LOW':
        qs = qs.filter(quantity_on_hand__lte=F('reorder_level'))
    elif status == 'IN_STOCK':
        qs = qs.filter(quantity_on_hand__gt=F('reorder_level'))

    columns = ['item_name', 'sku', 'category', 'supplier', 'quantity_on_hand', 'reorder_level']

    export = request.GET.get('export')
    if export in ('xlsx', 'pdf'):
        return export_response(export, 'inventory', 'Inventory', columns, qs)

    return render(request, 'dashboard/list.html', {
        'title': 'Inventory',
        'section': 'inventory',
        'items': qs,
        'search': q,
        'status_options': [('IN_STOCK', 'In Stock'), ('LOW', 'Reorder Required')],
        'selected_status': status,
        'columns': columns,
        'create_url': 'inventory_create',
        'can_edit': in_role(request.user, CAN_MANAGE_INVENTORY),
        'scroll_table': True,
    })


@can_access(*INVENTORY_READ_ROLES)
def inventory_detail(request, pk):
    item = get_object_or_404(Inventory.objects.select_related('category', 'supplier'), pk=pk)
    transactions = InventoryTransaction.objects.filter(item=item)[:50]

    return render(request, 'dashboard/inventory_detail.html', {
        'title': 'Inventory Item',
        'section': 'inventory',
        'item': item,
        'transactions': transactions,
        'can_manage': in_role(request.user, CAN_MANAGE_INVENTORY),
    })


def _inventory_movement(request, pk, movement):
    """Receive or issue stock, updating the item, trail and audit log in one transaction."""
    if not in_role(request.user, CAN_MANAGE_INVENTORY):
        return HttpResponseForbidden('You do not have permission to move inventory.')

    item = get_object_or_404(Inventory, pk=pk)

    if request.method == 'POST':
        try:
            quantity = int(request.POST.get('quantity', '0'))
        except (TypeError, ValueError):
            quantity = 0

        reference = request.POST.get('reference', '').strip()
        department = request.POST.get('department', '').strip()

        errors = []

        if quantity <= 0:
            errors.append('Quantity must be greater than zero.')

        if movement == InventoryTransaction.Movement.OUTBOUND and quantity > item.quantity_on_hand:
            errors.append(f'Only {item.quantity_on_hand} units are currently available.')

        if not reference:
            errors.append('Reference is required.')

        if movement == InventoryTransaction.Movement.OUTBOUND and not department:
            errors.append('Department is required for an outbound issue.')

        if not errors:
            with transaction.atomic():
                item = Inventory.objects.select_for_update().get(pk=item.pk)

                if movement == InventoryTransaction.Movement.INBOUND:
                    item.quantity_on_hand += quantity
                else:
                    # Guard against over-issuing: re-check the live stock level
                    # inside the locked transaction before deducting.
                    if quantity > item.quantity_on_hand:
                        errors.append(
                            f'Only {item.quantity_on_hand} units are currently available.'
                        )
                    else:
                        was_above_reorder = item.quantity_on_hand > item.reorder_level
                        item.quantity_on_hand -= quantity

                if not errors:
                    item.save(update_fields=['quantity_on_hand'])

                    movement_reference = reference
                    if department:
                        movement_reference = f'{department} · {reference}'

                    InventoryTransaction.objects.create(
                        item=item,
                        movement=movement,
                        quantity=quantity,
                        reference=movement_reference,
                        actor_name=request.user.get_full_name() or request.user.username,
                    )

                    record_audit(request, 'UPDATE', 'Inventory', item)

                    if (
                        movement == InventoryTransaction.Movement.OUTBOUND
                        and was_above_reorder
                        and item.needs_reorder
                    ):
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

                    direction = (
                        'received into'
                        if movement == InventoryTransaction.Movement.INBOUND
                        else 'issued from'
                    )
                    messages.success(
                        request,
                        f'{quantity} units {direction} {item.item_name}. '
                        f'Current stock: {item.quantity_on_hand}.',
                    )
                    return redirect('inventory_detail', pk=item.pk)

        return render(request, 'dashboard/inventory_movement.html', {
            'title': (
                'Receive Stock'
                if movement == InventoryTransaction.Movement.INBOUND
                else 'Issue Stock'
            ),
            'section': 'inventory',
            'item': item,
            'movement': movement,
            'is_inbound': movement == InventoryTransaction.Movement.INBOUND,
            'errors': errors,
            'quantity': request.POST.get('quantity', ''),
            'reference': reference,
            'department': department,
        })

    return render(request, 'dashboard/inventory_movement.html', {
        'title': (
            'Receive Stock'
            if movement == InventoryTransaction.Movement.INBOUND
            else 'Issue Stock'
        ),
        'section': 'inventory',
        'item': item,
        'movement': movement,
        'is_inbound': movement == InventoryTransaction.Movement.INBOUND,
        'errors': [],
        'quantity': '',
        'reference': '',
        'department': '',
    })


@login_required
def inventory_receive(request, pk):
    return _inventory_movement(request, pk, InventoryTransaction.Movement.INBOUND)


@login_required
def inventory_issue(request, pk):
    return _inventory_movement(request, pk, InventoryTransaction.Movement.OUTBOUND)


@login_required
@require_role(*CAN_MANAGE_INVENTORY)
def inventory_create(request):
    return form_page(
        request,
        InventoryForm(request.POST or None),
        'Add Inventory Item',
        'inventory',
        table='Inventory',
    )


@login_required
@require_role(*CAN_MANAGE_INVENTORY)
def inventory_edit(request, pk):
    obj = get_object_or_404(Inventory, pk=pk)
    return form_page(
        request,
        InventoryForm(request.POST or None, instance=obj),
        'Edit Inventory Item',
        'inventory',
        obj,
        'Inventory',
    )
