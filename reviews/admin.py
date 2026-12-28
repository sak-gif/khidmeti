from django.contrib import admin

from .models import Report, Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "mission", "author", "target_user", "rating", "created_at")
    list_filter = ("rating", "created_at")
    search_fields = ("comment", "reply", "author__name", "target_user__name")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("id", "reporter", "review", "reason", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("reason", "description", "reporter__name", "reported_user__name")
    fields = ("reporter", "reported_user", "review", "mission", "reason", "description", "status", "admin_note")
