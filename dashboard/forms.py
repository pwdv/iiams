"""ModelForms and small action forms used by the dashboard views."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm
from django.utils import timezone

from assets.models import Asset, Location
from inventory.models import Inventory
from maintenance.models import MaintenancePart, MaintenanceRequest
from procurement.models import PurchaseOrder, PurchaseOrderLine, Supplier

User = get_user_model()


class AssetForm(forms.ModelForm):
    """Create or edit an asset record."""

    class Meta:
        model = Asset
        fields = [
            'name', 'category', 'serial_number', 'location', 'assigned_user',
            'purchase_date', 'purchase_cost', 'current_value', 'status',
        ]


class AssetAssignmentForm(forms.Form):
    """Assign an asset to an active employee."""

    assigned_user = forms.ModelChoiceField(
        queryset=User.objects.none(),
        empty_label='Select employee',
        label='Assigned employee',
    )
    note = forms.CharField(max_length=255, required=False, label='Note')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assigned_user'].queryset = User.objects.filter(is_active=True).order_by(
            'first_name', 'last_name', 'username'
        )


class AssetTransferForm(forms.Form):
    """Move an asset to another location."""

    location = forms.ModelChoiceField(
        queryset=Location.objects.all().order_by('building', 'floor', 'room'),
        empty_label='Select location',
        label='New location',
    )
    note = forms.CharField(max_length=255, required=False, label='Note')


class AssetStatusForm(forms.Form):
    """Change an asset's lifecycle status."""

    status = forms.ChoiceField(choices=Asset.Status.choices, label='New status')
    note = forms.CharField(max_length=255, required=False, label='Note')


class InventoryForm(forms.ModelForm):
    """Create or edit an inventory item."""

    class Meta:
        model = Inventory
        fields = [
            'item_name', 'category', 'sku', 'supplier', 'quantity_on_hand',
            'reorder_level', 'reorder_qty',
        ]


class MaintenanceForm(forms.ModelForm):
    """Create or edit a maintenance work order."""

    class Meta:
        model = MaintenanceRequest
        fields = [
            'asset', 'maintenance_type', 'priority', 'status', 'title', 'description',
            'technician', 'requested_by', 'scheduled_date', 'started_at', 'completed_at',
            'cost', 'resolution_notes',
        ]
        widgets = {
            'scheduled_date': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'started_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'completed_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'description': forms.Textarea(attrs={'rows': 4}),
            'resolution_notes': forms.Textarea(attrs={'rows': 4}),
        }

    def clean(self):
        cleaned = super().clean()
        status = cleaned.get('status')

        if status in (
            MaintenanceRequest.Status.IN_PROGRESS,
            MaintenanceRequest.Status.COMPLETED,
        ) and not self.has_error('started_at'):
            if not cleaned.get('started_at'):
                cleaned['started_at'] = timezone.now()

        if status == MaintenanceRequest.Status.COMPLETED and not self.has_error('completed_at'):
            if not cleaned.get('completed_at'):
                cleaned['completed_at'] = timezone.now()

        return cleaned


class PartForm(forms.ModelForm):
    """Record a part consumed on a work order."""

    class Meta:
        model = MaintenancePart
        fields = ['item', 'quantity', 'unit_cost', 'notes']


class SupplierForm(forms.ModelForm):
    """Create or edit a supplier."""

    class Meta:
        model = Supplier
        fields = ['name', 'contact_person', 'email', 'phone', 'performance_score']


class POForm(forms.ModelForm):
    """Create or edit a purchase order header."""

    class Meta:
        model = PurchaseOrder
        fields = ['supplier', 'requested_by', 'expected_delivery', 'status', 'total_value']
        widgets = {'expected_delivery': forms.DateInput(attrs={'type': 'date'})}


class POLineForm(forms.ModelForm):
    """Add one item to a purchase order (items already on the order are not offered)."""

    class Meta:
        model = PurchaseOrderLine
        fields = ['item', 'quantity_ordered', 'unit_price']
        labels = {'quantity_ordered': 'Quantity ordered', 'unit_price': 'Unit price (SAR)'}

    def __init__(self, *args, po=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['item'].queryset = (
            Inventory.objects
            .exclude(po_lines__po=po)
            .order_by('item_name')
        )


class ManagedUserCreationForm(UserCreationForm):
    """Create an IIAMS account with its own validated password."""

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 'role', 'department')


class ManagedUserEditForm(forms.ModelForm):
    """Edit an account's profile, role, department, and active status."""

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email', 'role', 'department', 'is_active')


class ManagedSetPasswordForm(SetPasswordForm):
    """Reset another user's password from Users & Roles."""
