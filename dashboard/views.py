from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from accounts.models import ModerationAction
from accounts.services import (
    active_suspension_q,
    admin_reset_user_password,
    delete_user_account,
    is_user_suspended,
    suspend_user,
    unsuspend_user,
    user_has_business_history,
    warn_user,
)
from catalog.models import Category, Profession
from catalog.services import (
    create_category,
    create_profession,
    set_category_active,
    set_profession_active,
    update_category,
    update_profession,
)
from messaging.services import get_mission_messages_for_staff
from profiles.models import ProviderProfile
from profiles.services import approve_verification, reject_verification
from requests_offers.models import Mission, Payment, Request
from requests_offers.services import (
    admin_cancel_request,
    resolve_dispute,
)
from reviews.models import Report
from reviews.services import handle_report

from .forms import (
    AdminPasswordResetForm,
    CategoryAdminForm,
    DeleteUserForm,
    DisputeResolveForm,
    ReportHandleForm,
    RequestCancelAdminForm,
    SuspendUserForm,
    UnsuspendUserForm,
    VerificationApproveForm,
    VerificationRejectForm,
    WarnUserForm,
)
from .services import get_dashboard_stats

User = get_user_model()


def staff_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), login_url=settings.LOGIN_URL)
        if not request.user.is_active or not (request.user.is_staff or request.user.is_superuser):
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapper


def _paginate(request, queryset, per_page=20):
    paginator = Paginator(queryset, per_page)
    page_obj = paginator.get_page(request.GET.get("page"))
    qdict = request.GET.copy()
    qdict.pop("page", None)
    return page_obj, qdict.urlencode()


def _is_image_name(name):
    name = (name or "").lower()
    return name.endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"))


def _run_service(request, func, *, success_message, redirect_to):
    try:
        func()
    except ValidationError as exc:
        msgs = getattr(exc, "messages", None) or [str(exc)]
        for msg in msgs:
            messages.error(request, msg)
    except PermissionDenied:
        messages.error(request, _("ليس لديك صلاحية لتنفيذ هذا الإجراء."))
    else:
        messages.success(request, success_message)
    return redirect(redirect_to)


@staff_required
def dashboard_home(request):
    stats = get_dashboard_stats(admin=request.user)
    pending_profiles = list(
        ProviderProfile.objects.filter(
            verification_status=ProviderProfile.VerificationStatus.PENDING
        ).select_related("user").order_by("-updated_at")[:5]
    )
    open_disputes_list = list(
        Mission.objects.filter(status=Mission.Status.DISPUTED)
        .select_related("request", "client", "provider__user")
        .order_by("-updated_at")[:5]
    )
    open_reports_list = list(
        Report.objects.filter(status__in=[Report.Status.OPEN, Report.Status.UNDER_REVIEW])
        .select_related("reporter", "reported_user")
        .order_by("-created_at")[:5]
    )
    return render(request, "dashboard/index.html", {
        "stats": stats,
        "pending_profiles": pending_profiles,
        "open_disputes_list": open_disputes_list,
        "open_reports_list": open_reports_list,
    })


@staff_required
def user_list(request):
    q = (request.GET.get("q") or "").strip()
    status_filter = request.GET.get("status") or "all"
    qs = User.objects.all().order_by("-date_joined")
    if q:
        qs = qs.filter(Q(phone__icontains=q) | Q(name__icontains=q))
    if status_filter == "suspended":
        qs = qs.filter(active_suspension_q())
    elif status_filter == "staff":
        qs = qs.filter(Q(is_staff=True) | Q(is_superuser=True))
    elif status_filter == "deletion":
        qs = qs.filter(deletion_requests__status="pending").distinct()
    elif status_filter == "inactive":
        qs = qs.filter(is_active=False)
    elif status_filter == "active":
        qs = qs.filter(is_active=True).exclude(active_suspension_q())
    page_obj, querystring = _paginate(request, qs)
    for u in page_obj.object_list:
        u.suspended_now = is_user_suspended(u)
    return render(request, "dashboard/user_list.html", {
        "page_obj": page_obj,
        "querystring": querystring,
        "q": q,
        "status_filter": status_filter,
    })


