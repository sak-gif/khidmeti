from django import forms
from django.utils.translation import gettext_lazy as _

from requests_offers.models import Mission
from reviews.models import Report


class WarnUserForm(forms.Form):
    reason = forms.CharField(
        label=_("سبب التحذير"),
        max_length=500,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        error_messages={"required": _("سبب التحذير مطلوب.")},
    )


class SuspendUserForm(forms.Form):
    reason = forms.CharField(
        label=_("سبب التعليق"),
        max_length=255,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        error_messages={"required": _("سبب التعليق مطلوب.")},
    )
    duration_days = forms.IntegerField(
        label=_("المدة بالأيام (اتركه فارغاً لتعليق غير محدد)"),
        required=False,
        min_value=1,
        max_value=365,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 365}),
    )


class UnsuspendUserForm(forms.Form):
    reason = forms.CharField(
        label=_("ملاحظة (اختياري)"),
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )


class AdminPasswordResetForm(forms.Form):
    password1 = forms.CharField(
        label=_("كلمة المرور الجديدة"),
        widget=forms.PasswordInput(attrs={"class": "form-control"}, render_value=False),
        error_messages={"required": _("كلمة المرور مطلوبة.")},
    )
    password2 = forms.CharField(
        label=_("تأكيد كلمة المرور"),
        widget=forms.PasswordInput(attrs={"class": "form-control"}, render_value=False),
        error_messages={"required": _("تأكيد كلمة المرور مطلوب.")},
    )

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", _("كلمتا المرور غير متطابقتين."))
        return cleaned


class DeleteUserForm(forms.Form):
    reason = forms.CharField(
        label=_("سبب حذف الحساب"),
        max_length=255,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        error_messages={"required": _("سبب حذف الحساب مطلوب.")},
    )
    confirm = forms.BooleanField(
        label=_("أؤكد حذف هذا الحساب وإخفاء بياناته الشخصية"),
        required=True,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
        error_messages={"required": _("يرجى تأكيد حذف الحساب.")},
    )


class CategoryAdminForm(forms.Form):
    name = forms.CharField(
        label=_("الاسم"),
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    icon = forms.CharField(
        label=_("الأيقونة"),
        max_length=50,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    order = forms.IntegerField(
        label=_("الترتيب"),
        min_value=0,
        initial=0,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 0}),
    )
    is_active = forms.BooleanField(
        label=_("نشط"),
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )


class RequestCancelAdminForm(forms.Form):
    reason = forms.CharField(
        label=_("سبب الإلغاء"),
        max_length=255,
        widget=forms.TextInput(attrs={"class": "form-control"}),
        error_messages={"required": _("سبب الإلغاء مطلوب.")},
    )


class VerificationApproveForm(forms.Form):
    note = forms.CharField(
        label=_("ملاحظة (اختياري)"),
        max_length=1000,
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )


class VerificationRejectForm(forms.Form):
    note = forms.CharField(
        label=_("سبب الرفض"),
        max_length=1000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        error_messages={"required": _("سبب الرفض مطلوب.")},
    )


class DisputeResolveForm(forms.Form):
    outcome = forms.ChoiceField(
        label=_("قرار حل النزاع"),
        choices=Mission.DisputeResolution.choices,
        widget=forms.RadioSelect,
    )
    note = forms.CharField(
        label=_("ملاحظة الحل"),
        max_length=1000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        error_messages={"required": _("ملاحظة الحل مطلوبة.")},
    )


class ReportHandleForm(forms.Form):
    decision = forms.ChoiceField(
        label=_("قرار المعالجة"),
        choices=[
            ("confirm", _("بلاغ مؤكّد — اتخاذ إجراء")),
            ("dismiss", _("بلاغ غير مؤسس — رفض البلاغ")),
        ],
        initial="confirm",
        widget=forms.RadioSelect,
    )
    sanction = forms.ChoiceField(
        label=_("العقوبة على الحساب المبلّغ عنه"),
        choices=Report.Sanction.choices,
        required=False,
        initial=Report.Sanction.WARNING,
        widget=forms.RadioSelect,
    )
    duration_days = forms.IntegerField(
        label=_("مدة التعليق بالأيام (اتركه فارغاً لتعليق غير محدد)"),
        required=False,
        min_value=1,
        max_value=365,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 365}),
    )
    remove_review = forms.BooleanField(
        label=_("حذف التقييم المخالف أيضاً"),
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    admin_note = forms.CharField(
        label=_("ملاحظة الإدارة"),
        max_length=2000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        error_messages={"required": _("ملاحظة الإدارة مطلوبة عند معالجة البلاغ.")},
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("decision") == "confirm" and not cleaned.get("sanction"):
            self.add_error("sanction", _("يرجى اختيار عقوبة."))
        return cleaned
