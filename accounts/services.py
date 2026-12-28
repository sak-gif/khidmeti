import re
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

PHONE_REGEX = re.compile(r"^\+222\d{8}$")
MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15
LOGIN_IP_LIMIT = 60
LOGIN_IP_WINDOW_SECONDS = 10 * 60
REGISTER_IP_LIMIT = 30
REGISTER_IP_WINDOW_SECONDS = 60 * 60


def _client_ip(request):
    if request is None:
        return "local"
    remote = (request.META.get("REMOTE_ADDR") or "unknown").strip()
    if getattr(settings, "TRUST_PROXY_CLIENT_IP", False):
        forwarded = (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
        if forwarded:
            return forwarded[:64]
    return remote[:64]


def _rate_limit_key(prefix, request):
    return f"khidmeti:rl:{prefix}:{_client_ip(request)}"


def is_rate_limited(prefix, request, *, limit, window_seconds):
    count = cache.get(_rate_limit_key(prefix, request), 0)
    return int(count or 0) >= limit


def record_rate_limit_hit(prefix, request, *, window_seconds):
    key = _rate_limit_key(prefix, request)
    if cache.add(key, 1, timeout=window_seconds):
        return 1
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window_seconds)
        return 1


def clear_rate_limit(prefix, request):
    cache.delete(_rate_limit_key(prefix, request))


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


def register_user(*, phone, password, name, mode, consent=True):
    phone = normalize_phone(phone)
    if get_user_model().objects.filter(phone=phone).exists():
        raise ValidationError({"phone": _("يوجد حساب بهذا الرقم بالفعل.")})
    user = get_user_model().objects.create_user(
        phone=phone,
        password=password,
        name=name.strip(),
        mode=mode,
        language="ar",
        consent_at=timezone.now() if consent else None,
    )
    return user


def update_personal_info(user, *, name, language):
    clean_name = (name or "").strip()
    if not clean_name or len(clean_name) > 120:
        raise ValidationError(_("الاسم مطلوب وبحد أقصى 120 حرفاً."))
    if language not in get_user_model().Language.values:
        raise ValidationError(_("اللغة غير صالحة."))
    user.name = clean_name
    user.language = language
    user.save(update_fields=["name", "language"])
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

    if is_rate_limited(
        "login", request,
        limit=LOGIN_IP_LIMIT, window_seconds=LOGIN_IP_WINDOW_SECONDS,
    ):
        return None, _("محاولات كثيرة جداً من هذا الجهاز. يرجى المحاولة بعد قليل.")

    auth_user = authenticate(request, username=phone, password=password)
    user = get_user_model().objects.filter(phone=phone).first()

    if user and is_locked(user):
        record_rate_limit_hit(
            "login", request, window_seconds=LOGIN_IP_WINDOW_SECONDS
        )
        return None, _("تم قفل الحساب مؤقتاً بسبب محاولات كثيرة. حاول لاحقاً.")
    if user and is_user_suspended(user):
        record_rate_limit_hit(
            "login", request, window_seconds=LOGIN_IP_WINDOW_SECONDS
        )
        return None, _("هذا الحساب معلّق من طرف الإدارة.")

    if auth_user is None:
        record_rate_limit_hit(
            "login", request, window_seconds=LOGIN_IP_WINDOW_SECONDS
        )
        if user:
            with transaction.atomic():
                locked_user = (
                    get_user_model().objects.select_for_update().get(pk=user.pk)
                )
                if is_locked(locked_user):
                    return None, _("تم قفل الحساب مؤقتاً بسبب محاولات كثيرة. حاول لاحقاً.")
                locked_user.failed_login_attempts = (locked_user.failed_login_attempts or 0) + 1
                updates = ["failed_login_attempts"]
                if locked_user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                    locked_user.locked_until = timezone.now() + timezone.timedelta(minutes=LOCK_MINUTES)
                    locked_user.failed_login_attempts = 0
                    updates.append("locked_until")
                locked_user.save(update_fields=updates)
        return None, _("رقم الهاتف أو كلمة المرور غير صحيحة.")

    if is_user_suspended(auth_user):
        record_rate_limit_hit(
            "login", request, window_seconds=LOGIN_IP_WINDOW_SECONDS
        )
        return None, _("هذا الحساب معلّق من طرف الإدارة.")

    clear_rate_limit("login", request)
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
def request_account_deletion(user, *, reason="", password=""):
    from notifications.models import Notification
    from notifications.services import notify_many
    from .models import AccountDeletionRequest

    if not user or not getattr(user, "is_authenticated", True):
        raise PermissionDenied("authentication required")
    target = get_user_model().objects.select_for_update().get(pk=user.pk)
    if not target.is_active:
        raise ValidationError(_("هذا الحساب غير نشط."))
    if not target.check_password(password or ""):
        raise ValidationError({"password": _("كلمة المرور غير صحيحة.")})
    if AccountDeletionRequest.objects.filter(
        user=target, status=AccountDeletionRequest.Status.PENDING
    ).exists():
        raise ValidationError(_("لديك طلب حذف حساب قيد المراجعة بالفعل."))

    reason_text = (reason or "").strip()[:500]
    req = AccountDeletionRequest.objects.create(
        user=target,
        user_phone=target.phone,
        reason=reason_text,
    )
    staff_users = list(
        get_user_model().objects.filter(
            Q(is_staff=True) | Q(is_superuser=True), is_active=True
        ).distinct()
    )
    if staff_users:
        notify_many(
            users=staff_users,
            kind=Notification.Kind.SYSTEM,
            title=str(_("طلب حذف حساب من المستخدم")),
            body=f"{target.name} ({target.phone}) — {reason_text or str(_('بدون سبب مذكور'))}",
            url=reverse("dashboard:user_detail", args=[target.pk]),
        )
    return req


