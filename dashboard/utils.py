"""Small helpers shared by the dashboard CRUD views."""

from django.contrib import messages
from django.shortcuts import redirect, render

from users.models import AuditLog


def record_audit(request, action, table, obj):
    """Write one audit-log row for a create/update/delete done through the dashboard."""
    AuditLog.objects.create(
        user=request.user,
        action=action,
        table_affected=table,
        record_id=str(obj.pk),
        ip_address=request.META.get('REMOTE_ADDR'),
    )


def form_page(request, form, title, back_url, instance=None, table='', on_save=None):
    """Generic create/edit handler for the simple single-model CRUD forms.

    Asset uses its own view because it also writes an AssetEvent on save.
    `on_save(obj, is_new)` runs right after a successful save, before the
    redirect, and is used to raise notifications (e.g. "assigned to you").
    """
    if request.method == 'POST':
        if form.is_valid():
            obj = form.save()
            record_audit(request, 'UPDATE' if instance else 'CREATE', table, obj)
            if on_save:
                on_save(obj, instance is None)
            messages.success(request, f'{title} saved successfully.')
            return redirect(back_url)
    return render(request, 'dashboard/form.html', {
        'form': form,
        'title': title,
        'back_url': back_url,
    })
