from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .forms import LoginForm, ModeSwitchForm, RegistrationForm
from .services import authenticate_user, register_user, switch_mode


def register_view(request):
    if request.user.is_authenticated:
        return redirect("accounts:profile")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            user = register_user(
                phone=form.cleaned_data["phone"],
                password=form.cleaned_data["password1"],
                name=form.cleaned_data["name"],
                mode=form.cleaned_data["mode"],
            )
        except Exception as exc:
            form.add_error("phone", getattr(exc, "messages", [str(exc)])[0])
        else:
            login(request, user)
            messages.success(request, _("تم إنشاء الحساب بنجاح."))
            return redirect("accounts:profile")
    return render(request, "accounts/register.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("accounts:profile")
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
            return redirect("accounts:profile")
    return render(request, "accounts/login.html", {"form": form, "auth_error": error})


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
