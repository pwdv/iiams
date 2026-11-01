"""Create in-app notifications through one shared entry point."""

from users.models import Notification


def notify(user, message, level='INFO', link=''):
    """Create one notification; a missing recipient is silently ignored."""
    if user is None:
        return None
    return Notification.objects.create(user=user, message=message, level=level, link=link)


def notify_many(users, message, level='INFO', link=''):
    """Send the same notification to each user in ``users``."""
    for user in users:
        notify(user, message, level=level, link=link)
