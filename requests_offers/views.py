from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from catalog.models import City, Profession
from profiles.models import ProviderProfile
from .forms import OfferForm, PaymentForm, RequestForm
from .models import Mission, Offer, Payment, Request
from .services import (
    accept_offer,
    cancel_mission,
    cancel_request,
    can_provider_offer,
    client_mark_paid,
    confirm_completion,
    create_offer,
    create_request,
    dispute_mission,
    edit_offer,
    expire_old_requests,
    get_payment_context,
    get_provider_profile,
    mark_done,
    process_payment_timeouts,
    provider_confirm_payment,
    start_mission,
)


def request_list_view(request):
    expire_old_requests()
    qs = Request.objects.select_related("profession","city","client","target_provider").order_by("-created_at")
    marketplace_q = Q(status=Request.Status.OPEN, target_provider__isnull=True)
    if request.user.is_authenticated:
        qs = qs.filter(marketplace_q | Q(client=request.user) | Q(target_provider__user=request.user))
    else:
        qs = qs.filter(marketplace_q)
    profession = request.GET.get("profession") or ""
    city = request.GET.get("city") or ""
    if profession:
        qs = qs.filter(profession__slug=profession)
    if city:
        qs = qs.filter(city__slug=city)
    return render(request, "requests_offers/request_list.html", {
        "requests": qs[:50],
        "professions": Profession.objects.filter(is_active=True).order_by("order","name"),
        "cities": City.objects.filter(is_active=True).order_by("name"),
        "selected": {"profession": profession, "city": city},
    })


@login_required
def request_create_view(request):
    initial = {}
    if request.GET.get("provider"):
        initial["target_provider"] = request.GET.get("provider")
    if request.GET.get("profession"):
        prof = Profession.objects.filter(slug=request.GET["profession"]).first()
        if prof: initial["profession"] = prof
    form = RequestForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            req = create_request(client=request.user, data=form.cleaned_data, files=request.FILES.getlist("images"))
        except ValidationError as e:
            form.add_error(None, e.messages[0])
        else:
            messages.success(request, _("تم نشر طلبك."))
            return redirect("requests_offers:detail", pk=req.pk)
    return render(request, "requests_offers/request_create.html", {"form": form})


def request_detail_view(request, pk):
    expire_old_requests()
    req = get_object_or_404(Request.objects.select_related("profession","city","moughataa","neighborhood","client","target_provider__user"), pk=pk)
    offers = req.offers.select_related("provider__user","provider__city").order_by("-created_at")
    my_profile = get_provider_profile(request.user) if request.user.is_authenticated else None
    can_offer, offer_error = (False, None)
    my_offer = None
    if request.user.is_authenticated:
        can_offer, offer_error = can_provider_offer(request.user, req)
        if my_profile:
            my_offer = offers.filter(provider=my_profile).first()
    offer_form = OfferForm(instance=my_offer)
    mission = Mission.objects.filter(request=req).select_related("provider__user","client").first()
    is_owner = bool(request.user.is_authenticated and request.user.id == req.client_id)
    is_staff_viewer = bool(
        request.user.is_authenticated and request.user.is_active and (request.user.is_staff or request.user.is_superuser)
    )
    is_mission_participant = bool(
        mission and request.user.is_authenticated and (
            request.user.id == mission.client_id or (my_profile and mission.provider_id == my_profile.id)
        )
    )
    is_target_provider = bool(
        request.user.is_authenticated and req.target_provider_id and my_profile and req.target_provider_id == my_profile.id
    )
    public_open = req.status == Request.Status.OPEN and not req.target_provider_id
    if not (public_open or is_owner or is_staff_viewer or is_mission_participant or is_target_provider or my_offer is not None):
        raise Http404()

    can_view_all_offers = is_owner or is_staff_viewer
    visible_offers = offers if can_view_all_offers else (offers.filter(pk=my_offer.pk) if my_offer else offers.none())
    location_visible = bool(is_owner or is_staff_viewer or is_mission_participant or is_target_provider or my_offer)
    contact_visible = bool(is_mission_participant and mission and mission.status != Mission.Status.CANCELLED)
    return render(request, "requests_offers/request_detail.html", {
        "req": req, "offers": visible_offers, "offer_form": offer_form, "can_offer": can_offer, "offer_error": offer_error,
        "my_offer": my_offer, "mission": mission, "contact_visible": contact_visible, "my_profile": my_profile,
        "can_view_all_offers": can_view_all_offers, "location_visible": location_visible,
    })


@login_required
@require_POST
def offer_create_view(request, pk):
    req = get_object_or_404(Request, pk=pk)
    form = OfferForm(request.POST)
    if form.is_valid():
        try:
            create_offer(user=request.user, req=req, **form.cleaned_data)
            messages.success(request, _("تم إرسال العرض."))
        except (ValidationError, PermissionDenied) as e:
            messages.error(request, getattr(e, "messages", [str(e)])[0])
    else:
        messages.error(request, _("تحقق من بيانات العرض."))
    return redirect("requests_offers:detail", pk=pk)


