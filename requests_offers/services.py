from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.models import User
from catalog.models import Profession
from notifications.models import Notification
from notifications.services import notify_many, notify_user
from profiles.models import ProviderProfile
from .models import Mission, MissionStatusHistory, Offer, Payment, Request, RequestImage


REQUEST_EXPIRY_DAYS = 30
CLIENT_CONFIRM_HOURS = 72
CLIENT_PAY_HOURS = 24
PROVIDER_RECEIVE_HOURS = 24
BANKING_METHODS = (
    Payment.Method.BANKILY,
    Payment.Method.MASRVI,
    Payment.Method.SEDAD,
    Payment.Method.CLICK,
    Payment.Method.OTHER_APP,
)


def _ensure_client(user):
    if not user.is_authenticated:
        raise PermissionDenied("auth required")


@transaction.atomic
def create_request(*, client, data, files=None):
    from khidmeti.images import MAX_REQUEST_IMAGES, prepare_raster_upload

    _ensure_client(client)
    if not data.get("title") or not data.get("description") or not data.get("profession"):
        raise ValidationError(_("يرجى تعبئة الحقول المطلوبة."))
    file_list = list(files or [])
    if len(file_list) > MAX_REQUEST_IMAGES:
        raise ValidationError(_("الحد الأقصى %(count)d صور لكل طلب.") % {"count": MAX_REQUEST_IMAGES})
    prepared_files = [
        prepare_raster_upload(f, max_side=1600, quality=82) for f in file_list
    ]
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

    for f in prepared_files:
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
    from accounts.services import is_user_suspended

    if is_user_suspended(user):
        return False, _("حسابك معلّق ولا يمكنه إرسال العروض.")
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


@transaction.atomic
def cancel_mission(*, user, mission, reason=""):
    locked = _lock_mission(mission.pk)
    if user.id not in (locked.client_id, locked.provider.user_id):
        raise PermissionDenied("not participant")
    if locked.status != Mission.Status.ASSIGNED:
        raise ValidationError(_("لا يمكن الإلغاء بعد بدء التنفيذ. استخدم نزاعاً."))
    reason_text = (reason or "").strip()
    if not reason_text:
        raise ValidationError(_("سبب الإلغاء مطلوب."))
    reason_text = reason_text[:500]
    now = timezone.now()
    locked.status = Mission.Status.CANCELLED
    locked.cancelled_at = now
    locked.cancellation_reason = reason_text
    locked.save(update_fields=["status", "cancelled_at", "cancellation_reason", "updated_at"])
    MissionStatusHistory.objects.create(mission=locked, from_status=Mission.Status.ASSIGNED, to_status=Mission.Status.CANCELLED, changed_by=user, note=reason_text)
    Request.objects.filter(pk=locked.request_id).update(status=Request.Status.CANCELLED, updated_at=now)
    mission.status = locked.status
    mission.cancelled_at = now
    mission.cancellation_reason = reason_text
    return mission


@transaction.atomic
def start_mission(*, user, mission):
    locked = _lock_mission(mission.pk)
    if user.id != locked.provider.user_id:
        raise PermissionDenied("not provider")
    if locked.status != Mission.Status.ASSIGNED:
        raise ValidationError(_("لا يمكن بدء هذه المهمة."))
    now = timezone.now()
    locked.status = Mission.Status.IN_PROGRESS
    locked.started_at = now
    locked.save(update_fields=["status", "started_at", "updated_at"])
    MissionStatusHistory.objects.create(mission=locked, from_status=Mission.Status.ASSIGNED, to_status=Mission.Status.IN_PROGRESS, changed_by=user)
    mission.status = locked.status
    mission.started_at = now
    return mission


def _lock_mission(pk):
    return Mission.objects.select_for_update().select_related(
        "request", "client", "provider__user"
    ).get(pk=pk)


def _save_mission_status(mission, to_status, *, user=None, note=""):
    from_status = mission.status
    mission.status = to_status
    mission.save()
    MissionStatusHistory.objects.create(
        mission=mission, from_status=from_status, to_status=to_status,
        changed_by=user, note=(note or "").strip(),
    )


def get_provider_payment_number(mission):
    profile_number = (mission.provider.payment_number or "").strip()
    return profile_number or mission.provider.user.phone


