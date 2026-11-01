"""Asset list, detail and lifecycle actions (assign, transfer, status)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from assets.models import Asset, AssetEvent

from dashboard.forms import (
    AssetAssignmentForm,
    AssetForm,
    AssetStatusForm,
    AssetTransferForm,
)
from dashboard.permissions import ASSET_READ_ROLES, CAN_MANAGE_ASSETS, can_access, in_role, require_role
from dashboard.reports import export_response
from dashboard.utils import record_audit
from users.notify import notify


@can_access(*ASSET_READ_ROLES)
def assets_page(request):
    """Asset list with search, status filter and Excel/PDF export."""
    qs = (
        Asset.objects
        .select_related('category', 'location', 'assigned_user')
        .all()
        .order_by('name')
    )
    q = request.GET.get('q', '').strip()
    status = request.GET.get('status', '').strip()

    if q:
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(serial_number__icontains=q)
            | Q(tag_code__icontains=q)
            | Q(category__name__icontains=q)
            | Q(location__building__icontains=q)
            | Q(location__room__icontains=q)
            | Q(assigned_user__first_name__icontains=q)
            | Q(assigned_user__last_name__icontains=q)
        )

    if status:
        qs = qs.filter(status=status)

    columns = [
        'name',
        'serial_number',
        'category',
        'location',
        'assigned_user',
        'status',
        'current_value',
    ]

    export = request.GET.get('export')
    if export in ('xlsx', 'pdf'):
        return export_response(export, 'assets', 'Assets', columns, qs)

    return render(request, 'dashboard/list.html', {
        'title': 'Assets',
        'section': 'assets',
        'items': qs,
        'search': q,
        'status_options': Asset.Status.choices,
        'selected_status': status,
        'columns': columns,
        'create_url': 'asset_create',
        'can_edit': in_role(request.user, CAN_MANAGE_ASSETS),
    })


@can_access(*ASSET_READ_ROLES)
def asset_detail(request, pk):
    asset = get_object_or_404(
        Asset.objects.select_related('category', 'location', 'assigned_user'),
        pk=pk,
    )
    events = AssetEvent.objects.select_related(
        'actor', 'from_location', 'to_location', 'from_user', 'to_user'
    ).filter(asset=asset)[:50]

    return render(request, 'dashboard/asset_detail.html', {
        'title': 'Asset Detail',
        'section': 'assets',
        'asset': asset,
        'events': events,
        'can_manage': in_role(request.user, CAN_MANAGE_ASSETS),
    })


@login_required
@require_role(*CAN_MANAGE_ASSETS)
def asset_assign(request, pk):
    """Assign the asset to an employee and record the event for its history."""
    asset = get_object_or_404(Asset.objects.select_related('assigned_user', 'location'), pk=pk)
    old_user = asset.assigned_user
    form = AssetAssignmentForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        new_user = form.cleaned_data['assigned_user']
        note = form.cleaned_data['note']
        asset.assigned_user = new_user
        asset.last_seen = timezone.now()
        asset.save(update_fields=['assigned_user', 'last_seen'])

        AssetEvent.objects.create(
            asset=asset,
            event_type=AssetEvent.EventType.ASSIGNED,
            actor=request.user,
            from_location=asset.location,
            to_location=asset.location,
            from_user=old_user,
            to_user=new_user,
            note=note,
        )
        record_audit(request, 'UPDATE', 'Asset', asset)
        notify(
            new_user,
            f'{asset.name} has been assigned to you.',
            link=f'/assets/{asset.pk}/',
        )
        messages.success(
            request,
            f'{asset.name} is now assigned to {new_user.get_full_name() or new_user.username}.',
        )
        return redirect('asset_detail', pk=asset.pk)

    return render(request, 'dashboard/asset_action.html', {
        'title': 'Assign Asset',
        'section': 'assets',
        'asset': asset,
        'form': form,
        'action_label': 'Assign Asset',
        'back_url': 'asset_detail',
    })


@login_required
@require_role(*CAN_MANAGE_ASSETS)
def asset_unassign(request, pk):
    """Clear the current assignee; a no-op with an info message if unassigned."""
    asset = get_object_or_404(Asset.objects.select_related('assigned_user', 'location'), pk=pk)

    if request.method == 'POST':
        old_user = asset.assigned_user
        if old_user:
            asset.assigned_user = None
            asset.last_seen = timezone.now()
            asset.save(update_fields=['assigned_user', 'last_seen'])
            AssetEvent.objects.create(
                asset=asset,
                event_type=AssetEvent.EventType.UNASSIGNED,
                actor=request.user,
                from_location=asset.location,
                to_location=asset.location,
                from_user=old_user,
                to_user=None,
                note=request.POST.get('note', '').strip(),
            )
            record_audit(request, 'UPDATE', 'Asset', asset)
            messages.success(request, f'{asset.name} has been unassigned.')
        else:
            messages.info(request, f'{asset.name} is not currently assigned.')
        return redirect('asset_detail', pk=asset.pk)

    return render(request, 'dashboard/asset_action.html', {
        'title': 'Unassign Asset',
        'section': 'assets',
        'asset': asset,
        'confirm_only': True,
        'action_label': 'Unassign Asset',
        'back_url': 'asset_detail',
    })


@login_required
@require_role(*CAN_MANAGE_ASSETS)
def asset_transfer(request, pk):
    """Move the asset to another location and log the transfer event."""
    asset = get_object_or_404(Asset.objects.select_related('location', 'assigned_user'), pk=pk)
    old_location = asset.location
    form = AssetTransferForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        new_location = form.cleaned_data['location']
        note = form.cleaned_data['note']
        asset.location = new_location
        asset.last_seen = timezone.now()
        asset.save(update_fields=['location', 'last_seen'])
        AssetEvent.objects.create(
            asset=asset,
            event_type=AssetEvent.EventType.TRANSFERRED,
            actor=request.user,
            from_location=old_location,
            to_location=new_location,
            from_user=asset.assigned_user,
            to_user=asset.assigned_user,
            note=note,
        )
        record_audit(request, 'UPDATE', 'Asset', asset)
        messages.success(request, f'{asset.name} was transferred to {new_location}.')
        return redirect('asset_detail', pk=asset.pk)

    return render(request, 'dashboard/asset_action.html', {
        'title': 'Transfer Asset',
        'section': 'assets',
        'asset': asset,
        'form': form,
        'action_label': 'Transfer Asset',
        'back_url': 'asset_detail',
    })


@login_required
@require_role(*CAN_MANAGE_ASSETS)
def asset_status(request, pk):
    """Change the asset status; only a real change (or a note) writes an event."""
    asset = get_object_or_404(Asset, pk=pk)
    form = AssetStatusForm(request.POST or None, initial={'status': asset.status})

    if request.method == 'POST' and form.is_valid():
        old_status = asset.status
        new_status = form.cleaned_data['status']
        note = form.cleaned_data['note']
        asset.status = new_status
        asset.last_seen = timezone.now()
        asset.save(update_fields=['status', 'last_seen'])
        if old_status != new_status or note:
            AssetEvent.objects.create(
                asset=asset,
                event_type=AssetEvent.EventType.STATUS_CHANGED,
                actor=request.user,
                from_status=old_status,
                to_status=new_status,
                from_location=asset.location,
                to_location=asset.location,
                from_user=asset.assigned_user,
                to_user=asset.assigned_user,
                note=note,
            )
        record_audit(request, 'UPDATE', 'Asset', asset)
        messages.success(request, f'{asset.name} status updated to {asset.get_status_display()}.')
        return redirect('asset_detail', pk=asset.pk)

    return render(request, 'dashboard/asset_action.html', {
        'title': 'Change Asset Status',
        'section': 'assets',
        'asset': asset,
        'form': form,
        'action_label': 'Save Status',
        'back_url': 'asset_detail',
    })


@login_required
@require_role(*CAN_MANAGE_ASSETS)
def asset_create(request):
    """Register a new asset and seed its event history."""
    if request.method == 'POST':
        form = AssetForm(request.POST)
        if form.is_valid():
            obj = form.save()
            AssetEvent.objects.create(
                asset=obj,
                event_type=AssetEvent.EventType.REGISTERED,
                actor=request.user,
                to_location=obj.location,
                to_user=obj.assigned_user,
                to_status=obj.status,
                note='Asset registered in IIAMS.',
            )
            record_audit(request, 'CREATE', 'Asset', obj)
            if obj.assigned_user:
                notify(
                    obj.assigned_user,
                    f'{obj.name} has been assigned to you.',
                    link=f'/assets/{obj.pk}/',
                )
            messages.success(request, f'{obj.name} registered successfully.')
            return redirect('asset_detail', pk=obj.pk)
    else:
        form = AssetForm()
    return render(request, 'dashboard/form.html', {
        'form': form,
        'title': 'Register Asset',
        'back_url': 'assets',
    })


@login_required
@require_role(*CAN_MANAGE_ASSETS)
def asset_edit(request, pk):
    """Edit an asset and log the changes (location, assignee, status) as one event."""
    obj = get_object_or_404(Asset, pk=pk)
    if request.method == 'POST':
        old_location, old_user, old_status = obj.location, obj.assigned_user, obj.status
        form = AssetForm(request.POST, instance=obj)
        if form.is_valid():
            obj = form.save()
            AssetEvent.objects.create(
                asset=obj,
                event_type=AssetEvent.EventType.UPDATED,
                actor=request.user,
                from_location=old_location,
                to_location=obj.location,
                from_user=old_user,
                to_user=obj.assigned_user,
                from_status=old_status,
                to_status=obj.status,
                note='Asset record updated.',
            )
            record_audit(request, 'UPDATE', 'Asset', obj)
            if obj.assigned_user and obj.assigned_user_id != (old_user.pk if old_user else None):
                notify(
                    obj.assigned_user,
                    f'{obj.name} has been assigned to you.',
                    link=f'/assets/{obj.pk}/',
                )
            messages.success(request, f'{obj.name} saved successfully.')
            return redirect('asset_detail', pk=obj.pk)
    else:
        form = AssetForm(instance=obj)
    return render(request, 'dashboard/form.html', {
        'form': form,
        'title': 'Edit Asset',
        'back_url': 'asset_detail',
        'back_pk': obj.pk,
        'instance': obj,
    })
