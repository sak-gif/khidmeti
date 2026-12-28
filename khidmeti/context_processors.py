from django.utils.translation import gettext_lazy as _

from messaging.services import unread_messages_count
from notifications.services import get_unread_notifications_count


def site_context(request):
    user = getattr(request, "user", None)
    unread_notifications = 0
    unread_messages = 0
    admin_pending_count = 0
    if user and user.is_authenticated:
        unread_notifications = get_unread_notifications_count(user)
        unread_messages = unread_messages_count(user)
        if user.is_staff or user.is_superuser:
            from profiles.models import ProviderProfile
            from requests_offers.models import Mission
            from reviews.models import Report

            admin_pending_count = (
                Mission.objects.filter(status=Mission.Status.DISPUTED).count()
                + Report.objects.filter(
                    status__in=[Report.Status.OPEN, Report.Status.UNDER_REVIEW]
                ).count()
                + ProviderProfile.objects.filter(
                    verification_status=ProviderProfile.VerificationStatus.PENDING
                ).count()
            )
    return {
        "site_city": _("نواكشوط، تفرغ زينة"),
        "unread_notifications_count": unread_notifications,
        "unread_messages_count": unread_messages,
        "admin_pending_count": admin_pending_count,
    }
