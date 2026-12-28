from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Report, Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "mission", "author", "target_user", "rating", "created_at")
    list_filter = ("rating", "created_at")
    search_fields = ("comment", "reply", "author__name", "target_user__name")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("id", "reporter", "reported_user", "review", "status", "sanction", "resolved_at", "created_at")
    list_filter = ("status", "sanction", "created_at")
    search_fields = ("reason", "description", "reporter__name", "reported_user__name")
    readonly_fields = (
        "reporter",
        "reported_user",
        "review",
        "mission",
        "reason",
        "description",
        "status",
        "sanction",
        "review_removed",
        "resolved_by",
        "resolved_at",
        "dashboard_link",
    )
    fields = (
        "reporter",
        "reported_user",
        "review",
        "mission",
        "reason",
        "description",
        "status",
        "admin_note",
        "sanction",
        "review_removed",
        "resolved_by",
        "resolved_at",
        "dashboard_link",
    )

    @admin.display(description=_("المعالجة عبر لوحة الإدارة"))
    def dashboard_link(self, obj):
        if not obj or not obj.pk:
            return "—"
        return format_html(
            '<a class="button" href="{}">{}</a>',
            reverse("dashboard:report_detail", args=[obj.pk]),
            _("فتح في لوحة الإدارة"),
        )
