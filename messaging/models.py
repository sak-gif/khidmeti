from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Conversation(models.Model):
    request = models.ForeignKey(
        "requests_offers.Request",
        on_delete=models.CASCADE,
        related_name="conversations",
        verbose_name=_("الطلب"),
    )
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="client_conversations",
        verbose_name=_("الزبون"),
    )
    provider = models.ForeignKey(
        "profiles.ProviderProfile",
        on_delete=models.CASCADE,
        related_name="conversations",
        verbose_name=_("مزوّد الخدمة"),
    )
    created_at = models.DateTimeField(_("تاريخ الإنشاء"), auto_now_add=True)
    updated_at = models.DateTimeField(_("آخر تحديث"), auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = _("محادثة")
        verbose_name_plural = _("المحادثات")
        constraints = [
            models.UniqueConstraint(
                fields=["request", "client", "provider"], name="unique_conversation"
            )
        ]

    def __str__(self):
        return f"Conversation #{self.pk}"


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
        verbose_name=_("المحادثة"),
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_messages",
        verbose_name=_("المرسل"),
    )
    body = models.TextField(_("النص"), blank=True)
    image = models.ImageField(_("صورة"), upload_to="messages/images/", blank=True)
    is_read = models.BooleanField(_("مقروءة"), default=False)
    read_at = models.DateTimeField(_("تاريخ القراءة"), null=True, blank=True)
    created_at = models.DateTimeField(_("تاريخ الإرسال"), auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = _("رسالة")
        verbose_name_plural = _("الرسائل")
        indexes = [
            models.Index(fields=["conversation", "is_read"], name="msg_conv_read_idx"),
        ]

    def __str__(self):
        return f"Message #{self.pk}"