def _open_dispute_locked(mission, payment, *, user=None, reason=""):
    note = (reason or "").strip() or str(_("خلاف بين الطرفين"))
    mission.dispute_reason = note
    mission.dispute_opened_at = timezone.now()
    mission.dispute_resolved_at = None
    mission.dispute_resolved_by = None
    mission.dispute_resolution = ""
    _save_mission_status(mission, Mission.Status.DISPUTED, user=user, note=note)
    if payment and payment.status != Payment.Status.CONFIRMED and payment.status != Payment.Status.DISPUTED:
        payment.status = Payment.Status.DISPUTED
        payment.save(update_fields=["status", "updated_at"])
    url = f"/requests/missions/{mission.pk}/"
    for target in {mission.client, mission.provider.user}:
        notify_user(user=target, kind=Notification.Kind.MISSION_STATUS, title=str(_("فتح نزاع على المهمة")), body=f"{mission.request.title} — {note}", url=url)
    staff_qs = User.objects.filter(is_staff=True, is_active=True)
    if user is not None:
        staff_qs = staff_qs.exclude(pk=user.pk)
    notify_many(
        users=list(staff_qs),
        kind=Notification.Kind.SYSTEM,
        title=str(_("نزاع جديد يحتاج مراجعة")),
        body=f"{mission.request.title} — {note}",
        url=f"/dashboard/disputes/{mission.pk}/",
    )


def resolve_dispute(*, admin, mission, outcome, note):
    from accounts.services import ensure_staff_user

    ensure_staff_user(admin)
    if outcome not in Mission.DisputeResolution.values:
        raise ValidationError(_("قرار حل النزاع غير صالح."))
    note_text = (note or "").strip()
    if not note_text:
        raise ValidationError(_("ملاحظة الحل مطلوبة."))
    if len(note_text) > 1000:
        raise ValidationError(_("ملاحظة الحل طويلة جداً (الحد الأقصى 1000 حرف)."))

    with transaction.atomic():
        locked = _lock_mission(mission.pk)
        if locked.status != Mission.Status.DISPUTED:
            raise ValidationError(_("لا يوجد نزاع مفتوح لهذه المهمة."))
        now = timezone.now()
        payment = Payment.objects.select_for_update().filter(mission=locked).first()

        locked.dispute_resolved_at = now
        locked.dispute_resolved_by = admin
        locked.dispute_resolution = outcome

        if outcome == Mission.DisputeResolution.CONFIRM_PAYMENT:
            if payment:
                payment.status = Payment.Status.CONFIRMED
                if not payment.client_confirmed_at:
                    payment.client_confirmed_at = now
                payment.provider_confirmed_at = now
                payment.client_deadline = None
                payment.provider_deadline = None
                payment.save(update_fields=[
                    "status", "client_confirmed_at", "provider_confirmed_at",
                    "client_deadline", "provider_deadline", "updated_at",
                ])
            if not locked.completed_at:
                locked.completed_at = now
            _save_mission_status(locked, Mission.Status.COMPLETED, user=admin, note=note_text)
            notify_title = str(_("تم حل النزاع وتأكيد اكتمال المهمة"))
        else:
            if payment and payment.status != Payment.Status.CONFIRMED:
                payment.status = Payment.Status.CANCELLED
                payment.client_deadline = None
                payment.provider_deadline = None
                payment.save(update_fields=[
                    "status", "client_deadline", "provider_deadline", "updated_at",
                ])
            locked.cancelled_at = now
            locked.cancellation_reason = note_text
            _save_mission_status(locked, Mission.Status.CANCELLED, user=admin, note=note_text)
            locked.request.status = Request.Status.CANCELLED
            locked.request.save(update_fields=["status", "updated_at"])
            notify_title = str(_("تم حل النزاع بإلغاء المهمة"))

        for participant in (locked.client, locked.provider.user):
            notify_user(
                user=participant,
                kind=Notification.Kind.MISSION_STATUS,
                title=notify_title,
                body=f"{locked.request.title} — {note_text}",
                url=f"/requests/missions/{locked.pk}/",
            )

    locked.refresh_from_db()
    return locked


def admin_cancel_request(*, admin, req, reason):
    from accounts.services import ensure_staff_user

    ensure_staff_user(admin)
    reason_text = (reason or "").strip()
    if not reason_text:
        raise ValidationError(_("سبب الإلغاء مطلوب."))
    with transaction.atomic():
        locked = Request.objects.select_for_update().get(pk=req.pk)
        if locked.status != Request.Status.OPEN:
            raise ValidationError(_("لا يمكن إلغاء هذا الطلب."))
        now = timezone.now()
        locked.status = Request.Status.CANCELLED
        locked.save(update_fields=["status", "updated_at"])
        Offer.objects.filter(request=locked, status=Offer.Status.PENDING).update(
            status=Offer.Status.CLOSED, updated_at=now
        )
        notify_user(
            user=locked.client,
            kind=Notification.Kind.SYSTEM,
            title=str(_("أُلغي طلبك من طرف الإدارة")),
            body=f"{locked.title} — {reason_text}",
            url=f"/requests/{locked.pk}/",
        )
    return locked


