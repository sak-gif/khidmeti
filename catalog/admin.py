from django.contrib import admin

from .models import Category, City, Moughataa, Neighborhood, Profession
from .services import _unique_slug


class ProfessionInline(admin.TabularInline):
    model = Profession
    extra = 1
    fields = ("name", "slug", "icon", "order", "is_active")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "order", "is_active")
    list_editable = ("order", "is_active")
    search_fields = ("name", "slug")
    inlines = [ProfessionInline]

    def save_model(self, request, obj, form, change):
        if not obj.slug:
            obj.slug = _unique_slug(Category, obj.name, exclude_pk=obj.pk)
        super().save_model(request, obj, form, change)

    def save_formset(self, request, form, formset, change):
        if formset.model is Profession:
            for f in formset.forms:
                if f.instance.pk is None or not getattr(f.instance, "slug", ""):
                    f.instance.slug = _unique_slug(Profession, f.cleaned_data.get("name") or "", exclude_pk=f.instance.pk)
        super().save_formset(request, form, formset, change)


@admin.register(Profession)
class ProfessionAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "order", "is_active")
    list_editable = ("order", "is_active")
    list_filter = ("category", "is_active")
    search_fields = ("name",)

    def save_model(self, request, obj, form, change):
        if not obj.slug:
            obj.slug = _unique_slug(Profession, obj.name, exclude_pk=obj.pk)
        super().save_model(request, obj, form, change)


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active")
    search_fields = ("name",)


@admin.register(Moughataa)
class MoughataaAdmin(admin.ModelAdmin):
    list_display = ("name", "city")
    list_filter = ("city",)
    search_fields = ("name",)


@admin.register(Neighborhood)
class NeighborhoodAdmin(admin.ModelAdmin):
    list_display = ("name", "moughataa")
    list_filter = ("moughataa__city",)
    search_fields = ("name",)
