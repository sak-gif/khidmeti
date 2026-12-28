from django.db import models
from django.utils.translation import gettext_lazy as _


class Category(models.Model):
    name = models.CharField(_("الاسم"), max_length=120, unique=True)
    slug = models.SlugField(_("المعرّف"), max_length=140, unique=True, allow_unicode=True)
    icon = models.CharField(_("الأيقونة"), max_length=50, blank=True)
    is_active = models.BooleanField(_("نشط"), default=True)
    order = models.PositiveIntegerField(_("الترتيب"), default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = _("تصنيف")
        verbose_name_plural = _("التصنيفات")

    def __str__(self):
        return self.name


class Profession(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="professions",
        verbose_name=_("التصنيف"),
    )
    name = models.CharField(_("الاسم"), max_length=120)
    slug = models.SlugField(_("المعرّف"), max_length=140, unique=True, allow_unicode=True)
    icon = models.CharField(_("الأيقونة"), max_length=50, blank=True)
    is_active = models.BooleanField(_("نشط"), default=True)
    order = models.PositiveIntegerField(_("الترتيب"), default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = _("مهنة")
        verbose_name_plural = _("المهن")

    def __str__(self):
        return self.name


class City(models.Model):
    name = models.CharField(_("الاسم"), max_length=120, unique=True)
    slug = models.SlugField(_("المعرّف"), max_length=140, unique=True, allow_unicode=True)
    latitude = models.DecimalField(
        _("خط العرض"), max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        _("خط الطول"), max_digits=9, decimal_places=6, null=True, blank=True
    )
    is_active = models.BooleanField(_("نشط"), default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = _("مدينة")
        verbose_name_plural = _("المدن")

    def __str__(self):
        return self.name


class Moughataa(models.Model):
    city = models.ForeignKey(
        City,
        on_delete=models.CASCADE,
        related_name="moughataas",
        verbose_name=_("المدينة"),
    )
    name = models.CharField(_("الاسم"), max_length=120)
    slug = models.SlugField(_("المعرّف"), max_length=140)

    class Meta:
        ordering = ["name"]
        verbose_name = _("مقاطعة")
        verbose_name_plural = _("المقاطعات")
        unique_together = [("city", "slug")]

    def __str__(self):
        return f"{self.name} ({self.city})"


class Neighborhood(models.Model):
    moughataa = models.ForeignKey(
        Moughataa,
        on_delete=models.CASCADE,
        related_name="neighborhoods",
        verbose_name=_("المقاطعة"),
    )
    name = models.CharField(_("الاسم"), max_length=120)
    slug = models.SlugField(_("المعرّف"), max_length=140)

    class Meta:
        ordering = ["name"]
        verbose_name = _("حي")
        verbose_name_plural = _("الأحياء")
        unique_together = [("moughataa", "slug")]

    def __str__(self):
        return f"{self.name} ({self.moughataa.name})"