@transaction.atomic
def cancel_account_deletion_request(user):
    from .models import AccountDeletionRequest

    get_user_model().objects.select_for_update().get(pk=user.pk)
    pending = AccountDeletionRequest.objects.select_for_update().filter(
        user=user, status=AccountDeletionRequest.Status.PENDING
    ).first()
    if not pending:
        raise ValidationError(_("لا يوجد طلب حذف حساب قيد المراجعة."))
    pending.status = AccountDeletionRequest.Status.CANCELLED
    pending.processed_at = timezone.now()
    pending.save(update_fields=["status", "processed_at"])
    return pending


@transaction.atomic
def admin_reject_deletion_request(*, admin, req, note):
    from notifications.models import Notification
    from notifications.services import notify_user
    from .models import AccountDeletionRequest

    ensure_staff_user(admin)
    locked = AccountDeletionRequest.objects.select_for_update().get(pk=req.pk)
    if locked.status != AccountDeletionRequest.Status.PENDING:
        raise ValidationError(_("هذا الطلب تمت معالجته مسبقاً."))
    note_text = _clean_reason(note, _("ملاحظة الرفض مطلوبة لتوضيح السبب للمستخدم."))
    locked.status = AccountDeletionRequest.Status.REJECTED
    locked.processed_at = timezone.now()
    locked.processed_by = admin
    locked.admin_note = note_text
    locked.save(update_fields=["status", "processed_at", "processed_by", "admin_note"])
    if locked.user_id:
        notify_user(
            user=locked.user,
            kind=Notification.Kind.SYSTEM,
            title=str(_("بشأن طلب حذف حسابك")),
            body=note_text,
            url=reverse("accounts:privacy_center"),
        )
    return locked


@transaction.atomic
def complete_deletion_request(*, admin, req, note=""):
    from .models import AccountDeletionRequest

    ensure_staff_user(admin)
    locked = AccountDeletionRequest.objects.select_for_update().get(pk=req.pk)
    if locked.status != AccountDeletionRequest.Status.PENDING:
        raise ValidationError(_("هذا الطلب تمت معالجته مسبقاً."))
    target_user = locked.user
    reason_text = (note or "").strip() or locked.reason or str(_("حذف بناءً على طلب المستخدم"))
    outcome = "already_removed"
    if target_user is not None:
        outcome = delete_user_account(
            admin=admin,
            user=target_user,
            reason=reason_text,
        )
    AccountDeletionRequest.objects.filter(pk=locked.pk).update(
        status=AccountDeletionRequest.Status.COMPLETED,
        processed_at=timezone.now(),
        processed_by=admin,
        admin_note=reason_text[:500],
    )
    return outcome


