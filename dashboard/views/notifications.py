"""Notification list and read-state endpoints for the navigation bell."""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render


@login_required
def notifications_page(request):
    qs = request.user.notifications.all()
    return render(request, 'dashboard/notifications.html', {
        'title': 'Notifications',
        'section': 'notifications',
        'notifications': qs[:200],
    })


@login_required
def notification_open(request, pk):
    """Mark one notification read, then send the user to whatever it links to."""
    note = get_object_or_404(request.user.notifications, pk=pk)
    if not note.is_read:
        note.is_read = True
        note.save(update_fields=['is_read'])
    return redirect(note.link or 'notifications')


@login_required
def notifications_mark_all_read(request):
    """Mark every unread notification as read; AJAX callers get JSON back."""
    if request.method == 'POST':
        request.user.notifications.filter(is_read=False).update(is_read=True)
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'ok': True})
    return redirect(request.POST.get('next') or 'notifications')