@staff_required
def user_detail(request, pk):
    target = get_object_or_404(User, pk=pk)
    profile = ProviderProfile.objects.filter(user=target).first()
    actions = target.moderation_actions.select_related("admin").all()[:30]
    reports_received = target.reports_received.select_related("reporter", "review")[:10]
    missions_count = Mission.objects.filter(
        Q(client_id=target.pk) | Q(provider__user_id=target.pk)
    ).count()
    can_moderate_target = (target.pk != request.user.pk) and (
        request.user.is_superuser or not (target.is_staff or target.is_superuser)
    )
    return render(request, "dashboard/user_detail.html", {
        "target": target,
        "profile": profile,
        "actions": actions,
        "reports_received": reports_received,
        "missions_count": missions_count,
        "can_moderate_target": can_moderate_target,
        "suspended_now": is_user_suspended(target),
        "has_history": user_has_business_history(target.pk),
        "warn_form": WarnUserForm(),
        "suspend_form": SuspendUserForm(),
        "unsuspend_form": UnsuspendUserForm(),
        "password_form": AdminPasswordResetForm(),
        "delete_form": DeleteUserForm(),
        "deletion_requests": target.deletion_requests.select_related("processed_by")[:10],
        "pending_deletion_requests": target.deletion_requests.filter(status="pending")[:5],
    })


