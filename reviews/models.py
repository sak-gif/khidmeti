from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


class Review(models.Model):
    mission = models.ForeignKey(
        "requests_offers.Mission",
        on_delete=models.CASCADE,
        related_name="reviews",
        verbose_name=_("المهمة"),
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews_written",
        verbose_name=_("الكاتب"),
    )
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews_received",
        verbose_name=_("المستهدف"),
    )
    rating = models.PositiveSmallIntegerField(
        _("التقييم"),
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(_("التعليق"), blank=True)
    reply = models.TextField(_("الرد"), blank=True)
    replied_at = models.DateTimeField(_("تاريخ الرد"), null=True, blank=True)
    created_at = models.DateTimeField(_("تاريخ الإنشاء"), auto_now_add=True)
    updated_at = models.DateTimeField(_("تاريخ التحديث"), auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("تقييم")
        verbose_name_plural = _("التقييمات")
        constraints = [
            models.UniqueConstraint(
                fields=["mission", "author"], name="unique_review_per_author"
            ),
            models.CheckConstraint(
                condition=models.Q(rating__gte=1) & models.Q(rating__lte=5),
                name="review_rating_1_to_5",
            ),
        ]

    def __str__(self):
        return f"Review {self.rating}/5"


class Report(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", _("مفتوح")
        UNDER_REVIEW = "under_review", _("قيد المراجعة")
        RESOLVED = "resolved", _("تمت المعالجة")
        DISMISSED = "dismissed", _("مرفوض")

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reports_made",
        verbose_name=_("المبلّغ"),
    )
    reported_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports_received",
        verbose_name=_("المبلّغ عنه"),
    )
    mission = models.ForeignKey(
        "requests_offers.Mission",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports",
        verbose_name=_("المهمة"),
    )
    review = models.ForeignKey(
        Review,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports",
        verbose_name=_("التقييم"),
    )
    reason = models.CharField(_("السبب"), max_length=200)
    description = models.TextField(_("الوصف"), blank=True)
    status = models.CharField(
        _("الحالة"), max_length=20, choices=Status.choices, default=Status.OPEN
    )

    class Sanction(models.TextChoices):
        WARNING = "warning", _("تحذير")
        SUSPEND = "suspend", _("تعليق الحساب")
        DELETE = "delete", _("حذف الحساب")

    admin_note = models.TextField(_("ملاحظة الإدارة"), blank=True)
    sanction = models.CharField(
        _("العقوبة المطبقة"), max_length=20, choices=Sanction.choices, blank=True, default=""
    )
    review_removed = models.BooleanField(_("حُذف التقييم المخالف"), default=False)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports_resolved",
        verbose_name=_("عولج بواسطة"),
    )
    resolved_at = models.DateTimeField(_("تاريخ المعالجة"), null=True, blank=True)
    created_at = models.DateTimeField(_("تاريخ الإنشاء"), auto_now_add=True)
    updated_at = models.DateTimeField(_("تاريخ التحديث"), auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("بلاغ")
        verbose_name_plural = _("البلاغات")

    def __str__(self):
        return self.reason
