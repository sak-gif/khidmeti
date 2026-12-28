from django import forms
from django.contrib.auth.password_validation import validate_password
from django.utils.translation import gettext_lazy as _

from .models import User
from .services import normalize_phone


class RegistrationForm(forms.ModelForm):
    password1 = forms.CharField(label=_("كلمة المرور"), widget=forms.PasswordInput(attrs={"class":"form-control","autocomplete":"new-password"}), strip=False)
    password2 = forms.CharField(label=_("تأكيد كلمة المرور"), widget=forms.PasswordInput(attrs={"class":"form-control","autocomplete":"new-password"}), strip=False)
    consent = forms.BooleanField(
        label=_("أوافق على سياسة الخصوصية وجمع البيانات اللازمة لتقديم الخدمة."),
        required=True,
        error_messages={"required": _("الموافقة على سياسة الخصوصية مطلوبة لإنشاء الحساب.")},
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    class Meta:
        model = User
        fields = ["name", "phone", "mode"]
        labels = {
            "name": _("الاسم"),
            "phone": _("رقم الهاتف"),
            "mode": _("أنا"),
        }
        widgets = {
            "name": forms.TextInput(attrs={"class":"form-control","autocomplete":"name"}),
            "phone": forms.TextInput(attrs={"class":"form-control","placeholder":"+222XXXXXXXX","autocomplete":"tel","dir":"ltr","inputmode":"tel"}),
            "mode": forms.RadioSelect,
        }

    def clean_phone(self):
        return normalize_phone(self.cleaned_data["phone"])

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", _("كلمتا المرور غير متطابقتين."))
        if p1:
            user = User(
                phone=cleaned.get("phone") or "",
                name=cleaned.get("name") or "",
            )
            validate_password(p1, user=user)
        return cleaned


class LoginForm(forms.Form):
    phone = forms.CharField(
        label=_("رقم الهاتف"),
        widget=forms.TextInput(attrs={"class":"form-control","placeholder":"+222XXXXXXXX","autocomplete":"tel","dir":"ltr","inputmode":"tel"}),
    )
    password = forms.CharField(label=_("كلمة المرور"), widget=forms.PasswordInput(attrs={"class":"form-control","autocomplete":"current-password"}), strip=False)

    def clean_phone(self):
        return normalize_phone(self.cleaned_data["phone"])


class ModeSwitchForm(forms.Form):
    mode = forms.ChoiceField(label=_("الوضع"), choices=User.Mode.choices, widget=forms.RadioSelect)


class PersonalInfoForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["name", "language"]
        labels = {"name": _("الاسم"), "language": _("اللغة المفضلة")}
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "maxlength": "120"}),
            "language": forms.Select(attrs={"class": "form-select"}),
        }

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if not name:
            raise forms.ValidationError(_("الاسم مطلوب."))
        return name
