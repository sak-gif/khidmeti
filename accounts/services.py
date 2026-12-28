import re
from uuid import uuid4

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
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


def active_suspension_q(*, now=None):
    now = now or timezone.now()
    return Q(is_suspended=True) & (
        Q(suspended_until__isnull=True) | Q(suspended_until__gt=now)
    )


def is_user_suspended(user, *, now=None):
    if not user or not getattr(user, "is_suspended", False):
        return False
    return user.suspended_until is None or user.suspended_until > (now or timezone.now())


def authenticate_user(request, *, phone, password):
    try:
        phone = normalize_phone(phone)
    except ValidationError as exc:
        return None, exc.messages[0]

    user = get_user_model().objects.filter(phone=phone).first()
    if user and is_locked(user):
        return None, _("تم قفل الحساب مؤقتاً بسبب محاولات كثيرة. حاول لاحقاً.")
    if user and is_user_suspended(user):
        return None, _("هذا الحساب معلّق من طرف الإدارة.")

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

    if is_user_suspended(auth_user):
        return None, _("هذا الحساب معلّق من طرف الإدارة.")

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


def ensure_staff_user(user):
    if (
        not user
        or not getattr(user, "is_authenticated", False)
        or not user.is_active
        or not (user.is_staff or user.is_superuser)
        or is_user_suspended(user)
    ):
        raise PermissionDenied("staff access required")


def ensure_can_moderate_user(admin, target):
    ensure_staff_user(admin)
    if target.pk == admin.pk:
        raise ValidationError(_("لا يمكنك اتخاذ إجراء إداري ضد حسابك الخاص."))
    if (target.is_staff or target.is_superuser) and not admin.is_superuser:
        raise PermissionDenied("cannot moderate staff accounts")


def invalidate_user_sessions(user):
    from django.contrib.sessions.models import Session

    prefix = str(user.pk)
    to_delete = []
    for session in Session.objects.filter(expire_date__gte=timezone.now()):
        data = session.get_decoded()
        if str(data.get("_auth_user_id", "")) == prefix:
            to_delete.append(session.session_key)
    if to_delete:
        Session.objects.filter(session_key__in=to_delete).delete()
    return len(to_delete)


def _log_moderation(*, admin, user, action, reason="", report=None):
    from .models import ModerationAction

    return ModerationAction.objects.create(
        user=user,
        user_phone=user.phone or "",
        user_name=user.name or "",
        admin=admin,
        report=report,
        action=action,
        reason=(reason or "")[:500],
    )


def _clean_reason(reason, error_message, *, max_length=500):
    text = (reason or "").strip()
    if not text:
        raise ValidationError(error_message)
    return text[:max_length]


def _validate_duration_days(duration_days):
    if duration_days in (None, ""):
        return None
    if isinstance(duration_days, bool):
        raise ValidationError(_("مدة التعليق غير صالحة."))
    try:
        value = int(duration_days)
    except (TypeError, ValueError):
        raise ValidationError(_("مدة التعليق غير صالحة."))
    if value < 1 or value > 365:
        raise ValidationError(_("مدة التعليق يجب أن تكون بين 1 و365 يوماً."))
    return value


@transaction.atomic
def warn_user(*, admin, user, reason, report=None):
    from notifications.models import Notification
    from notifications.services import notify_user

    target = get_user_model().objects.select_for_update().get(pk=user.pk)
    ensure_can_moderate_user(admin, target)
    reason_text = _clean_reason(reason, _("سبب التحذير مطلوب."))
    from .models import ModerationAction

    action = _log_moderation(
        admin=admin,
        user=target,
        action=ModerationAction.ActionType.WARNING,
        reason=reason_text,
        report=report,
    )
    notify_user(
        user=target,
        kind=Notification.Kind.SYSTEM,
        title=str(_("تحذير من إدارة المنصة")),
        body=reason_text,
        url=reverse("accounts:profile"),
    )
    return action


@transaction.atomic
def suspend_user(*, admin, user, reason, duration_days=None, report=None):
    from notifications.models import Notification
    from notifications.services import notify_user
    from .models import ModerationAction

    target = get_user_model().objects.select_for_update().get(pk=user.pk)
    ensure_can_moderate_user(admin, target)
    reason_text = _clean_reason(reason, _("سبب التعليق مطلوب."), max_length=255)
    days = _validate_duration_days(duration_days)

    target.is_suspended = True
    target.suspended_until = timezone.now() + timezone.timedelta(days=days) if days else None
    target.suspension_reason = reason_text
    target.save(update_fields=["is_suspended", "suspended_until", "suspension_reason"])
    invalidate_user_sessions(target)
    action = _log_moderation(
        admin=admin,
        user=target,
        action=ModerationAction.ActionType.SUSPEND,
        reason=reason_text,
        report=report,
    )
    notify_user(
        user=target,
        kind=Notification.Kind.SYSTEM,
        title=str(_("تم تعليق حسابك")),
        body=reason_text,
        url=reverse("accounts:profile"),
    )
    return action


