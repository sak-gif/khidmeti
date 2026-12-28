from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from requests_offers.models import Mission
from .forms import ReplyForm, ReportForm, ReviewForm
from .models import Review
from .services import create_review, reply_to_review, report_review


def _safe_next(request, fallback):
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return fallback


@login_required
@require_POST
def submit_review_view(request, mission_id):
    mission = get_object_or_404(
        Mission.objects.select_related("request", "client", "provider__user"),
        pk=mission_id,
    )
    fallback = reverse("requests_offers:mission_detail", args=[mission.pk])
    form = ReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, _("يرجى اختيار تقييم من 1 إلى 5 نجوم."))
        return redirect(fallback)
    try:
        create_review(
            author=request.user,
            mission=mission,
            rating=form.cleaned_data["rating"],
            comment=form.cleaned_data.get("comment", ""),
        )
    except PermissionDenied:
        raise
    except ValidationError as e:
        messages.error(request, e.messages[0])
    else:
        messages.success(request, _("شكراً لك! تم نشر تقييمك."))
    return redirect(fallback)


@login_required
@require_POST
def reply_review_view(request, review_id):
    review = get_object_or_404(Review, pk=review_id)
    fallback = _safe_next(request, reverse("requests_offers:mission_detail", args=[review.mission_id]))
    form = ReplyForm(request.POST)
    if form.is_valid():
        try:
            reply_to_review(user=request.user, review=review, reply=form.cleaned_data["reply"])
        except PermissionDenied:
            raise
        except ValidationError as e:
            messages.error(request, e.messages[0])
        else:
            messages.success(request, _("تم نشر ردك على التقييم."))
    else:
        messages.error(request, _("نص الرد مطلوب."))
    return redirect(fallback)


@login_required
@require_POST
def report_review_view(request, review_id):
    review = get_object_or_404(Review, pk=review_id)
    fallback = _safe_next(request, reverse("requests_offers:mission_detail", args=[review.mission_id]))
    form = ReportForm(request.POST)
    if form.is_valid():
        try:
            report_review(
                reporter=request.user,
                review=review,
                reason=form.cleaned_data["reason"],
                description=form.cleaned_data.get("description", ""),
            )
        except PermissionDenied:
            raise
        except ValidationError as e:
            messages.error(request, e.messages[0])
        else:
            messages.success(request, _("شكراً لك، تم استلام بلاغك وسيقوم المسؤول بمراجعته."))
    else:
        messages.error(request, _("يرجى كتابة سبب البلاغ."))
    return redirect(fallback)
