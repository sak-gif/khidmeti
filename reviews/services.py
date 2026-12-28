from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.models import User
from notifications.models import Notification
from notifications.services import notify_many, notify_user
from requests_offers.models import Mission, MissionStatusHistory, Payment
from .models import Report, Review


def is_mission_completed_and_paid(mission):
    if mission.status not in (Mission.Status.COMPLETED, Mission.Status.RATED):
        return False
    return Payment.objects.filter(
        mission=mission,
        status=Payment.Status.CONFIRMED,
        client_confirmed_at__isnull=False,
        provider_confirmed_at__isnull=False,
    ).exists()


def user_can_review(user, mission):
    if not user or not user.is_authenticated:
        return False, _("سجّل الدخول للتقييم.")
    if user.id not in (mission.client_id, mission.provider.user_id):
        return False, _("فقط طرفا المهمة يمكنهما التقييم.")
    if not is_mission_completed_and_paid(mission):
        return False, _("التقييم متاح فقط بعد اكتمال المهمة وتأكيد الدفع من الطرفين.")
    if Review.objects.filter(mission=mission, author=user).exists():
        return False, _("لقد قيّمت هذه المهمة مسبقاً.")
    return True, None


def _clean_rating(rating):
    if isinstance(rating, bool):
        raise ValidationError(_("التقييم يجب أن يكون رقماً بين 1 و5."))
    try:
        value = int(rating)
    except (TypeError, ValueError):
        raise ValidationError(_("التقييم يجب أن يكون رقماً بين 1 و5."))
    if isinstance(rating, float) and rating != value:
        raise ValidationError(_("التقييم يجب أن يكون رقماً صحيحاً بين 1 و5."))
    if value < 1 or value > 5:
        raise ValidationError(_("التقييم يجب أن يكون بين 1 و5 نجوم."))
    return value


def create_review(*, author, mission, rating, comment=""):
    if not author or not author.is_authenticated:
        raise PermissionDenied("auth required")
    if author.id not in (mission.client_id, mission.provider.user_id):
        raise PermissionDenied("only mission participants can review")
    rating_value = _clean_rating(rating)
    comment_text = (comment or "").strip()
    if len(comment_text) > 2000:
        raise ValidationError(_("التعليق طويل جداً (الحد الأقصى 2000 حرف)."))

    try:
        with transaction.atomic():
            locked = Mission.objects.select_for_update().select_related(
                "provider__user", "client"
            ).get(pk=mission.pk)
            ok, err = user_can_review(author, locked)
            if not ok:
                raise ValidationError(err)

            target_user = (
                locked.provider.user
                if author.id == locked.client_id
                else locked.client
            )
            review = Review.objects.create(
                mission=locked,
                author=author,
                target_user=target_user,
                rating=rating_value,
                comment=comment_text,
            )

            if locked.status == Mission.Status.COMPLETED:
                from_status = locked.status
                locked.status = Mission.Status.RATED
                locked.save(update_fields=["status", "updated_at"])
                MissionStatusHistory.objects.create(
                    mission=locked,
                    from_status=from_status,
                    to_status=Mission.Status.RATED,
                    changed_by=author,
                    note=str(_("إضافة تقييم للمهمة")),
                )
    except IntegrityError:
        raise ValidationError(_("لقد قيّمت هذه المهمة مسبقاً."))

    notify_user(
        user=target_user,
        kind=Notification.Kind.REVIEW_RECEIVED,
        title=str(_("تلقّيت تقييماً جديداً: %(rating)s/5")) % {"rating": rating_value},
        body=comment_text[:140],
        url=reverse("requests_offers:mission_detail", args=[locked.pk]),
    )
    return review


def reply_to_review(*, user, review, reply):
    if not user or not user.is_authenticated:
        raise PermissionDenied("auth required")
    if review.target_user_id != user.id:
        raise PermissionDenied("only review target can reply")
    reply_text = (reply or "").strip()
    if not reply_text:
        raise ValidationError(_("نص الرد مطلوب."))
    if len(reply_text) > 2000:
        raise ValidationError(_("الرد طويل جداً (الحد الأقصى 2000 حرف)."))

    review.reply = reply_text
    review.replied_at = timezone.now()
    review.save(update_fields=["reply", "replied_at", "updated_at"])

    notify_user(
        user=review.author,
        kind=Notification.Kind.REVIEW_RECEIVED,
        title=str(_("ردّ على تقييمك")),
        body=reply_text[:140],
        url=reverse("requests_offers:mission_detail", args=[review.mission_id]),
    )
    return review


def report_review(*, reporter, review, reason, description=""):
    if not reporter or not reporter.is_authenticated:
        raise PermissionDenied("auth required")
    if review.author_id == reporter.id:
        raise ValidationError(_("لا يمكنك الإبلاغ عن تقييمك بنفسك."))
    reason_text = (reason or "").strip()
    description_text = (description or "").strip()
    if not reason_text:
        raise ValidationError(_("سبب البلاغ مطلوب."))
    if len(reason_text) > 200:
        raise ValidationError(_("سبب البلاغ طويل جداً."))
    if len(description_text) > 2000:
        raise ValidationError(_("وصف البلاغ طويل جداً."))

    if Report.objects.filter(
        review=review,
        reporter=reporter,
        status__in=[Report.Status.OPEN, Report.Status.UNDER_REVIEW],
    ).exists():
        raise ValidationError(_("لقد أبلغت عن هذا التقييم بالفعل وهو قيد المراجعة."))

    report = Report.objects.create(
        reporter=reporter,
        reported_user=review.author,
        mission=review.mission,
        review=review,
        reason=reason_text,
        description=description_text,
    )
    staff_users = User.objects.filter(is_staff=True, is_active=True).exclude(pk=reporter.pk)
    notify_many(
        users=staff_users,
        kind=Notification.Kind.SYSTEM,
        title=str(_("بلاغ جديد عن تقييم")),
        body=reason_text,
        url=reverse("dashboard:report_detail", args=[report.pk]),
    )
    return report