def mark_done(*, user, mission):
    now = timezone.now()
    with transaction.atomic():
        locked = _lock_mission(mission.pk)
        if user.id != locked.provider.user_id:
            raise PermissionDenied("not provider")
        if locked.status not in (Mission.Status.IN_PROGRESS, Mission.Status.ASSIGNED):
            raise ValidationError(_("لا يمكن تأكيد الإتمام الآن."))
        locked.completed_at = now
        locked.save(update_fields=["completed_at", "updated_at"])
        _save_mission_status(locked, Mission.Status.AWAITING_CONFIRMATION, user=user)

        payment, _created = Payment.objects.select_for_update().get_or_create(
            mission=locked,
            defaults={"amount": locked.agreed_price},
        )
        payment.amount = locked.agreed_price
        payment.status = Payment.Status.PENDING_CLIENT
        payment.payment_number = payment.payment_number or get_provider_payment_number(locked)
        payment.client_deadline = now + timedelta(hours=CLIENT_CONFIRM_HOURS)
        payment.save(update_fields=["amount", "status", "payment_number", "client_deadline", "updated_at"])

    notify_user(
        user=locked.client, kind=Notification.Kind.MISSION_STATUS,
        title=str(_("أنهى المزوّد العمل — لديك 72 ساعة للتأكيد")),
        body=locked.request.title, url=f"/requests/missions/{locked.pk}/",
    )
    mission.refresh_from_db()
    return mission


def confirm_completion(*, user, mission):
    now = timezone.now()
    expired = False
    with transaction.atomic():
        locked = _lock_mission(mission.pk)
        if user.id != locked.client_id:
            raise PermissionDenied("not client")
        if locked.status != Mission.Status.AWAITING_CONFIRMATION:
            raise ValidationError(_("لا يمكن التأكيد الآن."))
        payment, _created = Payment.objects.select_for_update().get_or_create(
            mission=locked,
            defaults={
                "amount": locked.agreed_price,
                "client_deadline": (locked.completed_at or now) + timedelta(hours=CLIENT_CONFIRM_HOURS),
            },
        )
        if payment.client_deadline and now > payment.client_deadline:
            _open_dispute_locked(locked, payment, user=user, reason=_("انتهت مهلة 72 ساعة دون تأكيد إتمام العمل"))
            expired = True
        else:
            payment.client_deadline = now + timedelta(hours=CLIENT_PAY_HOURS)
            payment.amount = locked.agreed_price
            payment.payment_number = payment.payment_number or get_provider_payment_number(locked)
            payment.save(update_fields=["client_deadline", "amount", "payment_number", "updated_at"])
            _save_mission_status(locked, Mission.Status.AWAITING_PAYMENT, user=user)

    if expired:
        raise ValidationError(_("انتهت مهلة الـ72 ساعة للتأكيد؛ تم فتح نزاع."))

    notify_user(
        user=locked.provider.user, kind=Notification.Kind.MISSION_STATUS,
        title=str(_("أكّد الزبون إتمام العمل — بانتظار الدفع خلال 24 ساعة")),
        body=locked.request.title, url=f"/requests/missions/{locked.pk}/",
    )
    mission.refresh_from_db()
    return mission


