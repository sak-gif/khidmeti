from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.models import User
from catalog.models import Profession
from notifications.models import Notification
from notifications.services import notify_many, notify_user
from profiles.models import ProviderProfile
from .models import Mission, MissionStatusHistory, Offer, Request, RequestImage


REQUEST_EXPIRY_DAYS = 30


def _ensure_client(user):
    if not user.is_authenticated:
        raise PermissionDenied("auth required")


def create_request(*, client, data, files=None):
    _ensure_client(client)
    if not data.get("title") or not data.get("description") or not data.get("profession"):
        raise ValidationError(_("يرجى تعبئة الحقول المطلوبة."))
    profession = data["profession"]
    if not isinstance(profession, Profession):
        profession = Profession.objects.get(pk=profession)
    target_provider = data.get("target_provider") or None
    if target_provider and not isinstance(target_provider, ProviderProfile):
        target_provider = ProviderProfile.objects.get(pk=target_provider)

    req = Request.objects.create(
        client=client,
        profession=profession,
        title=data["title"].strip(),
        description=data["description"].strip(),
        city=data.get("city") or None,
        moughataa=data.get("moughataa") or None,
        neighborhood=data.get("neighborhood") or None,
        location_text=(data.get("location_text") or "").strip(),
        is_remote=bool(data.get("is_remote")),
        preferred_date=data.get("preferred_date") or None,
        budget=data.get("budget") or None,
        target_provider=target_provider,
        expires_at=timezone.now() + timedelta(days=REQUEST_EXPIRY_DAYS),
    )

    for f in (files or []):
        RequestImage.objects.create(request=req, image=f)

    providers = ProviderProfile.objects.filter(professions=profession, user__is_active=True).exclude(user=client)
    if req.city_id:
        providers = providers.filter(city_id=req.city_id)
    if target_provider:
        providers = providers.filter(pk=target_provider.pk)
    users = list(User.objects.filter(id__in=providers.values_list("user_id", flat=True)))
    notify_many(users=users, kind=Notification.Kind.SYSTEM, title=str(_("طلب جديد في مجالك")), body=req.title, url=f"/requests/{req.pk}/")
    return req


def expire_old_requests():
    now = timezone.now()
    qs = Request.objects.filter(status=Request.Status.OPEN, expires_at__lt=now)
    return qs.update(status=Request.Status.EXPIRED, updated_at=now)


def get_provider_profile(user):
    return ProviderProfile.objects.filter(user=user).first()


def can_provider_offer(user, req):
    profile = get_provider_profile(user)
    if not profile:
        return False, _("يجب أن يكون لديك ملف مزوّد خدمة.")
    if profile.verification_status != ProviderProfile.VerificationStatus.VERIFIED:
        return False, _("لا يمكن إرسال العروض قبل توثيق الحساب.")
    if req.client_id == user.id:
        return False, _("لا يمكنك الرد على طلبك.")
    if req.status != Request.Status.OPEN:
        return False, _("هذا الطلب غير مفتوح.")
    if req.target_provider_id and req.target_provider_id != profile.id:
        return False, _("هذا الطلب موجه لمزوّد آخر.")
    return True, None


def create_offer(*, user, req, price, duration_days=None, message=""):
    ok, err = can_provider_offer(user, req)
    if not ok:
        raise ValidationError(err)
    profile = get_provider_profile(user)
    if Offer.objects.filter(request=req, provider=profile).exists():
        raise ValidationError(_("لقد أرسلت عرضاً لهذا الطلب بالفعل."))
    offer = Offer.objects.create(
        request=req,
        provider=profile,
        price=price,
        duration_days=duration_days or None,
        message=(message or "").strip(),
    )
    notify_user(user=req.client, kind=Notification.Kind.NEW_OFFER, title=str(_("عرض جديد على طلبك")), body=req.title, url=f"/requests/{req.pk}/")
    return offer


def edit_offer(*, user, offer, price, duration_days=None, message=""):
    profile = get_provider_profile(user)
    if not profile or offer.provider_id != profile.id:
        raise PermissionDenied("not owner")
    if offer.status != Offer.Status.PENDING:
        raise ValidationError(_("لا يمكن تعديل هذا العرض."))
    if offer.request.status != Request.Status.OPEN:
        raise ValidationError(_("الطلب لم يعد مفتوحاً."))
    offer.price = price
    offer.duration_days = duration_days or None
    offer.message = (message or "").strip()
    offer.save(update_fields=["price", "duration_days", "message", "updated_at"])
    return offer


