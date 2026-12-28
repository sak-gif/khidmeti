from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .forms import LoginForm, ModeSwitchForm, PersonalInfoForm, RegistrationForm
from .services import (
    REGISTER_IP_LIMIT,
    REGISTER_IP_WINDOW_SECONDS,
    authenticate_user,
    cancel_account_deletion_request,
    export_user_data,
    is_rate_limited,
    record_rate_limit_hit,
    register_user,
    request_account_deletion,
    switch_mode,
    update_personal_info,
)


def _safe_next_url(request, candidate):
    if not candidate or not url_has_allowed_host_and_scheme(
        url=candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return ""
    if not candidate.startswith("/") or candidate.startswith("//"):
        return ""
    return candidate


def register_view(request):
    if request.user.is_authenticated:
        return redirect("accounts:profile")
    form = RegistrationForm(request.POST or None)
    status_code = 200
    if request.method == "POST":
        if is_rate_limited(
            "register", request,
            limit=REGISTER_IP_LIMIT, window_seconds=REGISTER_IP_WINDOW_SECONDS,
        ):
            form.add_error(None, _("تم تجاوز الحد المسموح من محاولات التسجيل. حاول لاحقاً."))
            status_code = 429
        else:
            record_rate_limit_hit(
                "register", request, window_seconds=REGISTER_IP_WINDOW_SECONDS
            )
            if form.is_valid():
                try:
                    user = register_user(
                        phone=form.cleaned_data["phone"],
                        password=form.cleaned_data["password1"],
                        name=form.cleaned_data["name"],
                        mode=form.cleaned_data["mode"],
                        consent=True,
                    )
                except ValidationError as exc:
                    for msg in (getattr(exc, "messages", None) or [str(exc)]):
                        form.add_error("phone", msg)
                else:
                    login(request, user)
                    messages.success(request, _("تم إنشاء الحساب بنجاح."))
                    return redirect(_safe_next_url(request, request.POST.get("next")) or "accounts:profile")
    return render(request, "accounts/register.html", {"form": form}, status=status_code)


def login_view(request):
    if request.user.is_authenticated:
        return redirect("accounts:profile")
    next_url = _safe_next_url(request, request.POST.get("next") or request.GET.get("next"))
    form = LoginForm(request.POST or None)
    error = None
    if request.method == "POST" and form.is_valid():
        user, error = authenticate_user(
            request,
            phone=form.cleaned_data["phone"],
            password=form.cleaned_data["password"],
        )
        if user:
            login(request, user)
            messages.success(request, _("مرحباً بك."))
            return redirect(next_url or "accounts:profile")
    return render(request, "accounts/login.html", {"form": form, "auth_error": error, "next": next_url})


@login_required
def profile_view(request):
    form = ModeSwitchForm(initial={"mode": request.user.mode})
    return render(request, "accounts/profile.html", {"mode_form": form})


@login_required
@require_POST
def switch_mode_view(request):
    form = ModeSwitchForm(request.POST)
    if form.is_valid():
        switch_mode(request.user, form.cleaned_data["mode"])
        messages.success(request, _("تم تغيير الوضع."))
    return redirect("accounts:profile")


@login_required
@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, _("تم تسجيل الخروج."))
    return redirect("home")


@login_required
def privacy_center_view(request):
    from .models import AccountDeletionRequest

    pending_request = AccountDeletionRequest.objects.filter(
        user=request.user, status=AccountDeletionRequest.Status.PENDING
    ).first()
    recent_requests = AccountDeletionRequest.objects.filter(user=request.user)[:5]
    return render(request, "accounts/privacy_center.html", {
        "personal_form": PersonalInfoForm(instance=request.user),
        "pending_request": pending_request,
        "recent_requests": recent_requests,
    })


@login_required
@require_POST
def update_personal_info_view(request):
    form = PersonalInfoForm(request.POST, instance=request.user)
    if form.is_valid():
        update_personal_info(
            request.user,
            name=form.cleaned_data["name"],
            language=form.cleaned_data["language"],
        )
        messages.success(request, _("تم تحديث بياناتك الشخصية."))
        response = redirect("accounts:privacy_center")
        response.set_cookie(
            settings.LANGUAGE_COOKIE_NAME,
            form.cleaned_data["language"],
            max_age=365 * 24 * 60 * 60,
            path="/",
            samesite="Lax",
            secure=request.is_secure(),
        )
        return response
    for field_errors in form.errors.values():
        for err in field_errors:
            messages.error(request, err)
    return redirect("accounts:privacy_center")


@login_required
def export_my_data_view(request):
    data = export_user_data(request.user)
    response = JsonResponse(data, status=200)
    filename = f"khidmeti-my-data-{request.user.pk}.json"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Type"] = "application/json; charset=utf-8"
    return response


@login_required
@require_POST
def request_deletion_view(request):
    password = request.POST.get("password", "")
    reason = request.POST.get("reason", "")
    try:
        request_account_deletion(request.user, reason=reason, password=password)
    except ValidationError as exc:
        for msg in (getattr(exc, "messages", None) or [str(exc)]):
            messages.error(request, msg)
    else:
        messages.success(request, _("تم تسجيل طلب حذف حسابك. ستقوم الإدارة بمراجعته والرد عليك."))
    return redirect("accounts:privacy_center")


@login_required
@require_POST
def cancel_deletion_view(request):
    try:
        cancel_account_deletion_request(request.user)
    except ValidationError as exc:
        for msg in (getattr(exc, "messages", None) or [str(exc)]):
            messages.error(request, msg)
    else:
        messages.success(request, _("تم إلغاء طلب حذف الحساب."))
    return redirect("accounts:privacy_center")
