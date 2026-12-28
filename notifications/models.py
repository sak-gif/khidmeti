from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Notification(models.Model):
    class Kind(models.TextChoices):
        NEW_OFFER = "new_offer", _("عرض جديد")
        OFFER_ACCEPTED = "offer_accepted", _("تم قبول العرض")
        NEW_MESSAGE = "new_message", _("رسالة جديدة")
        MISSION_STATUS = "mission_status", _("حالة المهمة")
        REVIEW_RECEIVED = "review_received", _("تقييم جديد")
        SYSTEM = "system", _("نظام")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
        verbose_name=_("المستخدم"),
    )
    kind = models.CharField(_("النوع"), max_length=30, choices=Kind.choices)
    title = models.CharField(_("العنوان"), max_length=200)
    body = models.TextField(_("المحتوى"), blank=True)
    url = models.CharField(_("الرابط"), max_length=255, blank=True)
    is_read = models.BooleanField(_("مقروء"), default=False)
    created_at = models.DateTimeField(_("تاريخ الإنشاء"), auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("إشعار")
        verbose_name_plural = _("الإشعارات")
        indexes = [
            models.Index(fields=["user", "is_read"], name="notif_user_read_idx"),
        ]

    def __str__(self):
        return f"{self.user}: {self.title}"
