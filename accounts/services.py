import re

from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

PHONE_REGEX = re.compile(r"^\+222\d{8}$")
MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15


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


def register_user(*, phone, password, name, mode):
    phone = normalize_phone(phone)
    if get_user_model().objects.filter(phone=phone).exists():
        raise ValidationError({"phone": _("يوجد حساب بهذا الرقم بالفعل.")})
    user = get_user_model().objects.create_user(
        phone=phone,
        password=password,
        name=name.strip(),
        mode=mode,
        language="ar",
    )
    return user


def is_locked(user):
    return bool(user.locked_until and user.locked_until > timezone.now())


def authenticate_user(request, *, phone, password):
    try:
        phone = normalize_phone(phone)
    except ValidationError as exc:
        return None, exc.messages[0]

    user = get_user_model().objects.filter(phone=phone).first()
    if user and is_locked(user):
        return None, _("تم قفل الحساب مؤقتاً بسبب محاولات كثيرة. حاول لاحقاً.")

    auth_user = authenticate(request, username=phone, password=password)
    if auth_user is None:
        if user:
            user.failed_login_attempts += 1
            updates = ["failed_login_attempts"]
            if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                user.locked_until = timezone.now() + timezone.timedelta(minutes=LOCK_MINUTES)
                user.failed_login_attempts = 0
                updates.extend(["locked_until"])
            user.save(update_fields=updates)
        return None, _("رقم الهاتف أو كلمة المرور غير صحيحة.")

    if auth_user.failed_login_attempts or auth_user.locked_until:
        auth_user.failed_login_attempts = 0
        auth_user.locked_until = None
        auth_user.save(update_fields=["failed_login_attempts", "locked_until"])
    return auth_user, None


def switch_mode(user, mode):
    if mode not in get_user_model().Mode.values:
        raise ValidationError(_("وضع غير صالح."))
    user.mode = mode
    user.save(update_fields=["mode"])
    return user