def export_user_data(user):
    from profiles.models import ProviderProfile

    exported = {
        "exported_at": timezone.now().isoformat(),
        "privacy_notice": str(_("نسخة من بياناتك الشخصية المحفوظة لدى خدمتي وفق القانون الموريتاني 2017-020.")),
        "account": {
            "phone": user.phone,
            "name": user.name,
            "language": user.language,
            "mode": user.mode,
            "date_joined": user.date_joined.isoformat() if user.date_joined else None,
            "consent_at": user.consent_at.isoformat() if user.consent_at else None,
            "is_active": user.is_active,
            "is_suspended": is_user_suspended(user),
            "suspension_reason": user.suspension_reason if is_user_suspended(user) else "",
        },
        "provider_profile": None,
        "requests": [],
        "offers": [],
        "reviews_written": [],
        "favorites": [],
        "deletion_requests": [],
    }
    profile = ProviderProfile.objects.filter(user=user).first()
    if profile:
        exported["provider_profile"] = {
            "bio": profile.bio,
            "experience_years": profile.experience_years,
            "city": profile.city.name if profile.city_id else None,
            "moughataa": profile.moughataa.name if profile.moughataa_id else None,
            "service_area": profile.service_area,
            "payment_number": profile.payment_number,
            "hourly_rate": str(profile.hourly_rate) if profile.hourly_rate is not None else None,
            "daily_rate": str(profile.daily_rate) if profile.daily_rate is not None else None,
            "starting_price": str(profile.starting_price) if profile.starting_price is not None else None,
            "availability": profile.availability,
            "verification_status": profile.verification_status,
            "professions": [p.name for p in profile.professions.all()],
        }

    from profiles.models import Favorite
    from requests_offers.models import Offer, Request
    from reviews.models import Review
    from .models import AccountDeletionRequest

    exported["requests"] = [
        {
            "title": r.title,
            "description": r.description,
            "status": r.status,
            "budget": str(r.budget) if r.budget is not None else None,
            "city": r.city.name if r.city_id else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in Request.objects.filter(client=user).select_related("city").order_by("-created_at")[:500]
    ]
    exported["offers"] = [
        {
            "request_title": o.request.title,
            "price": str(o.price),
            "status": o.status,
            "message": o.message,
            "created_at": o.created_at.isoformat() if o.created_at else None,
        }
        for o in Offer.objects.filter(provider__user=user).select_related("request").order_by("-created_at")[:500]
    ]
    exported["reviews_written"] = [
        {
            "rating": rev.rating,
            "comment": rev.comment,
            "created_at": rev.created_at.isoformat() if rev.created_at else None,
        }
        for rev in Review.objects.filter(author=user).order_by("-created_at")[:500]
    ]
    exported["favorites"] = [
        f.provider.user.name
        for f in Favorite.objects.filter(user=user).select_related("provider__user")[:500]
    ]
    exported["deletion_requests"] = [
        {
            "status": d.status,
            "reason": d.reason,
            "requested_at": d.requested_at.isoformat() if d.requested_at else None,
            "processed_at": d.processed_at.isoformat() if d.processed_at else None,
            "admin_note": d.admin_note,
        }
        for d in AccountDeletionRequest.objects.filter(user=user).order_by("-requested_at")[:50]
    ]
    return exported


@transaction.atomic
def delete_user_account(*, admin, user, reason, report=None):
    from .models import AccountDeletionRequest, ModerationAction
    from profiles.models import ProviderProfile as ProfileModel

    User = get_user_model()
    target = User.objects.select_for_update().get(pk=user.pk)
    ensure_can_moderate_user(admin, target)
    reason_text = _clean_reason(reason, _("سبب حذف الحساب مطلوب."))

    AccountDeletionRequest.objects.filter(
        user=target, status=AccountDeletionRequest.Status.PENDING
    ).update(
        status=AccountDeletionRequest.Status.COMPLETED,
        processed_at=timezone.now(),
        processed_by=admin,
        admin_note=reason_text,
    )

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
