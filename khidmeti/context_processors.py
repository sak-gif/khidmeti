from django.utils.translation import gettext_lazy as _

from messaging.services import unread_messages_count
from notifications.services import get_unread_notifications_count


def site_context(request):
    user = getattr(request, "user", None)
    unread_notifications = 0
    unread_messages = 0
    if user and user.is_authenticated:
        unread_notifications = get_unread_notifications_count(user)
        unread_messages = unread_messages_count(user)
    return {
        "site_city": _("نواكشوط، تفرغ زينة"),
        "unread_notifications_count": unread_notifications,
        "unread_messages_count": unread_messages,
    }
