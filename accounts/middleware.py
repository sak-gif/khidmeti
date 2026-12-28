from django.contrib import messages
from django.contrib.auth import logout
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.utils.translation import gettext as _

from .services import is_user_suspended


class SuspendedUserMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        path = request.path or ""
        if user is not None and user.is_authenticated and is_user_suspended(user):
            if path.startswith("/static/"):
                return self.get_response(request)
            logout(request)
            if path.startswith("/media/"):
                return HttpResponseForbidden("Account suspended.")
            messages.warning(
                request,
                _("تم تعليق حسابك من طرف الإدارة. %(reason)s") % {
                    "reason": user.suspension_reason or ""
                },
            )
            return redirect("accounts:login")
        return self.get_response(request)
