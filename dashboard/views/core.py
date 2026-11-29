"""Dashboard home, operations console, audit log and admin pages."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F, Q, Sum
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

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
    """The operations console: headline numbers, alerts and health gauges.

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
        'gauges': health_gauges(user),
    }
    context.update(attention_items(request))
    context.update(inventory_rows(request))
    context['recent_activity'] = (
        AuditLog.objects.select_related('user').order_by('-timestamp')[:6]
    ) if can_view_audit else []
    return render(request, 'dashboard/dashboard.html', context)


# A gauge at or above HEALTHY_AT is green, at or above WATCH_AT amber, below red.
HEALTHY_AT = 80
WATCH_AT = 50
GAUGE_STATES = {
    'ok': 'Healthy', 'warn': 'Watch', 'danger': 'Critical', 'idle': 'No data',
}


def gauge(label, hint, good, total, detail, url):
    """One dial: `good` out of `total` as a percentage, coloured by how healthy it is.

    With nothing to measure (`total` is 0) the dial is grey and shows no number,
    so an empty system never looks healthy or broken by accident.
    """
    pct = round(good / total * 100) if total else None
    if pct is None:
        tone = 'idle'
    elif pct >= HEALTHY_AT:
        tone = 'ok'
    elif pct >= WATCH_AT:
        tone = 'warn'
    else:
        tone = 'danger'
    return {
        'label': label,
        'hint': hint,
        'pct': pct,
        # The dial is a 270 degree arc drawn on a path of length 400, so 100%
        # is 300 units. Whole numbers keep the SVG free of locale decimals.
        'arc': round(pct * 3) if pct is not None else 0,
        'tone': tone,
        'state': GAUGE_STATES[tone],
        'detail': detail,
        'url': url,
    }


def health_gauges(user):
    """The "Operations health" dials, limited to what this role may see.

    Every dial is a share of "things that are fine" out of "things measured",
    all counted in the database:

    * stock health        SKUs above their reorder level
    * stock availability  SKUs that are not at zero
    * asset availability  assets in service, not under maintenance or lost
    * maintenance on time open work orders that are not past their scheduled date
    * deliveries on time  open purchase orders not past their expected date
    * invoice accuracy    processed invoices without a discrepancy
    """
    gauges = []

    if in_role(user, INVENTORY_READ_ROLES):
        stock = Inventory.objects.aggregate(
            total=Count('id'),
            low=Count('id', filter=Q(quantity_on_hand__lte=F('reorder_level'))),
            out=Count('id', filter=Q(quantity_on_hand=0)),
        )
        url = reverse('inventory')
        gauges.append(gauge(
            'Stock health', 'SKUs above reorder level',
            stock['total'] - stock['low'], stock['total'],
            f"{stock['low']} of {stock['total']} SKUs need reordering", url,
        ))
        gauges.append(gauge(
            'Stock availability', 'SKUs with units on hand',
            stock['total'] - stock['out'], stock['total'],
            f"{stock['out']} out of stock", url,
        ))

    if in_role(user, ASSET_READ_ROLES):
        fleet = Asset.objects.aggregate(
            active=Count('id', filter=Q(status=Asset.Status.ACTIVE)),
            maintenance=Count('id', filter=Q(status=Asset.Status.MAINTENANCE)),
            unknown=Count('id', filter=Q(status=Asset.Status.UNKNOWN)),
        )
        in_scope = fleet['active'] + fleet['maintenance'] + fleet['unknown']
        gauges.append(gauge(
            'Asset availability', 'Assets in service',
            fleet['active'], in_scope,
            f"{fleet['maintenance']} in maintenance · {fleet['unknown']} unlocated",
            reverse('assets'),
        ))

    if in_role(user, MAINTENANCE_READ_ROLES):
        open_orders = MaintenanceRequest.objects.filter(status__in=[
            MaintenanceRequest.Status.OPEN,
            MaintenanceRequest.Status.IN_PROGRESS,
            MaintenanceRequest.Status.ON_HOLD,
        ])
        total = open_orders.count()
        overdue = open_orders.filter(scheduled_date__lt=timezone.now()).count()
        gauges.append(gauge(
            'Maintenance on time', 'Open work orders not overdue',
            total - overdue, total,
            f'{overdue} overdue of {total} open', reverse('maintenance'),
        ))

    if in_role(user, PROCUREMENT_READ_ROLES):
        in_transit = PurchaseOrder.objects.filter(status__in=[
            PurchaseOrder.Status.SENT,
            PurchaseOrder.Status.PARTIALLY_DELIVERED,
        ])
        total = in_transit.count()
        late = in_transit.filter(expected_delivery__lt=timezone.localdate()).count()
        gauges.append(gauge(
            'Deliveries on time', 'Open orders within expected date',
            total - late, total,
            f'{late} late of {total} in transit', reverse('procurement'),
        ))

    if in_role(user, INVOICE_ALERT_ROLES):
        processed = Invoice.objects.exclude(status=Invoice.Status.PENDING)
        total = processed.count()
        bad = processed.filter(status=Invoice.Status.DISCREPANCY).count()
        gauges.append(gauge(
            'Invoice accuracy', 'Invoices without a discrepancy',
            total - bad, total,
            f'{bad} with a discrepancy of {total} checked', reverse('invoices'),
        ))

    return gauges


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
