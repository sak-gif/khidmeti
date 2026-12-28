from django.contrib import admin

from .models import Favorite, GalleryItem, ProviderProfile


class GalleryItemInline(admin.TabularInline):
    model = GalleryItem
    extra = 0


@admin.register(ProviderProfile)
class ProviderProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "city", "availability", "verification_status", "experience_years")
    list_filter = ("verification_status", "availability", "city")
    search_fields = ("user__name", "user__phone", "bio")
    filter_horizontal = ("professions",)
    inlines = [GalleryItemInline]
    actions = ["mark_verified", "mark_rejected"]

    @admin.action(description="Mark selected profiles as verified")
    def mark_verified(self, request, queryset):
        queryset.update(verification_status=ProviderProfile.VerificationStatus.VERIFIED)

    @admin.action(description="Mark selected profiles as rejected")
    def mark_rejected(self, request, queryset):
        queryset.update(verification_status=ProviderProfile.VerificationStatus.REJECTED)


@admin.register(Favorite)
class FavoriteAdmin(admin.ModelAdmin):
    list_display = ("user", "provider", "created_at")
