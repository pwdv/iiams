"""Role definitions and access-control helpers shared by every dashboard view.

Single source of truth for "who can do what" so individual views never repeat
a role list inline — they just import the constant/decorator they need.
"""

from functools import wraps

from django.http import HttpResponseForbidden
from django.shortcuts import redirect


ROLE_PERMISSIONS = {
    'ADMIN': [
        'Dashboard', 'Assets', 'Inventory', 'Maintenance', 'Procurement', 'Suppliers',
        'Users & Roles', 'Audit Log', 'IoT Simulation', 'System Admin',
    ],
    'MANAGER': [
        'Dashboard', 'Assets', 'Inventory', 'Maintenance', 'Procurement', 'Suppliers',
        'Audit Log',
    ],
    'WAREHOUSE': ['Dashboard', 'Assets', 'Inventory', 'Procurement'],
    'PROCUREMENT': ['Dashboard', 'Inventory', 'Procurement', 'Suppliers'],
    'TECHNICIAN': ['Dashboard', 'Assets', 'Maintenance', 'IoT Simulation'],
    'AUDITOR': ['Dashboard', 'Assets', 'Inventory', 'Maintenance', 'Procurement', 'Audit Log'],
}

# Who can create/edit/move records in each area.
CAN_MANAGE_ASSETS = ('ADMIN', 'MANAGER', 'WAREHOUSE')
CAN_MANAGE_INVENTORY = ('ADMIN', 'MANAGER', 'WAREHOUSE')
CAN_MANAGE_MAINTENANCE = ('ADMIN', 'MANAGER', 'TECHNICIAN')
CAN_MANAGE_PROCUREMENT = ('ADMIN', 'MANAGER', 'PROCUREMENT')
# Receiving a delivery against a purchase order (UC-3: warehouse staff or procurement).
CAN_RECEIVE_GOODS = ('ADMIN', 'MANAGER', 'WAREHOUSE', 'PROCUREMENT')

# Read access is separate from the roles allowed to change records.
ASSET_READ_ROLES = ('ADMIN', 'MANAGER', 'WAREHOUSE', 'TECHNICIAN', 'AUDITOR')
INVENTORY_READ_ROLES = ('ADMIN', 'MANAGER', 'WAREHOUSE', 'PROCUREMENT', 'AUDITOR')
MAINTENANCE_READ_ROLES = ('ADMIN', 'MANAGER', 'TECHNICIAN', 'AUDITOR')
PROCUREMENT_READ_ROLES = ('ADMIN', 'MANAGER', 'WAREHOUSE', 'PROCUREMENT', 'AUDITOR')
SUPPLIER_READ_ROLES = ('ADMIN', 'MANAGER', 'PROCUREMENT')
INVOICE_READ_ROLES = ('ADMIN', 'MANAGER', 'PROCUREMENT', 'AUDITOR')
AUDIT_READ_ROLES = ('ADMIN', 'MANAGER', 'AUDITOR')


def api_role_permission(read_roles, write_roles=('ADMIN',)):
    """Build a DRF permission class with role-specific read and write access."""
    from rest_framework.permissions import BasePermission, SAFE_METHODS

    class RolePermission(BasePermission):
        def has_permission(self, request, view):
            if not request.user or not request.user.is_authenticated:
                return False
            roles = read_roles if request.method in SAFE_METHODS else write_roles
            return in_role(request.user, roles)

    return RolePermission


def in_role(user, roles):
    """True if the user's role is in `roles`, or the user is a superuser."""
    return user.is_superuser or user.role in roles


def can_access(*roles):
    """View decorator: redirects anonymous users to login, 403s wrong roles."""
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            if not in_role(request.user, roles):
                return HttpResponseForbidden('You do not have permission to access this area.')
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def require_role(*roles):
    """View decorator: 403s unless the user's role is in `roles` (or superuser).

    Use on views that are already behind @login_required, where you only
    need the role check (not the anonymous-user redirect that can_access does).
    """
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not in_role(request.user, roles):
                return HttpResponseForbidden()
            return view(request, *args, **kwargs)
        return wrapped
    return decorator
