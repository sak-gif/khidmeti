from django.contrib import admin

from .models import Mission, MissionStatusHistory, Offer, Payment, Request, RequestImage


class RequestImageInline(admin.TabularInline):
    model = RequestImage
    extra = 0


@admin.register(Request)
class RequestAdmin(admin.ModelAdmin):
    list_display = ("title", "client", "profession", "city", "status", "created_at", "expires_at")
    list_filter = ("status", "profession", "city")
    search_fields = ("title", "description", "client__phone", "client__name")
    inlines = [RequestImageInline]


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ("request", "provider", "price", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("request__title", "provider__user__name", "provider__user__phone")


class MissionStatusHistoryInline(admin.TabularInline):
    model = MissionStatusHistory
    extra = 0
    readonly_fields = ("from_status", "to_status", "changed_by", "note", "created_at")
    can_delete = False


class PaymentInline(admin.StackedInline):
    model = Payment
    extra = 0
    readonly_fields = ("client_confirmed_at", "provider_confirmed_at", "client_deadline", "provider_deadline", "created_at")


@admin.register(Mission)
class MissionAdmin(admin.ModelAdmin):
    list_display = ("id", "client", "provider", "agreed_price", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("client__phone", "provider__user__phone", "request__title")
    inlines = [MissionStatusHistoryInline, PaymentInline]
    readonly_fields = (
        "dispute_reason",
        "dispute_opened_at",
        "dispute_resolved_at",
        "dispute_resolved_by",
        "dispute_resolution",
    )


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("mission", "amount", "method", "status", "client_confirmed_at", "provider_confirmed_at")
    list_filter = ("status", "method")
    search_fields = ("mission__client__phone", "mission__provider__user__phone", "transaction_reference")
