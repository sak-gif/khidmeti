import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

PHONE_REGEX = re.compile(r"^\+222\d{8}$")


def normalize_phone(raw_phone):
    if raw_phone is None:
        raise ValidationError(_("أدخل رقم هاتف موريتاني يبدأ بـ +222"))
    cleaned = re.sub(r"[\s().-]", "", str(raw_phone).strip())
    if cleaned.startswith("00222"):
        cleaned = "+" + cleaned[2:]
    elif cleaned.startswith("222") and not cleaned.startswith("+222"):
        cleaned = "+" + cleaned
    if not PHONE_REGEX.match(cleaned):
        raise ValidationError(_("رقم الهاتف يجب أن يبدأ بـ +222 ويتبعه 8 أرقام"))
    return cleaned


def validate_phone(value):
    normalize_phone(value)