@staff_required
@require_POST
def user_warn(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = WarnUserForm(request.POST)
    back = reverse("dashboard:user_detail", args=[pk])
    if form.is_valid():
        return _run_service(
            request,
            lambda: warn_user(admin=request.user, user=target, reason=form.cleaned_data["reason"]),
            success_message=_("تم إرسال التحذير للمستخدم."),
            redirect_to=back,
        )
    messages.error(request, form.errors.get("reason", [""])[0])
    return redirect(back)


@staff_required
@require_POST
def user_suspend(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = SuspendUserForm(request.POST)
    back = reverse("dashboard:user_detail", args=[pk])
    if form.is_valid():
        return _run_service(
            request,
            lambda: suspend_user(
                admin=request.user,
                user=target,
                reason=form.cleaned_data["reason"],
                duration_days=form.cleaned_data.get("duration_days"),
            ),
            success_message=_("تم تعليق الحساب."),
            redirect_to=back,
        )
    for errs in form.errors.values():
        for err in errs:
            messages.error(request, err)
    return redirect(back)


@staff_required
@require_POST
def user_unsuspend(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = UnsuspendUserForm(request.POST)
    back = reverse("dashboard:user_detail", args=[pk])
    if form.is_valid():
        return _run_service(
            request,
            lambda: unsuspend_user(
                admin=request.user, user=target, reason=form.cleaned_data["reason"]
            ),
            success_message=_("تم رفع التعليق عن الحساب."),
            redirect_to=back,
        )
    return redirect(back)


@staff_required
@require_POST
def user_reset_password(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = AdminPasswordResetForm(request.POST)
    back = reverse("dashboard:user_detail", args=[pk])
    if form.is_valid():
        return _run_service(
            request,
            lambda: admin_reset_user_password(
                admin=request.user,
                user=target,
                new_password=form.cleaned_data["password1"],
            ),
            success_message=_("تمت إعادة تعيين كلمة المرور بنجاح."),
            redirect_to=back,
        )
    for errs in form.errors.values():
        for err in errs:
            messages.error(request, err)
    return redirect(back)


@staff_required
@require_POST
def user_delete(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = DeleteUserForm(request.POST)
    back = reverse("dashboard:user_detail", args=[pk])
    if form.is_valid():
        outcome = None
        try:
            outcome = delete_user_account(
                admin=request.user,
                user=target,
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as exc:
            for m in (getattr(exc, "messages", None) or [str(exc)]):
                messages.error(request, m)
            return redirect(back)
        except PermissionDenied:
            messages.error(request, _("ليس لديك صلاحية لتنفيذ هذا الإجراء."))
            return redirect(back)
        if outcome == "deleted":
            messages.success(request, _("تم حذف الحساب نهائياً."))
            return redirect("dashboard:user_list")
        messages.success(request, _("تم إخفاء بيانات الحساب وتعطيله مع الحفاظ على سجل المهام."))
        return redirect("dashboard:user_list")
    for errs in form.errors.values():
        for err in errs:
            messages.error(request, err)
    return redirect(back)


@staff_required
def category_list(request):
    categories = list(
        Category.objects.prefetch_related("professions").order_by("order", "name")
    )
    for c in categories:
        c.profession_list = list(c.professions.all())
    return render(request, "dashboard/category_list.html", {
        "categories": categories,
        "category_form": CategoryAdminForm(),
    })


@staff_required
@require_POST
def category_create(request):
    form = CategoryAdminForm(request.POST)
    back = reverse("dashboard:category_list")
    if form.is_valid():
        return _run_service(
            request,
            lambda: create_category(admin=request.user, **form.cleaned_data),
            success_message=_("تم إضافة التصنيف."),
            redirect_to=back,
        )
    for errs in form.errors.values():
        for err in errs:
            messages.error(request, err)
    return redirect(back)


@staff_required
@require_POST
def category_update(request, pk):
    cat = get_object_or_404(Category, pk=pk)
    form = CategoryAdminForm(request.POST)
    back = reverse("dashboard:category_list")
    if form.is_valid():
        return _run_service(
            request,
            lambda: update_category(admin=request.user, category=cat, **form.cleaned_data),
            success_message=_("تم تعديل التصنيف."),
            redirect_to=back,
        )
    for errs in form.errors.values():
        for err in errs:
            messages.error(request, err)
    return redirect(back)


@staff_required
@require_POST
def category_toggle(request, pk):
    cat = get_object_or_404(Category, pk=pk)
    back = reverse("dashboard:category_list")
    return _run_service(
        request,
        lambda: set_category_active(admin=request.user, category=cat, is_active=not cat.is_active),
        success_message=_("تم تحديث حالة التصنيف."),
        redirect_to=back,
    )


@staff_required
@require_POST
def profession_create(request, category_id):
    cat = get_object_or_404(Category, pk=category_id)
    form = CategoryAdminForm(request.POST)
    back = reverse("dashboard:category_list")
    if form.is_valid():
        return _run_service(
            request,
            lambda: create_profession(admin=request.user, category=cat, **form.cleaned_data),
            success_message=_("تم إضافة المهنة."),
            redirect_to=back,
        )
    for errs in form.errors.values():
        for err in errs:
            messages.error(request, err)
    return redirect(back)


@staff_required
@require_POST
def profession_update(request, pk):
    prof = get_object_or_404(Profession, pk=pk)
    form = CategoryAdminForm(request.POST)
    back = reverse("dashboard:category_list")
    if form.is_valid():
        return _run_service(
            request,
            lambda: update_profession(admin=request.user, profession=prof, **form.cleaned_data),
            success_message=_("تم تعديل المهنة."),
            redirect_to=back,
        )
    for errs in form.errors.values():
        for err in errs:
            messages.error(request, err)
    return redirect(back)


@staff_required
@require_POST
def profession_toggle(request, pk):
    prof = get_object_or_404(Profession, pk=pk)
    back = reverse("dashboard:category_list")
    return _run_service(
        request,
        lambda: set_profession_active(admin=request.user, profession=prof, is_active=not prof.is_active),
        success_message=_("تم تحديث حالة المهنة."),
        redirect_to=back,
    )


@staff_required
def request_list(request):
    q = (request.GET.get("q") or "").strip()
    status_filter = request.GET.get("status") or "all"
    qs = Request.objects.select_related("client", "profession", "city").order_by("-created_at")
    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(client__phone__icontains=q)
            | Q(client__name__icontains=q)
        )
    if status_filter in Request.Status.values:
        qs = qs.filter(status=status_filter)
    page_obj, querystring = _paginate(request, qs)
    return render(request, "dashboard/request_list.html", {
        "page_obj": page_obj,
        "querystring": querystring,
        "q": q,
        "status_filter": status_filter,
        "status_choices": Request.Status.choices,
    })


@staff_required
@require_POST
def request_cancel(request, pk):
    req = get_object_or_404(Request, pk=pk)
    form = RequestCancelAdminForm(request.POST)
    back = reverse("dashboard:request_list")
    if form.is_valid():
        return _run_service(
            request,
            lambda: admin_cancel_request(
                admin=request.user, req=req, reason=form.cleaned_data["reason"]
            ),
            success_message=_("تم إلغاء الطلب."),
            redirect_to=back,
        )
    messages.error(request, form.errors.get("reason", [""])[0])
    return redirect(back)


@staff_required
def verification_list(request):
    status_filter = request.GET.get("status") or "pending"
    qs = ProviderProfile.objects.select_related("user", "city").prefetch_related("professions").order_by("-updated_at")
    if status_filter in ProviderProfile.VerificationStatus.values:
        qs = qs.filter(verification_status=status_filter)
    page_obj, querystring = _paginate(request, qs)
    return render(request, "dashboard/verification_list.html", {
        "page_obj": page_obj,
        "querystring": querystring,
        "status_filter": status_filter,
        "status_choices": ProviderProfile.VerificationStatus.choices,
    })


@staff_required
def verification_detail(request, pk):
    profile = get_object_or_404(
        ProviderProfile.objects.select_related("user", "city").prefetch_related("professions"),
        pk=pk,
    )
    return render(request, "dashboard/verification_detail.html", {
        "profile": profile,
        "id_is_image": bool(profile.id_document) and _is_image_name(profile.id_document.name),
        "diploma_is_image": bool(profile.diploma_document) and _is_image_name(profile.diploma_document.name),
        "approve_form": VerificationApproveForm(),
        "reject_form": VerificationRejectForm(),
    })


@staff_required
@require_POST
def verification_approve(request, pk):
    profile = get_object_or_404(ProviderProfile, pk=pk)
    form = VerificationApproveForm(request.POST)
    back = reverse("dashboard:verification_detail", args=[pk])
    if form.is_valid():
        return _run_service(
            request,
            lambda: approve_verification(
                admin=request.user, provider_profile=profile, note=form.cleaned_data["note"]
            ),
            success_message=_("تم توثيق حساب المزوّد."),
            redirect_to=back,
        )
    messages.error(request, _("تعذّر اعتماد التوثيق."))
    return redirect(back)


@staff_required
@require_POST
def verification_reject(request, pk):
    profile = get_object_or_404(ProviderProfile, pk=pk)
    form = VerificationRejectForm(request.POST)
    back = reverse("dashboard:verification_detail", args=[pk])
    if form.is_valid():
        return _run_service(
            request,
            lambda: reject_verification(
                admin=request.user, provider_profile=profile, note=form.cleaned_data["note"]
            ),
            success_message=_("تم رفض طلب التوثيق."),
            redirect_to=back,
        )
    messages.error(request, form.errors.get("note", [_("سبب الرفض مطلوب.")])[0])
    return redirect(back)


@staff_required
@require_POST
def user_deletion_request_action(request, pk, req_id):
    from accounts.models import AccountDeletionRequest
    from accounts.services import admin_reject_deletion_request, complete_deletion_request

    get_object_or_404(User, pk=pk)
    req = get_object_or_404(AccountDeletionRequest, pk=req_id, user_id=pk)
    action = request.POST.get("action") or ""
    note = request.POST.get("note") or ""
    try:
        if action == "complete":
            complete_deletion_request(admin=request.user, req=req, note=note)
            messages.success(request, _("تم تنفيذ طلب حذف الحساب."))
            return redirect("dashboard:user_list")
        elif action == "reject":
            admin_reject_deletion_request(admin=request.user, req=req, note=note)
            messages.success(request, _("تم رفض طلب حذف الحساب مع إشعار المستخدم."))
        else:
            messages.error(request, _("إجراء غير صالح."))
    except (ValidationError, PermissionDenied) as exc:
        for m in (getattr(exc, "messages", None) or [str(exc)]):
            messages.error(request, m)
    return redirect("dashboard:user_detail", pk=pk)


@staff_required
def dispute_list(request):
    show = request.GET.get("show") or "open"
    qs = (
        Mission.objects.select_related("request", "client", "provider__user", "dispute_resolved_by")
        .order_by("-updated_at")
    )
    if show == "resolved":
        qs = qs.filter(dispute_resolved_at__isnull=False).exclude(status=Mission.Status.DISPUTED).order_by("-dispute_resolved_at")
    else:
        show = "open"
        qs = qs.filter(status=Mission.Status.DISPUTED).order_by("dispute_opened_at", "-updated_at")
    page_obj, querystring = _paginate(request, qs)
    return render(request, "dashboard/dispute_list.html", {
        "page_obj": page_obj,
        "querystring": querystring,
        "show": show,
    })


@staff_required
def dispute_detail(request, pk):
    mission = get_object_or_404(
        Mission.objects.select_related("request", "client", "provider__user", "dispute_resolved_by").filter(
            Q(status=Mission.Status.DISPUTED) | Q(dispute_opened_at__isnull=False)
        ),
        pk=pk,
    )
    history = mission.status_history.select_related("changed_by").all()
    payment = Payment.objects.filter(mission=mission).first()
    messages_list = get_mission_messages_for_staff(user=request.user, mission=mission)
    is_open = mission.status == Mission.Status.DISPUTED
    return render(request, "dashboard/dispute_detail.html", {
        "mission": mission,
        "history": history,
        "payment": payment,
        "proof_is_image": bool(payment and payment.proof_image) and _is_image_name(payment.proof_image.name),
        "messages_list": messages_list,
        "is_open": is_open,
        "resolve_form": DisputeResolveForm(initial={"outcome": Mission.DisputeResolution.CANCEL_MISSION}),
    })


@staff_required
@require_POST
def dispute_resolve(request, pk):
    mission = get_object_or_404(Mission, pk=pk)
    form = DisputeResolveForm(request.POST)
    back = reverse("dashboard:dispute_detail", args=[pk])
    if form.is_valid():
        return _run_service(
            request,
            lambda: resolve_dispute(
                admin=request.user,
                mission=mission,
                outcome=form.cleaned_data["outcome"],
                note=form.cleaned_data["note"],
            ),
            success_message=_("تم حل النزاع وإشعار الطرفين."),
            redirect_to=back,
        )
    for errs in form.errors.values():
        for err in errs:
            messages.error(request, err)
    return redirect(back)


@staff_required
def report_list(request):
    status_filter = request.GET.get("status") or "open"
    qs = Report.objects.select_related("reporter", "reported_user", "review").order_by("-created_at")
    if status_filter != "all" and status_filter in Report.Status.values:
        qs = qs.filter(status=status_filter)
    else:
        if status_filter not in Report.Status.values:
            status_filter = "all"
    page_obj, querystring = _paginate(request, qs)
    counts = {
        "all": Report.objects.count(),
        Report.Status.OPEN: Report.objects.filter(status=Report.Status.OPEN).count(),
        Report.Status.UNDER_REVIEW: Report.objects.filter(status=Report.Status.UNDER_REVIEW).count(),
        Report.Status.RESOLVED: Report.objects.filter(status=Report.Status.RESOLVED).count(),
        Report.Status.DISMISSED: Report.objects.filter(status=Report.Status.DISMISSED).count(),
    }
    return render(request, "dashboard/report_list.html", {
        "page_obj": page_obj,
        "querystring": querystring,
        "status_filter": status_filter,
        "counts": counts,
        "status_choices": Report.Status.choices,
    })


@staff_required
def report_detail(request, pk):
    report = get_object_or_404(
        Report.objects.select_related("reporter", "reported_user", "review", "mission", "resolved_by"),
        pk=pk,
    )
    moderation_history = []
    if report.reported_user_id:
        moderation_history = list(
            ModerationAction.objects.filter(user_id=report.reported_user_id)
            .select_related("admin")[:20]
        )
    can_handle = report.status in (Report.Status.OPEN, Report.Status.UNDER_REVIEW)
    return render(request, "dashboard/report_detail.html", {
        "report": report,
        "moderation_history": moderation_history,
        "can_handle": can_handle,
        "handle_form": ReportHandleForm(),
    })


@staff_required
@require_POST
def report_handle(request, pk):
    report = get_object_or_404(Report, pk=pk)
    form = ReportHandleForm(request.POST)
    back = reverse("dashboard:report_detail", args=[pk])
    if form.is_valid():
        cd = form.cleaned_data
        return _run_service(
            request,
            lambda: handle_report(
                admin=request.user,
                report=report,
                decision=cd["decision"],
                sanction=cd.get("sanction"),
                admin_note=cd["admin_note"],
                duration_days=cd.get("duration_days"),
                remove_review=bool(cd.get("remove_review")),
            ),
            success_message=_("تمت معالجة البلاغ."),
            redirect_to=back,
        )
    for errs in form.errors.values():
        for err in errs:
            messages.error(request, err)
    return redirect(back)
