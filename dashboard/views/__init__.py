"""Dashboard views, split by area instead of one large file.

`dashboard/urls.py` still does `from . import views` and calls
`views.assets_page`, `views.inventory_create`, etc. — this file re-exports
every view function from its module below so nothing else in the project
has to change. To find a view, go straight to its file:

- core.py         dashboard home, settings, users, audit log, admin console
- assets.py       Assets: list/detail/create/edit/assign/transfer/status
- inventory.py    Inventory: list/detail/create/edit/receive/issue
- maintenance.py  Maintenance: work orders + parts used
- procurement.py  Procurement: purchase orders + suppliers
- matching.py     PO detail, goods receipts, supplier invoices, three-way matching
- simulation.py   IoT/live simulation feed and controls
"""

from .assets import (
    asset_assign,
    asset_create,
    asset_detail,
    asset_edit,
    asset_status,
    asset_transfer,
    asset_unassign,
    assets_page,
)
from .core import admin_console, audit_page, dashboard, home, settings_page
from .users import user_create, user_edit, user_password_reset, users_page
from .inventory import (
    inventory_create,
    inventory_detail,
    inventory_edit,
    inventory_issue,
    inventory_page,
    inventory_receive,
)
from .maintenance import (
    maintenance_create,
    maintenance_detail,
    maintenance_edit,
    maintenance_page,
)
from .matching import (
    invoice_action,
    invoice_create,
    invoice_detail,
    invoices_page,
    po_detail,
    po_line_add,
    po_line_delete,
    po_receive,
)
from .notifications import notifications_mark_all_read, notifications_page, notification_open
from .procurement import (
    po_create,
    po_edit,
    procurement_page,
    supplier_create,
    supplier_edit,
    suppliers_page,
)
from .search import global_search
from .simulation import run_simulation, simulation_feed, simulation_page, simulation_tick

__all__ = [
    'home', 'dashboard', 'audit_page', 'users_page', 'user_create', 'user_edit',
    'user_password_reset', 'admin_console', 'settings_page',
    'assets_page', 'asset_detail', 'asset_create', 'asset_edit',
    'asset_assign', 'asset_unassign', 'asset_transfer', 'asset_status',
    'inventory_page', 'inventory_detail', 'inventory_create', 'inventory_edit',
    'inventory_receive', 'inventory_issue',
    'maintenance_page', 'maintenance_detail', 'maintenance_create', 'maintenance_edit',
    'procurement_page', 'suppliers_page', 'supplier_create', 'supplier_edit',
    'po_create', 'po_edit',
    'po_detail', 'po_line_add', 'po_line_delete', 'po_receive',
    'invoice_create', 'invoice_detail', 'invoice_action', 'invoices_page',
    'simulation_page', 'simulation_feed', 'simulation_tick', 'run_simulation',
    'notifications_page', 'notification_open', 'notifications_mark_all_read',
    'global_search',
]
