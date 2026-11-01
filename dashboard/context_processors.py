"""Template context shared by every rendered page."""


def notifications(request):
    """Add the unread count and latest notifications to the navigation bell.

    Anonymous visitors get an empty context, so the login page never queries
    the notification tables.
    """
    if not request.user.is_authenticated:
        return {}

    qs = request.user.notifications.all()
    return {
        'nav_unread_count': qs.filter(is_read=False).count(),
        'nav_notifications': qs[:8],
    }
