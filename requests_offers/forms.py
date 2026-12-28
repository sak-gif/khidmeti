from django import forms
from django.utils.translation import gettext_lazy as _

from catalog.models import City, Moughataa, Neighborhood, Profession
from profiles.models import ProviderProfile
from .models import Offer, Payment, Request


class RequestForm(forms.ModelForm):
    class Meta:
        model = Request
        fields = ["title", "profession", "description", "city", "moughataa", "neighborhood", "location_text", "is_remote", "preferred_date", "budget", "target_provider"]
        widgets = {
            "title": forms.TextInput(attrs={"class":"form-control"}),
            "profession": forms.Select(attrs={"class":"form-select"}),
            "description": forms.Textarea(attrs={"class":"form-control", "rows":4}),
            "city": forms.Select(attrs={"class":"form-select"}),
            "moughataa": forms.Select(attrs={"class":"form-select"}),
            "neighborhood": forms.Select(attrs={"class":"form-select"}),
            "location_text": forms.TextInput(attrs={"class":"form-control"}),
            "is_remote": forms.CheckboxInput(attrs={"class":"form-check-input"}),
            "preferred_date": forms.DateInput(attrs={"class":"form-control", "type":"date"}),
            "budget": forms.NumberInput(attrs={"class":"form-control", "min":"0"}),
            "target_provider": forms.Select(attrs={"class":"form-select"}),
        }
        labels = {
            "title": _("عنوان الطلب"),
            "profession": _("المهنة"),
            "description": _("وصف الحاجة"),
            "city": _("المدينة"),
            "moughataa": _("المقاطعة"),
            "neighborhood": _("الحي"),
            "location_text": _("موقع تقريبي"),
            "is_remote": _("يمكن عن بُعد"),
            "preferred_date": _("التاريخ المفضل"),
            "budget": _("ميزانية تقديرية (أوقية)"),
            "target_provider": _("مزوّد محدد (اختياري)"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["profession"].queryset = Profession.objects.filter(is_active=True).order_by("order","name")
        self.fields["city"].queryset = City.objects.filter(is_active=True).order_by("name")
        self.fields["moughataa"].queryset = Moughataa.objects.select_related("city").order_by("city__name","name")
        self.fields["moughataa"].required = False
        self.fields["neighborhood"].queryset = Neighborhood.objects.select_related("moughataa").order_by("name")
        self.fields["neighborhood"].required = False
        self.fields["target_provider"].queryset = ProviderProfile.objects.select_related("user").all()
        self.fields["target_provider"].required = False
        self.fields["city"].required = False


class OfferForm(forms.ModelForm):
    class Meta:
        model = Offer
        fields = ["price", "duration_days", "message"]
        widgets = {
            "price": forms.NumberInput(attrs={"class":"form-control","min":"0"}),
            "duration_days": forms.NumberInput(attrs={"class":"form-control","min":"1"}),
            "message": forms.Textarea(attrs={"class":"form-control","rows":3}),
        }
        labels = {
            "price": _("السعر المقترح (أوقية)"),
            "duration_days": _("المدة بالأيام"),
            "message": _("رسالة للزبون"),
        }


class PaymentForm(forms.Form):
    method = forms.ChoiceField(
        choices=Payment.Method.choices,
        label=_("طريقة الدفع"),
        initial=Payment.Method.BANKILY,
        widget=forms.Select(attrs={"class": "form-select", "id": "id_payment_method"}),
    )
    transaction_reference = forms.CharField(
        required=False,
        max_length=120,
        label=_("رقم العملية"),
        widget=forms.TextInput(attrs={"class": "form-control", "dir": "ltr", "placeholder": "TXN-123456"}),
    )
    proof_image = forms.ImageField(
        required=False,
        label=_("صورة إثبات الدفع (لقطة الشاشة)"),
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/*"}),
    )
