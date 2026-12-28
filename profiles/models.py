from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class ProviderProfile(models.Model):
    class Availability(models.TextChoices):
        AVAILABLE = "available", _("متاح")
        BUSY = "busy", _("مشغول")
        UNAVAILABLE = "unavailable", _("غير متاح")

    class VerificationStatus(models.TextChoices):
        UNVERIFIED = "unverified", _("غير موثّق")
        PENDING = "pending", _("قيد المراجعة")
        VERIFIED = "verified", _("موثّق")
        REJECTED = "rejected", _("مرفوض")

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="provider_profile",
        verbose_name=_("المستخدم"),
    )
    photo = models.ImageField(_("الصورة"), upload_to="profiles/photos/", blank=True)
    bio = models.TextField(_("نبذة"), blank=True)
    professions = models.ManyToManyField(
        "catalog.Profession",
        related_name="providers",
        blank=True,
        verbose_name=_("المهن"),
    )
    experience_years = models.PositiveIntegerField(_("سنوات الخبرة"), default=0)
    city = models.ForeignKey(
        "catalog.City",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="providers",
        verbose_name=_("المدينة"),
    )
    moughataa = models.ForeignKey(
        "catalog.Moughataa",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="providers",
        verbose_name=_("المقاطعة"),
    )
    neighborhood = models.ForeignKey(
        "catalog.Neighborhood",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="providers",
        verbose_name=_("الحي"),
    )
    service_area = models.CharField(_("منطقة العمل"), max_length=200, blank=True)
    payment_number = models.CharField(
        _("رقم استلام الدفع"),
        max_length=32,
        blank=True,
        help_text=_("رقم بنكيلي أو مصرفي أو سداد لاستلام المبالغ؛ يُستخدم رقم هاتفك إن تُرك فارغاً."),
    )
    hourly_rate = models.DecimalField(
        _("السعر بالساعة (أوقية)"), max_digits=10, decimal_places=2, null=True, blank=True
    )
    daily_rate = models.DecimalField(
        _("السعر باليوم (أوقية)"), max_digits=10, decimal_places=2, null=True, blank=True
    )
    starting_price = models.DecimalField(
        _("سعر ابتدائي (أوقية)"), max_digits=10, decimal_places=2, null=True, blank=True
    )
    availability = models.CharField(
        _("التوفر"),
        max_length=20,
        choices=Availability.choices,
        default=Availability.AVAILABLE,
    )
    verification_status = models.CharField(
        _("حالة التوثيق"),
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.UNVERIFIED,
    )
    id_document = models.FileField(
        _("وثيقة الهوية"), upload_to="profiles/verification/ids/", blank=True
    )
    diploma_document = models.FileField(
        _("شهادة أو مؤهل"), upload_to="profiles/verification/diplomas/", blank=True
    )
    verification_note = models.TextField(_("ملاحظة التوثيق"), blank=True)
    verified_at = models.DateTimeField(_("تاريخ التوثيق"), null=True, blank=True)
    created_at = models.DateTimeField(_("تاريخ الإنشاء"), auto_now_add=True)
    updated_at = models.DateTimeField(_("تاريخ التحديث"), auto_now=True)

    class Meta:
        verbose_name = _("ملف مزوّد الخدمة")
        verbose_name_plural = _("ملفات مزوّدي الخدمات")

    def __str__(self):
        return f"{self.user.name}"


class GalleryItem(models.Model):
    provider = models.ForeignKey(
        ProviderProfile,
        on_delete=models.CASCADE,
        related_name="gallery_items",
        verbose_name=_("مزوّد الخدمة"),
    )
    image = models.ImageField(_("الصورة"), upload_to="profiles/gallery/")
    description = models.CharField(_("الوصف"), max_length=255, blank=True)
    created_at = models.DateTimeField(_("تاريخ الإضافة"), auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("صورة معرض")
        verbose_name_plural = _("صور المعرض")

    def __str__(self):
        return f"{self.provider} - {self.pk}"


class Favorite(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="favorites",
        verbose_name=_("المستخدم"),
    )
    provider = models.ForeignKey(
        ProviderProfile,
        on_delete=models.CASCADE,
        related_name="favorited_by",
        verbose_name=_("مزوّد الخدمة"),
    )
    created_at = models.DateTimeField(_("تاريخ الإضافة"), auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("مفضلة")
        verbose_name_plural = _("المفضلات")
        constraints = [
            models.UniqueConstraint(fields=["user", "provider"], name="unique_favorite")
        ]

    def __str__(self):
        return f"{self.user} -> {self.provider}"
