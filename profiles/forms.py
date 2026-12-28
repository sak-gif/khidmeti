from django import forms
from django.utils.translation import gettext_lazy as _

from catalog.models import City, Moughataa, Neighborhood, Profession
from .models import GalleryItem, ProviderProfile


class ProviderProfileForm(forms.ModelForm):
    class Meta:
        model = ProviderProfile
        fields = [
            "photo", "bio", "professions", "experience_years", "city", "moughataa",
            "neighborhood", "service_area", "payment_number", "hourly_rate", "daily_rate", "starting_price", "availability",
        ]
        widgets = {
            "photo": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "bio": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "professions": forms.CheckboxSelectMultiple(),
            "experience_years": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "city": forms.Select(attrs={"class": "form-select"}),
            "moughataa": forms.Select(attrs={"class": "form-select"}),
            "neighborhood": forms.Select(attrs={"class": "form-select"}),
            "service_area": forms.TextInput(attrs={"class": "form-control"}),
            "payment_number": forms.TextInput(attrs={"class": "form-control", "dir": "ltr"}),
            "hourly_rate": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "daily_rate": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "starting_price": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "availability": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["professions"].queryset = Profession.objects.filter(is_active=True).order_by("order", "name")
        self.fields["city"].queryset = City.objects.filter(is_active=True).order_by("name")
        self.fields["moughataa"].queryset = Moughataa.objects.select_related("city").order_by("city__name", "name")
        self.fields["neighborhood"].queryset = Neighborhood.objects.select_related("moughataa").order_by("name")
        for name in ["photo","moughataa","neighborhood","service_area","payment_number","hourly_rate","daily_rate","starting_price"]:
            self.fields[name].required = False


class GalleryItemForm(forms.ModelForm):
    class Meta:
        model = GalleryItem
        fields = ["image", "description"]
        widgets = {
            "image": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "description": forms.TextInput(attrs={"class": "form-control"}),
        }


class VerificationForm(forms.ModelForm):
    class Meta:
        model = ProviderProfile
        fields = ["id_document", "diploma_document"]
        widgets = {
            "id_document": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "diploma_document": forms.ClearableFileInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["id_document"].required = not bool(self.instance and self.instance.id_document)
        self.fields["diploma_document"].required = False