@login_required
@require_POST
def offer_edit_view(request, offer_id):
    offer = get_object_or_404(Offer.objects.select_related("request"), pk=offer_id)
    form = OfferForm(request.POST, instance=offer)
    if form.is_valid():
        try:
            edit_offer(user=request.user, offer=offer, **form.cleaned_data)
            messages.success(request, _("تم تعديل العرض."))
        except (ValidationError, PermissionDenied) as e:
            messages.error(request, getattr(e, "messages", [str(e)])[0])
    return redirect("requests_offers:detail", pk=offer.request_id)


@login_required
@require_POST
def offer_accept_view(request, offer_id):
    offer = get_object_or_404(Offer.objects.select_related("request","provider__user"), pk=offer_id)
    try:
        mission = accept_offer(client=request.user, offer=offer)
        messages.success(request, _("تم قبول العرض وإنشاء المهمة."))
        return redirect("requests_offers:mission_detail", pk=mission.pk)
    except (ValidationError, PermissionDenied) as e:
        messages.error(request, getattr(e, "messages", [str(e)])[0])
        return redirect("requests_offers:detail", pk=offer.request_id)


@login_required
def mission_detail_view(request, pk):
    process_payment_timeouts()
    mission = get_object_or_404(Mission.objects.select_related("request","offer","client","provider__user","provider__city"), pk=pk)
    my_profile = get_provider_profile(request.user)
    if request.user.id != mission.client_id and not (my_profile and mission.provider_id == my_profile.id) and not request.user.is_staff:
        raise PermissionDenied
    history = mission.status_history.select_related("changed_by").all()
    payment_ctx = get_payment_context(request.user, mission)
    contact_visible = payment_ctx["is_participant"] and mission.status != Mission.Status.CANCELLED
    payment_form = PaymentForm(initial={"method": Payment.Method.BANKILY})
    from reviews.forms import ReviewForm
    from reviews.services import get_mission_review_panel
    review_panel = get_mission_review_panel(request.user, mission)
    review_form = ReviewForm(initial={"rating": 5})
    return render(request, "requests_offers/mission_detail.html", {
        "mission": mission,
        "history": history,
        "contact_visible": contact_visible,
        "my_profile": my_profile,
        "payment_ctx": payment_ctx,
        "payment_form": payment_form,
        "review_panel": review_panel,
        "review_form": review_form,
    })


@login_required
@require_POST
def mission_action_view(request, pk, action):
    process_payment_timeouts()
    mission = get_object_or_404(Mission, pk=pk)
    try:
        if action == "start":
            start_mission(user=request.user, mission=mission)
        elif action == "done":
            mark_done(user=request.user, mission=mission)
        elif action == "confirm":
            confirm_completion(user=request.user, mission=mission)
        elif action == "mark_paid":
            form = PaymentForm(request.POST, request.FILES)
            if not form.is_valid():
                errors = []
                for field_errors in form.errors.values():
                    errors.extend(field_errors)
                raise ValidationError(errors or [_("تحقق من بيانات الدفع.")])
            client_mark_paid(user=request.user, mission=mission, **form.cleaned_data)
            messages.success(request, _("تم تسجيل أنك دفعت — بانتظار تأكيد المزوّد استلام المبلغ."))
            return redirect("requests_offers:mission_detail", pk=pk)
        elif action == "receive_payment":
            provider_confirm_payment(user=request.user, mission=mission)
            messages.success(request, _("تم تأكيد استلام المبلغ — اكتملت المهمة."))
            return redirect("requests_offers:mission_detail", pk=pk)
        elif action == "cancel":
            cancel_mission(user=request.user, mission=mission, reason=request.POST.get("reason",""))
        elif action == "dispute":
            dispute_mission(user=request.user, mission=mission, reason=request.POST.get("reason",""))
        else:
            raise ValidationError(_("إجراء غير صالح."))
        messages.success(request, _("تم تحديث حالة المهمة."))
    except (ValidationError, PermissionDenied) as e:
        err_list = getattr(e, "messages", None) or [str(e)]
        messages.error(request, " — ".join(str(m) for m in err_list))
    return redirect("requests_offers:mission_detail", pk=pk)


@login_required
@require_POST
def request_cancel_view(request, pk):
    req = get_object_or_404(Request, pk=pk)
    try:
        cancel_request(client=request.user, req=req)
        messages.success(request, _("تم إلغاء الطلب."))
    except (ValidationError, PermissionDenied) as e:
        messages.error(request, getattr(e, "messages", [str(e)])[0])
    return redirect("requests_offers:detail", pk=pk)
