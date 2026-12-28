from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from accounts.models import User
from accounts.services import active_suspension_q, ensure_staff_user
from catalog.models import Profession
from notifications.models import Notification
from profiles.models import ProviderProfile
from requests_offers.models import Mission, Request
from reviews.models import Report


def get_dashboard_stats(*, admin=None, now=None):
    if admin is not None:
        ensure_staff_user(admin)
    now = now or timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    since_7 = now - timedelta(days=7)
    since_30 = now - timedelta(days=30)

    daily_registrations = []
    days = []
    for offset in range(6, -1, -1):
        start = today_start - timedelta(days=offset)
        end = start + timedelta(days=1)
        count = User.objects.filter(date_joined__gte=start, date_joined__lt=end).count()
        days.append({"date": start.date(), "count": count})
    max_day = max((d["count"] for d in days), default=0) or 1
    for d in days:
        d["pct"] = max(4, int(round(d["count"] * 100 / max_day))) if d["count"] else 4
    daily_registrations = days

    top_qs = (
        Profession.objects.select_related("category")
        .annotate(requests_count=Count("requests", distinct=True))
        .order_by("-requests_count", "order", "name")[:8]
    )
    top_list = list(top_qs)
    max_req = max((p.requests_count for p in top_list), default=0) or 1
    top_professions = [
        {
            "profession": p,
            "count": p.requests_count,
            "pct": int(round(p.requests_count * 100 / max_req)),
        }
        for p in top_list
    ]

    return {
        "registrations_total": User.objects.count(),
        "registrations_today": User.objects.filter(date_joined__gte=today_start).count(),
        "registrations_7d": User.objects.filter(date_joined__gte=since_7).count(),
        "registrations_30d": User.objects.filter(date_joined__gte=since_30).count(),
        "users_active": User.objects.filter(is_active=True).count(),
        "users_suspended": User.objects.filter(active_suspension_q(now=now)).count(),
        "daily_registrations": daily_registrations,
        "requests_total": Request.objects.count(),
        "requests_open": Request.objects.filter(status=Request.Status.OPEN).count(),
        "requests_30d": Request.objects.filter(created_at__gte=since_30).count(),
        "missions_total": Mission.objects.count(),
        "missions_completed": Mission.objects.filter(
            status__in=[Mission.Status.COMPLETED, Mission.Status.RATED]
        ).count(),
        "missions_disputed": Mission.objects.filter(status=Mission.Status.DISPUTED).count(),
        "missions_cancelled": Mission.objects.filter(status=Mission.Status.CANCELLED).count(),
        "open_disputes": Mission.objects.filter(status=Mission.Status.DISPUTED).count(),
        "open_reports": Report.objects.filter(
            status__in=[Report.Status.OPEN, Report.Status.UNDER_REVIEW]
        ).count(),
        "pending_verifications": ProviderProfile.objects.filter(
            verification_status=ProviderProfile.VerificationStatus.PENDING
        ).count(),
        "top_professions": top_professions,
        "recent_users": list(
            User.objects.all().order_by("-date_joined")[:8]
        ),
        "recent_notifications_count": Notification.objects.filter(
            user=admin, is_read=False
        ).count() if admin is not None and admin.is_authenticated else 0,
    }
