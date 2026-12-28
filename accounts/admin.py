from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils.translation import gettext_lazy as _

from .models import AccountDeletionRequest, ModerationAction, User
from .services import suspend_user, unsuspend_user, warn_user


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ("-date_joined",)
    list_display = ("phone", "name", "language", "mode", "is_active", "is_suspended", "is_staff")
    list_filter = ("language", "mode", "is_active", "is_suspended", "is_staff", "is_superuser")
    search_fields = ("phone", "name")
    fieldsets = (
        (None, {"fields": ("phone", "password")}),
        (_("المعلومات الشخصية"), {"fields": ("name", "language", "mode", "consent_at")}),
        (
            _("الصلاحيات"),
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        (
            _("التعليق وحماية الحساب"),
            {"fields": ("is_suspended", "suspended_until", "suspension_reason", "failed_login_attempts", "locked_until")},
        ),
        (_("التواريخ"), {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("phone", "name", "password1", "password2"),
            },
        ),
    )
    actions = ["warn_accounts", "suspend_accounts", "unsuspend_accounts", "unlock_accounts"]

    def _run_bulk_moderation(self, request, queryset, func, verb):
        ok = 0
        failed = 0
        for obj in queryset:
            try:
                func(obj)
                ok += 1
            except (ValidationError, PermissionDenied):
                failed += 1
        level = messages.SUCCESS if not failed else messages.WARNING
        self.message_user(
            request,
            _("تم %(verb)s %(ok)s حساب (فشل: %(failed)s).") % {"verb": verb, "ok": ok, "failed": failed},
            level=level,
        )

    @admin.action(description=_("إرسال تحذير للحسابات المحددة"))
    def warn_accounts(self, request, queryset):
        self._run_bulk_moderation(
            request,
            queryset,
            lambda u: warn_user(admin=request.user, user=u, reason=_("تحذير من إدارة المنصة")),
            _("تحذير"),
        )

    @admin.action(description=_("تعليق الحسابات المحددة"))
    def suspend_accounts(self, request, queryset):
        self._run_bulk_moderation(
            request,
            queryset,
            lambda u: suspend_user(admin=request.user, user=u, reason=_("تعليق من طرف الإدارة")),
            _("تعليق"),
        )

    @admin.action(description=_("رفع التعليق عن الحسابات المحددة"))
    def unsuspend_accounts(self, request, queryset):
        self._run_bulk_moderation(
            request,
            queryset,
            lambda u: unsuspend_user(admin=request.user, user=u, reason=_("رفع التعليق من طرف الإدارة")),
            _("رفع التعليق"),
        )

    @admin.action(description=_("فك قفل محاولات الدخول للحسابات المحددة"))
    def unlock_accounts(self, request, queryset):
        for u in queryset:
            u.failed_login_attempts = 0
            u.locked_until = None
            u.save(update_fields=["failed_login_attempts", "locked_until"])
        self.message_user(request, _("تم فك قفل الحسابات المحددة."), level=messages.SUCCESS)


@admin.register(ModerationAction)
class ModerationActionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "user_phone", "user_name", "admin", "report")
    list_filter = ("action",)
    search_fields = ("user_phone", "user_name", "reason")
    readonly_fields = [f.name for f in ModerationAction._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccountDeletionRequest)
class AccountDeletionRequestAdmin(admin.ModelAdmin):
    list_display = ("user_phone", "status", "requested_at", "processed_at", "processed_by")
    list_filter = ("status", "requested_at")
    search_fields = ("user_phone", "reason", "admin_note")
    readonly_fields = ("requested_at",)

    def has_add_permission(self, request):
        return False