@transaction.atomic
def unsuspend_user(*, admin, user, reason="", report=None):
    from notifications.models import Notification
    from notifications.services import notify_user
    from .models import ModerationAction

    target = get_user_model().objects.select_for_update().get(pk=user.pk)
    ensure_can_moderate_user(admin, target)
    target.is_suspended = False
    target.suspended_until = None
    target.suspension_reason = ""
    target.save(update_fields=["is_suspended", "suspended_until", "suspension_reason"])
    action = _log_moderation(
        admin=admin,
        user=target,
        action=ModerationAction.ActionType.UNSUSPEND,
        reason=(reason or "").strip()[:500],
        report=report,
    )
    notify_user(
        user=target,
        kind=Notification.Kind.SYSTEM,
        title=str(_("تم رفع التعليق عن حسابك")),
        body=str(_("يمكنك تسجيل الدخول واستخدام المنصة من جديد.")),
        url=reverse("accounts:login"),
    )
    return action


@transaction.atomic
def admin_reset_user_password(*, admin, user, new_password):
    from notifications.models import Notification
    from notifications.services import notify_user
    from .models import ModerationAction

    target = get_user_model().objects.select_for_update().get(pk=user.pk)
    ensure_can_moderate_user(admin, target)
    validate_password(new_password or "", user=target)
    target.set_password(new_password)
    target.failed_login_attempts = 0
    target.locked_until = None
    target.save(update_fields=["password", "failed_login_attempts", "locked_until"])
    invalidate_user_sessions(target)
    action = _log_moderation(
        admin=admin,
        user=target,
        action=ModerationAction.ActionType.PASSWORD_RESET,
        reason=str(_("إعادة تعيين كلمة المرور بعد التحقق من الهوية عبر الهاتف")),
    )
    notify_user(
        user=target,
        kind=Notification.Kind.SYSTEM,
        title=str(_("تمت إعادة تعيين كلمة مرور حسابك")),
        body=str(_("قام المسؤول بإعادة تعيين كلمة المرور بعد التحقق من هاتفك. استخدم كلمة المرور الجديدة للدخول.")),
        url=reverse("accounts:login"),
    )
    return action


def _unique_tombstone_phone():
    User = get_user_model()
    while True:
        candidate = "+222" + f"{uuid4().int % 100000000:08d}"
        if not User.objects.filter(phone=candidate).exists():
            return candidate


def user_has_business_history(uid):
    from messaging.models import Message
    from requests_offers.models import Mission, Offer, Request
    from reviews.models import Review

    if Request.objects.filter(client_id=uid).exists():
        return True
    if Mission.objects.filter(Q(client_id=uid) | Q(provider__user_id=uid)).exists():
        return True
    if Offer.objects.filter(provider__user_id=uid).exists():
        return True
    if Review.objects.filter(Q(author_id=uid) | Q(target_user_id=uid)).exists():
        return True
    if Message.objects.filter(sender_id=uid).exists():
        return True
    return False


def _purge_user_files(profile):
    if not profile:
        return
    for field_name in ("photo", "id_document", "diploma_document"):
        f = getattr(profile, field_name, None)
        if f:
            try:
                f.delete(save=False)
            except Exception:
                pass
    profile.photo = ""
    profile.id_document = ""
    profile.diploma_document = ""


@transaction.atomic
def delete_user_account(*, admin, user, reason, report=None):
    from .models import ModerationAction
    from profiles.models import ProviderProfile as ProfileModel

    User = get_user_model()
    target = User.objects.select_for_update().get(pk=user.pk)
    ensure_can_moderate_user(admin, target)
    reason_text = _clean_reason(reason, _("سبب حذف الحساب مطلوب."))

    _log_moderation(
        admin=admin,
        user=target,
        action=ModerationAction.ActionType.DELETE,
        reason=reason_text,
        report=report,
    )

    profile = ProfileModel.objects.filter(user_id=target.pk).first()
    has_history = user_has_business_history(target.pk)
    invalidate_user_sessions(target)

    if has_history:
        _purge_user_files(profile)
        target.name = str(_("مستخدم محذوف"))[:120]
        target.phone = _unique_tombstone_phone()
        target.is_active = False
        target.is_staff = False
        target.is_superuser = False
        target.is_suspended = False
        target.suspended_until = None
        target.suspension_reason = ""
        target.set_unusable_password()
        target.save()
        if profile:
            profile.bio = ""
            profile.service_area = ""
            profile.payment_number = ""
            profile.photo = ""
            profile.verification_status = ProfileModel.VerificationStatus.UNVERIFIED
            profile.verified_at = None
            profile.save(update_fields=[
                "bio", "service_area", "payment_number", "photo",
                "id_document", "diploma_document",
                "verification_status", "verified_at", "updated_at",
            ])
        return "anonymized"

    if profile:
        _purge_user_files(profile)
    target.delete()
    return "deleted"