def client_mark_paid(*, user, mission, method, transaction_reference="", proof_image=None):
    now = timezone.now()
    if method not in Payment.Method.values:
        raise ValidationError(_("طريقة الدفع غير صالحة."))

    expired = False
    with transaction.atomic():
        locked = _lock_mission(mission.pk)
        if user.id != locked.client_id:
            raise PermissionDenied("not client")
        payment = Payment.objects.select_for_update().filter(mission=locked).first()
        if locked.status != Mission.Status.AWAITING_PAYMENT or not payment or payment.status != Payment.Status.PENDING_CLIENT:
            raise ValidationError(_("لا يمكن تأكيد الدفع في هذه المرحلة."))

        if payment.client_deadline and now > payment.client_deadline:
            _open_dispute_locked(locked, payment, user=user, reason=_("انتهت مهلة 24 ساعة لإرسال الدفع"))
            expired = True
        else:
            reference = (transaction_reference or "").strip()
            ref_max = Payment._meta.get_field("transaction_reference").max_length or 255
            reference = reference[:ref_max]
            if method != Payment.Method.CASH:
                if not reference or not proof_image:
                    raise ValidationError(_("لتطبيقات الدفع يجب إدخال رقم العملية وإرفاق صورة إثبات الدفع."))
                from khidmeti.images import prepare_raster_upload

                prepared_proof = prepare_raster_upload(proof_image, max_side=2000, quality=85)
                payment.method = method
                payment.transaction_reference = reference
                payment.proof_image = prepared_proof
            else:
                payment.method = Payment.Method.CASH
                payment.transaction_reference = ""

            payment.amount = locked.agreed_price
            payment.payment_number = payment.payment_number or get_provider_payment_number(locked)
            payment.client_confirmed_at = now
            payment.provider_deadline = now + timedelta(hours=PROVIDER_RECEIVE_HOURS)
            payment.status = Payment.Status.PENDING_PROVIDER
            payment.save()

            method_label = dict(Payment.Method.choices)[method]
            MissionStatusHistory.objects.create(
                mission=locked, from_status=locked.status, to_status=locked.status,
                changed_by=user, note=f"{_('أكّد الزبون الدفع')}: {method_label}",
            )

    if expired:
        raise ValidationError(_("انتهت مهلة 24 ساعة للدفع؛ تم فتح نزاع."))

    notify_user(
        user=locked.provider.user, kind=Notification.Kind.MISSION_STATUS,
        title=str(_("أكّد الزبون أنه دفع — تحقّق من حسابك خلال 24 ساعة")),
        body=locked.request.title, url=f"/requests/missions/{locked.pk}/",
    )
    mission.refresh_from_db()
    return payment


def provider_confirm_payment(*, user, mission):
    now = timezone.now()
    expired = False
    with transaction.atomic():
        locked = _lock_mission(mission.pk)
        if user.id != locked.provider.user_id:
            raise PermissionDenied("not provider")
        payment = Payment.objects.select_for_update().filter(mission=locked).first()
        if locked.status != Mission.Status.AWAITING_PAYMENT or not payment or payment.status != Payment.Status.PENDING_PROVIDER:
            raise ValidationError(_("لا يمكن تأكيد استلام المبلغ قبل أن يؤكد الزبون الدفع."))

        if payment.provider_deadline and now > payment.provider_deadline:
            _open_dispute_locked(locked, payment, user=user, reason=_("انتهت مهلة 24 ساعة لتأكيد استلام المبلغ"))
            expired = True
        else:
            payment.status = Payment.Status.CONFIRMED
            payment.provider_confirmed_at = now
            payment.save(update_fields=["status", "provider_confirmed_at", "updated_at"])
            _save_mission_status(locked, Mission.Status.COMPLETED, user=user, note=_("تأكيد استلام المبلغ من المزوّد"))

    if expired:
        raise ValidationError(_("انتهت مهلة 24 ساعة لتأكيد الاستلام؛ تم فتح نزاع."))

    notify_user(
        user=locked.client, kind=Notification.Kind.MISSION_STATUS,
        title=str(_("أكّد المزوّد استلام المبلغ — اكتملت المهمة")),
        body=locked.request.title, url=f"/requests/missions/{locked.pk}/",
    )
    mission.refresh_from_db()
    return payment


def process_payment_timeouts(*, now=None):
    now = now or timezone.now()
    candidates = Payment.objects.filter(
        Q(status=Payment.Status.PENDING_CLIENT, client_deadline__lt=now, mission__status__in=[Mission.Status.AWAITING_CONFIRMATION, Mission.Status.AWAITING_PAYMENT])
        | Q(status=Payment.Status.PENDING_PROVIDER, provider_deadline__lt=now, mission__status=Mission.Status.AWAITING_PAYMENT)
    ).values_list("pk", flat=True)

    processed = 0
    for pk in list(candidates):
        with transaction.atomic():
            payment = Payment.objects.select_for_update().select_related("mission").filter(pk=pk).first()
            if not payment or payment.status == Payment.Status.CONFIRMED or payment.status == Payment.Status.DISPUTED:
                continue
            locked = _lock_mission(payment.mission_id)
            current = Payment.objects.select_for_update().get(pk=pk)
            if current.status == Payment.Status.PENDING_CLIENT and current.client_deadline and current.client_deadline < now and locked.status in (Mission.Status.AWAITING_CONFIRMATION, Mission.Status.AWAITING_PAYMENT):
                _open_dispute_locked(locked, current, user=None, reason=_("انتهت مهلة الزبون دون تأكيد إتمام العمل أو الدفع"))
                processed += 1
            elif current.status == Payment.Status.PENDING_PROVIDER and current.provider_deadline and current.provider_deadline < now and locked.status == Mission.Status.AWAITING_PAYMENT:
                _open_dispute_locked(locked, current, user=None, reason=_("انتهت مهلة المزوّد (24 ساعة) دون تأكيد استلام المبلغ"))
                processed += 1
    return processed