def handle_report(
    *,
    admin,
    report,
    decision,
    sanction=None,
    admin_note="",
    duration_days=None,
    remove_review=False,
):
    from accounts.services import (
        _validate_duration_days,
        delete_user_account,
        ensure_staff_user,
        suspend_user,
        warn_user,
    )

    ensure_staff_user(admin)
    if decision not in ("confirm", "dismiss"):
        raise ValidationError(_("قرار معالجة البلاغ غير صالح."))
    note_text = (admin_note or "").strip()
    if not note_text:
        raise ValidationError(_("ملاحظة الإدارة مطلوبة عند معالجة البلاغ."))
    if len(note_text) > 2000:
        raise ValidationError(_("ملاحظة الإدارة طويلة جداً (الحد الأقصى 2000 حرف)."))

    days = None
    sanction_value = ""
    if decision == "confirm":
        if sanction not in Report.Sanction.values:
            raise ValidationError(_("يرجى اختيار عقوبة صحيحة (تحذير، تعليق، أو حذف الحساب)."))
        sanction_value = sanction
        if sanction == Report.Sanction.SUSPEND:
            days = _validate_duration_days(duration_days)

    with transaction.atomic():
        locked = Report.objects.select_for_update().get(pk=report.pk)
        if locked.status not in (Report.Status.OPEN, Report.Status.UNDER_REVIEW):
            raise ValidationError(_("تمت معالجة هذا البلاغ مسبقاً."))

        if decision == "dismiss":
            locked.status = Report.Status.DISMISSED
            locked.sanction = ""
        else:
            target = locked.reported_user
            if target is None:
                raise ValidationError(_("تعذّر إيجاد الحساب المبلّغ عنه."))
            if sanction_value == Report.Sanction.WARNING:
                warn_user(admin=admin, user=target, reason=note_text, report=locked)
            elif sanction_value == Report.Sanction.SUSPEND:
                suspend_user(
                    admin=admin,
                    user=target,
                    reason=note_text,
                    duration_days=days,
                    report=locked,
                )
            elif sanction_value == Report.Sanction.DELETE:
                delete_user_account(
                    admin=admin, user=target, reason=note_text, report=locked
                )
            locked.status = Report.Status.RESOLVED
            locked.sanction = sanction_value

        review_removed = False
        if decision == "confirm" and remove_review and locked.review_id:
            Review.objects.filter(pk=locked.review_id).delete()
            review_removed = True

        locked.refresh_from_db()
        locked.status = Report.Status.DISMISSED if decision == "dismiss" else Report.Status.RESOLVED
        locked.sanction = sanction_value
        locked.admin_note = note_text
        locked.resolved_by = admin
        locked.resolved_at = timezone.now()
        if review_removed:
            locked.review_removed = True
            locked.review = None
        locked.save(update_fields=[
            "status", "sanction", "admin_note", "resolved_by", "resolved_at",
            "review_removed", "review", "updated_at",
        ])

        if locked.reporter_id:
            notify_user(
                user=locked.reporter,
                kind=Notification.Kind.SYSTEM,
                title=str(_("تمت معالجة بلاغك")),
                body=str(_("شكراً لك، قام المسؤول بمراجعة بلاغك واتخاذ الإجراء المناسب.")),
                url=reverse("notifications:list"),
            )
    return locked


def get_mission_review_panel(user, mission):
    reviews = list(
        mission.reviews.select_related("author", "target_user").order_by("created_at")
    )
    my_review = next((r for r in reviews if r.author_id == user.id), None) if user.is_authenticated else None
    can_review, review_error = user_can_review(user, mission)
    for r in reviews:
        r.can_reply = bool(user.is_authenticated and r.target_user_id == user.id)
        r.can_report = bool(
            user.is_authenticated
            and r.author_id != user.id
            and not r.reports.filter(
                reporter=user,
                status__in=[Report.Status.OPEN, Report.Status.UNDER_REVIEW],
            ).exists()
        )
    return {
        "reviews": reviews,
        "my_review": my_review,
        "can_review": can_review,
        "review_error": review_error if mission.status in (Mission.Status.COMPLETED, Mission.Status.RATED) else None,
    }


def get_provider_reviews(provider_profile):
    return (
        Review.objects.filter(target_user=provider_profile.user)
        .select_related("author", "mission__request")
        .order_by("-created_at")
    )


def get_provider_rating_summary(provider_profile):
    agg = provider_profile.user.reviews_received.aggregate(
        avg=Avg("rating"), count=Count("id")
    )
    return {
        "avg_rating": round(agg["avg"], 1) if agg["avg"] is not None else None,
        "reviews_count": agg["count"] or 0,
    }
