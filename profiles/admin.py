from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils.translation import gettext_lazy as _

from .models import Favorite, GalleryItem, ProviderProfile
from .services import approve_verification, reject_verification


class GalleryItemInline(admin.TabularInline):
    model = GalleryItem
    extra = 0


@admin.register(ProviderProfile)
class ProviderProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "city", "availability", "verification_status", "experience_years", "verified_at")
    list_filter = ("verification_status", "availability", "city")
    search_fields = ("user__name", "user__phone", "bio")
    filter_horizontal = ("professions",)
    inlines = [GalleryItemInline]
    readonly_fields = ("verified_at",)
    actions = ["mark_verified", "mark_rejected"]

    @admin.action(description=_("توثيق الملفات المحددة (بعد التحقق من الوثائق)"))
    def mark_verified(self, request, queryset):
        ok = 0
        failed = 0
        for obj in queryset:
            try:
                approve_verification(admin=request.user, provider_profile=obj)
                ok += 1
            except (ValidationError, PermissionDenied):
                failed += 1
        self.message_user(
            request,
            _("تم توثيق %(ok)s ملفاً (تعذّر توثيق %(failed)s — تحقق من رفع بطاقة التعريف).") % {"ok": ok, "failed": failed},
            level=messages.SUCCESS if not failed else messages.WARNING,
        )

    @admin.action(description=_("رفض طلب التوثيق للملفات المحددة"))
    def mark_rejected(self, request, queryset):
        ok = 0
        failed = 0
        for obj in queryset:
            try:
                reject_verification(
                    admin=request.user,
                    provider_profile=obj,
                    note=_("تم رفض طلب التوثيق بعد مراجعة الوثائق من طرف الإدارة."),
                )
                ok += 1
            except (ValidationError, PermissionDenied):
                failed += 1
        self.message_user(
            request,
            _("تم رفض %(ok)s ملفاً (فشل: %(failed)s).") % {"ok": ok, "failed": failed},
            level=messages.SUCCESS if not failed else messages.WARNING,
        )


@admin.register(Favorite)
class FavoriteAdmin(admin.ModelAdmin):
    list_display = ("user", "provider", "created_at")