@transaction.atomic
def dispute_mission(*, user, mission, reason=""):
    locked = _lock_mission(mission.pk)
    if user.id not in (locked.client_id, locked.provider.user_id):
        raise PermissionDenied("not participant")
    if locked.status not in (
        Mission.Status.IN_PROGRESS,
        Mission.Status.AWAITING_CONFIRMATION,
        Mission.Status.AWAITING_PAYMENT,
        Mission.Status.COMPLETED,
    ):
        raise ValidationError(_("لا يمكن فتح نزاع لهذه الحالة."))
    reason_text = (reason or "").strip()
    if not reason_text:
        raise ValidationError(_("سبب النزاع مطلوب."))
    if len(reason_text) > 500:
        raise ValidationError(_("سبب النزاع طويل جداً (الحد الأقصى 500 حرف)."))
    payment = Payment.objects.select_for_update().filter(mission=locked).first()
    _open_dispute_locked(locked, payment, user=user, reason=reason_text)
    mission.refresh_from_db()
    return mission


def get_payment_context(user, mission, *, now=None):
    now = now or timezone.now()
    try:
        payment = mission.payment
    except Payment.DoesNotExist:
        payment = None

    is_client = bool(getattr(user, "is_authenticated", False) and user.id == mission.client_id)
    is_provider = bool(getattr(user, "is_authenticated", False) and user.id == mission.provider.user_id)

    can_confirm_work = is_client and mission.status == Mission.Status.AWAITING_CONFIRMATION
    can_pay = (
        is_client
        and mission.status == Mission.Status.AWAITING_PAYMENT
        and payment is not None
        and payment.status == Payment.Status.PENDING_CLIENT
    )
    can_receive = (
        is_provider
        and mission.status == Mission.Status.AWAITING_PAYMENT
        and payment is not None
        and payment.status == Payment.Status.PENDING_PROVIDER
    )

    active_deadline = None
    if mission.status == Mission.Status.AWAITING_CONFIRMATION and payment:
        active_deadline = payment.client_deadline
    elif mission.status == Mission.Status.AWAITING_PAYMENT and payment:
        if payment.status == Payment.Status.PENDING_CLIENT:
            active_deadline = payment.client_deadline
        elif payment.status == Payment.Status.PENDING_PROVIDER:
            active_deadline = payment.provider_deadline

    remaining_seconds = 0
    if active_deadline:
        remaining_seconds = max(0, int((active_deadline - now).total_seconds()))

    show_payment_details = (is_client or is_provider) and payment is not None and mission.status in (
        Mission.Status.AWAITING_PAYMENT,
        Mission.Status.COMPLETED,
        Mission.Status.RATED,
        Mission.Status.DISPUTED,
    )

    return {
        "payment": payment,
        "is_client": is_client,
        "is_provider": is_provider,
        "is_participant": is_client or is_provider,
        "can_confirm_work": can_confirm_work,
        "can_pay": can_pay,
        "can_receive": can_receive,
        "active_deadline": active_deadline,
        "remaining_seconds": remaining_seconds,
        "payment_number": (payment.payment_number if payment and payment.payment_number else get_provider_payment_number(mission)),
        "show_payment_details": show_payment_details,
        "methods": Payment.Method.choices,
        "banking_methods": list(BANKING_METHODS),
    }


def user_can_view_payment_proof(user, path):
    from accounts.services import is_user_suspended
    from profiles.services import normalize_media_path
    if (
        not user
        or not getattr(user, "is_authenticated", False)
        or not user.is_active
        or is_user_suspended(user)
    ):
        return False
    normalized = normalize_media_path(path)
    if not normalized.startswith("payments/proofs/"):
        return False
    if user.is_staff or user.is_superuser:
        return True
    payment = Payment.objects.filter(proof_image=normalized).select_related("mission").first()
    if not payment:
        return False
    return user.id in (payment.mission.client_id, payment.mission.provider.user_id)
