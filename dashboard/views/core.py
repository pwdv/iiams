"""Dashboard home, operations console, audit log and admin pages."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F, Q, Sum
from django.shortcuts import redirect, render
from django.urls import reverse

from assets.models import Asset, Category, Location
from inventory.models import Inventory
from maintenance.models import MaintenanceRequest
from procurement.models import Invoice, PurchaseOrder
from users.models import AuditLog, Department

from dashboard.permissions import (
    ASSET_READ_ROLES, AUDIT_READ_ROLES, INVOICE_READ_ROLES, INVENTORY_READ_ROLES,
    MAINTENANCE_READ_ROLES, PROCUREMENT_READ_ROLES, ROLE_PERMISSIONS, can_access,
    in_role,
)

User = get_user_model()

# Who may see invoice discrepancies on the dashboard. Technicians never get
# any procurement figures, so the query is guarded instead of filtered later.
INVOICE_ALERT_ROLES = INVOICE_READ_ROLES

# How many rows the console shows in each list.
INVENTORY_ROWS = 8
ATTENTION_ROWS = 6


@login_required
def home(request):
    return redirect('dashboard')


@login_required
def dashboard(request):
    """The operations console: headline numbers, alerts and stock health.

    Also carries the filtered inventory table shown at the bottom of the page.
    """
    user = request.user
    can_view_assets = in_role(user, ASSET_READ_ROLES)
    can_view_inventory = in_role(user, INVENTORY_READ_ROLES)
    can_view_maintenance = in_role(user, MAINTENANCE_READ_ROLES)
    can_view_procurement = in_role(user, PROCUREMENT_READ_ROLES)
    can_view_audit = in_role(user, AUDIT_READ_ROLES)
    can_view_value = in_role(user, ('ADMIN', 'MANAGER', 'AUDITOR'))

    inventory = list(Inventory.objects.select_related('category', 'supplier')) if can_view_inventory else []
    low_items = [i for i in inventory if i.needs_reorder]

    context = {
        'title': 'Operations Dashboard',
        'section': 'dashboard',
        'can_view_assets': can_view_assets,
        'can_view_inventory': can_view_inventory,
        'can_view_maintenance': can_view_maintenance,
        'can_view_procurement': can_view_procurement,
        'can_view_audit': can_view_audit,
        'can_view_value': can_view_value,
        'total_assets': Asset.objects.count() if can_view_assets else 0,
        'active_assets': Asset.objects.filter(status=Asset.Status.ACTIVE).count() if can_view_assets else 0,
        'maintenance_assets': Asset.objects.filter(status=Asset.Status.MAINTENANCE).count() if can_view_assets else 0,
        'retired_assets': Asset.objects.filter(status=Asset.Status.RETIRED).count() if can_view_assets else 0,
        'asset_value': (Asset.objects.aggregate(v=Sum('current_value'))['v'] or Decimal('0')) if can_view_value else Decimal('0'),
        'inventory_units': (Inventory.objects.aggregate(t=Sum('quantity_on_hand'))['t'] or 0) if can_view_inventory else 0,
        'low_count': len(low_items),
        'open_work_orders': MaintenanceRequest.objects.exclude(
            status__in=[
                MaintenanceRequest.Status.COMPLETED,
                MaintenanceRequest.Status.CANCELLED,
            ],
        ).count() if can_view_maintenance else 0,
        'pending_pos': PurchaseOrder.objects.exclude(
            status__in=[
                PurchaseOrder.Status.DELIVERED,
                PurchaseOrder.Status.CANCELLED,
            ],
        ).count() if can_view_procurement else 0,
        'recent_assets': Asset.objects.select_related('category', 'location').order_by('-id')[:6] if can_view_assets else [],
        'categories': stock_health() if can_view_inventory else [],
    }
    context.update(attention_items(request))
    context.update(inventory_rows(request))
    context['recent_activity'] = (
        AuditLog.objects.select_related('user').order_by('-timestamp')[:6]
    ) if can_view_audit else []
    return render(request, 'dashboard/dashboard.html', context)


def stock_health():
    """How much of every category is above its reorder level.

    The counts come from the database: `total` is the number of SKUs and
    `low` the number of them at or below their own reorder level, so the
    rest is healthy.
    """
    counts = (
        Inventory.objects
        .values('category_id')
        .annotate(
            total=Count('id'),
            low=Count('id', filter=Q(quantity_on_hand__lte=F('reorder_level'))),
        )
    )
    by_category = {row['category_id']: row for row in counts}

    categories = []
    for category in Category.objects.filter(pk__in=by_category):
        row = by_category[category.pk]
        category.total = row['total']
        category.low = row['low']
        category.healthy = row['total'] - row['low']
        category.pct = round(category.healthy / category.total * 100) if category.total else 100
        categories.append(category)
    categories.sort(key=lambda category: (-category.total, category.name))
    return categories


def attention_items(request):
    """The rows of the "Needs attention" panel.

    Three sources feed it: stock at or below the reorder level, open work
    orders and invoices with a discrepancy. Everything is a plain dict so the
    template can render one row shape for all of them.
    """
    attention = []

    if in_role(request.user, INVENTORY_READ_ROLES):
        low_items = (
        Inventory.objects
        .filter(quantity_on_hand__lte=F('reorder_level'))
        .order_by('item_name')[:4]
        )
    else:
        low_items = []
    for item in low_items:
        attention.append({
            'kind': 'Stock',
            'tone': 'warn',
            'title': item.item_name,
            'meta': f'{item.quantity_on_hand} units · reorder at {item.reorder_level}',
            'url': reverse('inventory_detail', args=[item.pk]),
        })

    open_orders = (
        MaintenanceRequest.objects
        .filter(status=MaintenanceRequest.Status.OPEN)
        .select_related('asset')[:4]
    ) if in_role(request.user, MAINTENANCE_READ_ROLES) else []
    for order in open_orders:
        attention.append({
            'kind': 'Maintenance',
            'tone': 'warn',
            'title': order.title,
            'meta': order.asset.name,
            'url': reverse('maintenance_detail', args=[order.pk]),
        })

    if in_role(request.user, INVOICE_ALERT_ROLES):
        discrepancies = (
            Invoice.objects
            .filter(status=Invoice.Status.DISCREPANCY)
            .select_related('po')[:4]
        )
        for invoice in discrepancies:
            attention.append({
                'kind': 'Invoice',
                'tone': 'danger',
                'title': f'Invoice {invoice.invoice_number}',
                'meta': f'PO-{invoice.po_id} · discrepancy',
                'url': reverse('invoice_detail', args=[invoice.pk]),
            })

    # Problems first, then the warnings.
    attention.sort(key=lambda row: 0 if row['tone'] == 'danger' else 1)
    attention = attention[:ATTENTION_ROWS]
    return {'attention': attention, 'attention_count': len(attention)}


def inventory_rows(request):
    """The console's inventory table: search, status filter and a row limit."""
    if not in_role(request.user, INVENTORY_READ_ROLES):
        return {
            'inventory_rows': [], 'map_search': '', 'map_status': '',
            'map_all_count': 0, 'map_low_count': 0, 'map_stock_count': 0,
        }
    q = request.GET.get('q', '').strip()
    status = request.GET.get('status', '').strip()

    base = Inventory.objects.select_related('category', 'supplier')
    if q:
        base = base.filter(
            Q(item_name__icontains=q)
            | Q(sku__icontains=q)
            | Q(category__name__icontains=q)
            | Q(supplier__name__icontains=q)
        )

    low_qs = base.filter(quantity_on_hand__lte=F('reorder_level'))
    stock_qs = base.filter(quantity_on_hand__gt=F('reorder_level'))

    if status == 'LOW':
        qs = low_qs
    elif status == 'IN_STOCK':
        qs = stock_qs
    else:
        qs = base

    # Items that need a reorder come first, then everything else by name.
    rows = list(
        qs.order_by(F('quantity_on_hand') - F('reorder_level'), 'item_name')[:INVENTORY_ROWS]
    )

    return {
        'inventory_rows': rows,
        'map_search': q,
        'map_status': status,
        'map_all_count': base.count(),
        'map_low_count': low_qs.count(),
        'map_stock_count': stock_qs.count(),
    }


@can_access('ADMIN', 'MANAGER', 'AUDITOR')
def audit_page(request):
    return render(request, 'dashboard/audit.html', {
        'logs': AuditLog.objects.select_related('user')[:100],
    })


@can_access('ADMIN')
def admin_console(request):
    return render(request, 'dashboard/admin_console.html', {
        'roles': ROLE_PERMISSIONS,
        'users': User.objects.all(),
        'departments': Department.objects.all(),
        'categories': Category.objects.all(),
        'locations': Location.objects.all(),
    })


@login_required
def settings_page(request):
    return render(request, 'dashboard/settings.html', {
        'section': 'settings',
        'title': 'Settings',
    })
