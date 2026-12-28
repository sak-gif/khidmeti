from django import forms
from django.utils.translation import gettext_lazy as _


class ReviewForm(forms.Form):
    rating = forms.TypedChoiceField(
        choices=[(i, f"{i} ★") for i in range(1, 6)],
        coerce=int,
        label=_("التقييم"),
        widget=forms.Select(attrs={"class": "form-select", "style": "max-width:140px;"}),
    )
    comment = forms.CharField(
        required=False,
        max_length=2000,
        label=_("التعليق (اختياري)"),
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )


class ReplyForm(forms.Form):
    reply = forms.CharField(
        max_length=2000,
        label=_("ردك على التقييم"),
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )


class ReportForm(forms.Form):
    reason = forms.CharField(
        max_length=200,
        label=_("سبب البلاغ"),
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": _("مثال: كلام مسيء أو غير صحيح")}),
    )
    description = forms.CharField(
        required=False,
        max_length=2000,
        label=_("تفاصيل إضافية (اختياري)"),
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )
