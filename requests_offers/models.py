from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Request(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", _("مفتوح")
        ASSIGNED = "assigned", _("تم الإسناد")
        EXPIRED = "expired", _("منتهي")
        CANCELLED = "cancelled", _("ملغي")

    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="service_requests",
        verbose_name=_("الزبون"),
    )
    profession = models.ForeignKey(
        "catalog.Profession",
        on_delete=models.PROTECT,
        related_name="requests",
        verbose_name=_("المهنة"),
    )
    title = models.CharField(_("العنوان"), max_length=200)
    description = models.TextField(_("الوصف"))
    city = models.ForeignKey(
        "catalog.City",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requests",
        verbose_name=_("المدينة"),
    )
    moughataa = models.ForeignKey(
        "catalog.Moughataa",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requests",
        verbose_name=_("المقاطعة"),
    )
    neighborhood = models.ForeignKey(
        "catalog.Neighborhood",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requests",
        verbose_name=_("الحي"),
    )
    location_text = models.CharField(_("الموقع"), max_length=255, blank=True)
    is_remote = models.BooleanField(_("عن بُعد"), default=False)
    preferred_date = models.DateField(_("التاريخ المطلوب"), null=True, blank=True)
    budget = models.DecimalField(
        _("الميزانية التقديرية (أوقية)"),
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )
    status = models.CharField(
        _("الحالة"), max_length=20, choices=Status.choices, default=Status.OPEN
    )
    target_provider = models.ForeignKey(
        "profiles.ProviderProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_requests",
        verbose_name=_("مزوّد محدد"),
    )
    created_at = models.DateTimeField(_("تاريخ الإنشاء"), auto_now_add=True)
    updated_at = models.DateTimeField(_("تاريخ التحديث"), auto_now=True)
    expires_at = models.DateTimeField(_("تاريخ الانتهاء"), null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("طلب خدمة")
        verbose_name_plural = _("طلبات الخدمات")

    def __str__(self):
        return self.title


class RequestImage(models.Model):
    request = models.ForeignKey(
        Request,
        on_delete=models.CASCADE,
        related_name="images",
        verbose_name=_("الطلب"),
    )
    image = models.ImageField(_("الصورة"), upload_to="requests/images/")
    created_at = models.DateTimeField(_("تاريخ الإضافة"), auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = _("صورة طلب")
        verbose_name_plural = _("صور الطلبات")

    def __str__(self):
        return f"{self.request} - {self.pk}"


class Offer(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", _("قيد الانتظار")
        ACCEPTED = "accepted", _("مقبول")
        REJECTED = "rejected", _("مرفوض")
        CLOSED = "closed", _("مغلق")

    request = models.ForeignKey(
        Request,
        on_delete=models.CASCADE,
        related_name="offers",
        verbose_name=_("الطلب"),
    )
    provider = models.ForeignKey(
        "profiles.ProviderProfile",
        on_delete=models.CASCADE,
        related_name="offers",
        verbose_name=_("مزوّد الخدمة"),
    )
    price = models.DecimalField(_("السعر (أوقية)"), max_digits=10, decimal_places=2)
    duration_days = models.PositiveIntegerField(_("المدة بالأيام"), null=True, blank=True)
    message = models.TextField(_("الرسالة"), blank=True)
    status = models.CharField(
        _("الحالة"), max_length=20, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(_("تاريخ الإنشاء"), auto_now_add=True)
    updated_at = models.DateTimeField(_("تاريخ التحديث"), auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("عرض")
        verbose_name_plural = _("العروض")
        constraints = [
            models.UniqueConstraint(
                fields=["request", "provider"], name="unique_offer_per_provider"
            )
        ]

    def __str__(self):
        return f"{self.provider} -> {self.request}"


class Mission(models.Model):
    class Status(models.TextChoices):
        ASSIGNED = "assigned", _("مُسندة")
        IN_PROGRESS = "in_progress", _("قيد التنفيذ")
        AWAITING_CONFIRMATION = "awaiting_confirmation", _("بانتظار التأكيد")
        AWAITING_PAYMENT = "awaiting_payment", _("بانتظار الدفع")
        COMPLETED = "completed", _("مكتملة")
        RATED = "rated", _("مقيّمة")
        CANCELLED = "cancelled", _("ملغاة")
        DISPUTED = "disputed", _("متنازع عليها")

    class DisputeResolution(models.TextChoices):
        CONFIRM_PAYMENT = "confirm_payment", _("تأكيد الدفع وإتمام المهمة")
        CANCEL_MISSION = "cancel_mission", _("إلغاء المهمة")

    request = models.OneToOneField(
        Request,
        on_delete=models.PROTECT,
        related_name="mission",
        verbose_name=_("الطلب"),
    )
    offer = models.OneToOneField(
        Offer,
        on_delete=models.PROTECT,
        related_name="mission",
        verbose_name=_("العرض"),
    )
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="client_missions",
        verbose_name=_("الزبون"),
    )
    provider = models.ForeignKey(
        "profiles.ProviderProfile",
        on_delete=models.PROTECT,
        related_name="missions",
        verbose_name=_("مزوّد الخدمة"),
    )
    agreed_price = models.DecimalField(
        _("المبلغ المتفق عليه (أوقية)"), max_digits=10, decimal_places=2
    )
    status = models.CharField(
        _("الحالة"), max_length=30, choices=Status.choices, default=Status.ASSIGNED
    )
    started_at = models.DateTimeField(_("تاريخ البدء"), null=True, blank=True)
    completed_at = models.DateTimeField(_("تاريخ الإتمام"), null=True, blank=True)
    cancelled_at = models.DateTimeField(_("تاريخ الإلغاء"), null=True, blank=True)
    cancellation_reason = models.TextField(_("سبب الإلغاء"), blank=True)
    dispute_reason = models.CharField(_("سبب النزاع"), max_length=500, blank=True, default="")
    dispute_opened_at = models.DateTimeField(_("تاريخ فتح النزاع"), null=True, blank=True)
    dispute_resolved_at = models.DateTimeField(_("تاريخ حل النزاع"), null=True, blank=True)
    dispute_resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="disputes_resolved",
        verbose_name=_("حُلّ النزاع بواسطة"),
    )
    dispute_resolution = models.CharField(
        _("قرار حل النزاع"), max_length=30, choices=DisputeResolution.choices, blank=True, default=""
    )
    created_at = models.DateTimeField(_("تاريخ الإنشاء"), auto_now_add=True)
    updated_at = models.DateTimeField(_("تاريخ التحديث"), auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("مهمة")
        verbose_name_plural = _("المهام")

    def __str__(self):
        return f"Mission #{self.pk}"


class MissionStatusHistory(models.Model):
    mission = models.ForeignKey(
        Mission,
        on_delete=models.CASCADE,
        related_name="status_history",
        verbose_name=_("المهمة"),
    )
    from_status = models.CharField(_("من حالة"), max_length=30, blank=True)
    to_status = models.CharField(_("إلى حالة"), max_length=30)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mission_status_changes",
        verbose_name=_("تم التغيير بواسطة"),
    )
    note = models.TextField(_("ملاحظة"), blank=True)
    created_at = models.DateTimeField(_("التاريخ"), auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = _("سجل حالة المهمة")
        verbose_name_plural = _("سجلات حالة المهام")

    def __str__(self):
        return f"{self.mission_id}: {self.from_status} -> {self.to_status}"


class Payment(models.Model):
    class Method(models.TextChoices):
        BANKILY = "bankily", _("بنكيلي")
        MASRVI = "masrvi", _("مصرفي")
        SEDAD = "sedad", _("سداد")
        CLICK = "click", _("كليك")
        OTHER_APP = "other_app", _("تطبيق بنكي آخر")
        CASH = "cash", _("نقداً")

    class Status(models.TextChoices):
        PENDING_CLIENT = "pending_client", _("بانتظار تأكيد الزبون")
        PENDING_PROVIDER = "pending_provider", _("بانتظار تأكيد المزوّد")
        CONFIRMED = "confirmed", _("مؤكد")
        DISPUTED = "disputed", _("متنازع عليه")
        CANCELLED = "cancelled", _("ملغي")

    mission = models.OneToOneField(
        Mission,
        on_delete=models.CASCADE,
        related_name="payment",
        verbose_name=_("المهمة"),
    )
    amount = models.DecimalField(_("المبلغ (أوقية)"), max_digits=10, decimal_places=2)
    method = models.CharField(
        _("طريقة الدفع"), max_length=20, choices=Method.choices, blank=True
    )
    payment_number = models.CharField(_("رقم الدفع للمزوّد"), max_length=32, blank=True)
    status = models.CharField(
        _("الحالة"), max_length=30, choices=Status.choices, default=Status.PENDING_CLIENT
    )
    transaction_reference = models.CharField(_("رقم العملية"), max_length=120, blank=True)
    proof_image = models.ImageField(
        _("إثبات الدفع"), upload_to="payments/proofs/", blank=True
    )
    client_confirmed_at = models.DateTimeField(
        _("تأكيد الزبون"), null=True, blank=True
    )
    provider_confirmed_at = models.DateTimeField(
        _("تأكيد المزوّد"), null=True, blank=True
    )
    client_deadline = models.DateTimeField(_("مهلة الزبون"), null=True, blank=True)
    provider_deadline = models.DateTimeField(_("مهلة المزوّد"), null=True, blank=True)
    created_at = models.DateTimeField(_("تاريخ الإنشاء"), auto_now_add=True)
    updated_at = models.DateTimeField(_("تاريخ التحديث"), auto_now=True)

    class Meta:
        verbose_name = _("دفع")
        verbose_name_plural = _("المدفوعات")

    def __str__(self):
        return f"Payment for mission #{self.mission_id}"