@transaction.atomic
def accept_offer(*, client, offer):
    req = Request.objects.select_for_update().get(pk=offer.request_id)
    if req.client_id != client.id:
        raise PermissionDenied("not owner")
    if req.status != Request.Status.OPEN:
        raise ValidationError(_("الطلب غير متاح."))
    if offer.status != Offer.Status.PENDING:
        raise ValidationError(_("العرض غير متاح."))

    offer.status = Offer.Status.ACCEPTED
    offer.save(update_fields=["status", "updated_at"])
    Offer.objects.filter(request=req).exclude(pk=offer.pk).update(status=Offer.Status.CLOSED, updated_at=timezone.now())
    req.status = Request.Status.ASSIGNED
    req.save(update_fields=["status", "updated_at"])

    mission = Mission.objects.create(
        request=req,
        offer=offer,
        client=req.client,
        provider=offer.provider,
        agreed_price=offer.price,
        status=Mission.Status.ASSIGNED,
    )
    MissionStatusHistory.objects.create(mission=mission, from_status="", to_status=mission.status, changed_by=client, note="")
    notify_user(user=offer.provider.user, kind=Notification.Kind.OFFER_ACCEPTED, title=str(_("تم قبول عرضك")), body=req.title, url=f"/requests/missions/{mission.pk}/")
    return mission


def cancel_request(*, client, req, reason=""):
    if req.client_id != client.id:
        raise PermissionDenied("not owner")
    if req.status != Request.Status.OPEN:
        raise ValidationError(_("لا يمكن إلغاء هذا الطلب."))
    req.status = Request.Status.CANCELLED
    req.save(update_fields=["status", "updated_at"])
    return req


def cancel_mission(*, user, mission, reason=""):
    if user.id not in (mission.client_id, mission.provider.user_id):
        raise PermissionDenied("not participant")
    if mission.status != Mission.Status.ASSIGNED:
        raise ValidationError(_("لا يمكن الإلغاء بعد بدء التنفيذ. استخدم نزاعاً."))
    mission.status = Mission.Status.CANCELLED
    mission.cancelled_at = timezone.now()
    mission.cancellation_reason = (reason or "").strip()
    mission.save(update_fields=["status", "cancelled_at", "cancellation_reason", "updated_at"])
    MissionStatusHistory.objects.create(mission=mission, from_status=Mission.Status.ASSIGNED, to_status=Mission.Status.CANCELLED, changed_by=user, note=mission.cancellation_reason)
    mission.request.status = Request.Status.CANCELLED
    mission.request.save(update_fields=["status", "updated_at"])
    return mission


def start_mission(*, user, mission):
    if user.id != mission.provider.user_id:
        raise PermissionDenied("not provider")
    if mission.status != Mission.Status.ASSIGNED:
        raise ValidationError(_("لا يمكن بدء هذه المهمة."))
    from_status = mission.status
    mission.status = Mission.Status.IN_PROGRESS
    mission.started_at = timezone.now()
    mission.save(update_fields=["status", "started_at", "updated_at"])
    MissionStatusHistory.objects.create(mission=mission, from_status=from_status, to_status=mission.status, changed_by=user)
    return mission


def mark_done(*, user, mission):
    if user.id != mission.provider.user_id:
        raise PermissionDenied("not provider")
    if mission.status not in (Mission.Status.IN_PROGRESS, Mission.Status.ASSIGNED):
        raise ValidationError(_("لا يمكن تأكيد الإتمام الآن."))
    from_status = mission.status
    mission.status = Mission.Status.AWAITING_CONFIRMATION
    mission.completed_at = timezone.now()
    mission.save(update_fields=["status", "completed_at", "updated_at"])
    MissionStatusHistory.objects.create(mission=mission, from_status=from_status, to_status=mission.status, changed_by=user)
    notify_user(user=mission.client, kind=Notification.Kind.MISSION_STATUS, title=str(_("تم إنهاء المهمة بانتظار تأكيدك")), body=mission.request.title, url=f"/requests/missions/{mission.pk}/")
    return mission


def confirm_completion(*, user, mission):
    if user.id != mission.client_id:
        raise PermissionDenied("not client")
    if mission.status != Mission.Status.AWAITING_CONFIRMATION:
        raise ValidationError(_("لا يمكن التأكيد الآن."))
    from_status = mission.status
    mission.status = Mission.Status.AWAITING_PAYMENT
    mission.save(update_fields=["status", "updated_at"])
    MissionStatusHistory.objects.create(mission=mission, from_status=from_status, to_status=mission.status, changed_by=user)
    notify_user(user=mission.provider.user, kind=Notification.Kind.MISSION_STATUS, title=str(_("تم تأكيد الإتمام، بانتظار الدفع")), body=mission.request.title, url=f"/requests/missions/{mission.pk}/")
    return mission


def dispute_mission(*, user, mission, reason=""):
    if user.id not in (mission.client_id, mission.provider.user_id):
        raise PermissionDenied("not participant")
    if mission.status in (Mission.Status.CANCELLED, Mission.Status.RATED, Mission.Status.DISPUTED):
        raise ValidationError(_("لا يمكن فتح نزاع لهذه الحالة."))
    from_status = mission.status
    mission.status = Mission.Status.DISPUTED
    mission.save(update_fields=["status", "updated_at"])
    MissionStatusHistory.objects.create(mission=mission, from_status=from_status, to_status=mission.status, changed_by=user, note=(reason or "").strip())
    return mission
