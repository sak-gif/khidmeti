from django import forms
from django.utils.translation import gettext_lazy as _

from .services import MAX_IMAGE_BYTES, MAX_MESSAGE_LENGTH


class MessageForm(forms.Form):
    body = forms.CharField(
        required=False,
        max_length=MAX_MESSAGE_LENGTH,
        label=_("الرسالة"),
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": _("اكتب رسالتك هنا...")}),
    )
    image = forms.ImageField(
        required=False,
        label=_("صورة (اختياري)"),
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/*"}),
    )

    def clean(self):
        cleaned = super().clean()
        body = (cleaned.get("body") or "").strip()
        image = cleaned.get("image")
        if not body and not image:
            raise forms.ValidationError(_("اكتب نص الرسالة أو أرفق صورة."))
        if image and getattr(image, "size", 0) > MAX_IMAGE_BYTES:
            raise forms.ValidationError(_("حجم الصورة كبير جداً (الحد الأقصى 5 ميجابايت)."))
        cleaned["body"] = body
        return cleaned
