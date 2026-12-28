from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .models import Notification
from .services import mark_all_notifications_read, mark_notification_read


def _safe_internal_url(url, fallback):
    if url and url.startswith("/") and not url.startswith("//"):
        return url
    return fallback


@login_required
def notification_list_view(request):
    notifications = Notification.objects.filter(user=request.user)[:100]
    return render(request, "notifications/notification_list.html", {
        "notifications": notifications,
    })


@login_required
def notification_open_view(request, pk):
    notification = mark_notification_read(user=request.user, notification_id=pk)
    fallback = reverse("notifications:list")
    target = _safe_internal_url(notification.url if notification else "", fallback)
    return redirect(target)


@login_required
@require_POST
def notifications_read_all_view(request):
    count = mark_all_notifications_read(request.user)
    if count:
        messages.success(request, _("تم تعليم جميع الإشعارات كمقروءة."))
    return redirect("notifications:list")
