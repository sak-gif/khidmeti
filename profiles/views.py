from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from catalog.models import City, Profession
from .forms import GalleryItemForm, ProviderProfileForm, VerificationForm
from .models import ProviderProfile
from .services import (
    add_gallery_item,
    get_or_create_profile,
    get_public_profile,
    is_verification_path,
    normalize_media_path,
    remove_gallery_item,
    search_providers,
    submit_verification,
    toggle_favorite,
    update_profile,
    user_can_view_private_file,
)


def search_providers_view(request):
    params = {
        "user": request.user,
        "city": request.GET.get("city") or "",
        "profession": request.GET.get("profession") or "",
        "q": request.GET.get("q") or "",
        "moughataa": request.GET.get("moughataa") or "",
        "neighborhood": request.GET.get("neighborhood") or "",
        "min_rating": request.GET.get("min_rating") or "",
        "max_price": request.GET.get("max_price") or "",
        "availability": request.GET.get("availability") or "",
        "verified": request.GET.get("verified") or "",
        "sort": request.GET.get("sort") or "proximity",
    }
    context = search_providers(**params)
    paginator = Paginator(context["results"], 24)
    page_obj = paginator.get_page(request.GET.get("page"))
    query_params = request.GET.copy()
    query_params.pop("page", None)
    context["results"] = page_obj
    context["page_obj"] = page_obj
    context["paginator"] = paginator
    context["total_count"] = paginator.count
    context["querystring"] = query_params.urlencode()
    context["selected"] = params
    context["professions"] = Profession.objects.filter(is_active=True).order_by("order", "name")
    context["cities"] = City.objects.filter(is_active=True).order_by("name")
    return render(request, "profiles/search.html", context)


def provider_detail_view(request, pk):
    try:
        provider = get_public_profile(pk)
    except ProviderProfile.DoesNotExist:
        raise Http404()
    from reviews.services import get_provider_rating_summary, get_provider_reviews
    reviews = list(get_provider_reviews(provider)[:50])
    for r in reviews:
        r.can_reply = bool(request.user.is_authenticated and r.target_user_id == request.user.id)
        r.can_report = bool(request.user.is_authenticated and r.author_id != request.user.id)
    summary = get_provider_rating_summary(provider)
    return render(request, "profiles/provider_detail.html", {
        "provider": provider,
        "reviews": reviews,
        "rating_avg": summary["avg_rating"],
        "reviews_count": summary["reviews_count"],
    })


@login_required
def my_profile_view(request):
    profile = get_or_create_profile(request.user)
    if request.method == "POST":
        form = ProviderProfileForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            update_profile(user=request.user, data=form.cleaned_data, photo=form.cleaned_data.get("photo"))
            messages.success(request, _("تم حفظ الملف الشخصي."))
            return redirect("profiles:my_profile")
    else:
        form = ProviderProfileForm(instance=profile)
    gallery_form = GalleryItemForm()
    verify_form = VerificationForm(instance=profile)
    return render(request, "profiles/my_profile.html", {
        "form": form,
        "gallery_form": gallery_form,
        "verify_form": verify_form,
        "profile": profile,
        "gallery_items": profile.gallery_items.all(),
    })


@login_required
@require_POST
def gallery_add_view(request):
    form = GalleryItemForm(request.POST, request.FILES)
    if form.is_valid():
        add_gallery_item(user=request.user, image=form.cleaned_data["image"], description=form.cleaned_data.get("description", ""))
        messages.success(request, _("تمت إضافة الصورة."))
    else:
        messages.error(request, _("تعذر إضافة الصورة."))
    return redirect("profiles:my_profile")


@login_required
@require_POST
def gallery_delete_view(request, item_id):
    if remove_gallery_item(user=request.user, item_id=item_id):
        messages.success(request, _("تم حذف الصورة."))
    else:
        messages.error(request, _("تعذر حذف الصورة."))
    return redirect("profiles:my_profile")


@login_required
@require_POST
def verification_submit_view(request):
    profile = get_or_create_profile(request.user)
    form = VerificationForm(request.POST, request.FILES, instance=profile)
    if form.is_valid():
        try:
            submit_verification(
                user=request.user,
                id_document=form.cleaned_data.get("id_document"),
                diploma_document=form.cleaned_data.get("diploma_document"),
            )
            messages.success(request, _("تم إرسال طلب التوثيق للمراجعة."))
        except ValidationError as e:
            messages.error(request, e.messages[0])
    else:
        messages.error(request, _("يرجى التحقق من الملفات المرفوعة."))
    return redirect("profiles:my_profile")


@login_required
@require_POST
def toggle_favorite_view(request, provider_id):
    get_object_or_404(ProviderProfile, pk=provider_id)
    toggle_favorite(user=request.user, provider_id=provider_id)
    candidate = request.POST.get("next") or ""
    if (
        candidate
        and url_has_allowed_host_and_scheme(
            url=candidate,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )
        and candidate.startswith("/")
        and not candidate.startswith("//")
    ):
        next_url = candidate
    else:
        next_url = reverse("profiles:search")
    return redirect(next_url)


def _serve_private_storage_file(relative_path):
    if not default_storage.exists(relative_path):
        raise Http404()
    from khidmeti.images import SAFE_INLINE_IMAGE_TYPES, file_extension

    ext = file_extension(relative_path)
    storage_file = default_storage.open(relative_path, "rb")
    filename = relative_path.rsplit("/", 1)[-1]
    if ext in SAFE_INLINE_IMAGE_TYPES:
        response = FileResponse(
            storage_file,
            content_type=SAFE_INLINE_IMAGE_TYPES[ext],
            as_attachment=False,
            filename=filename,
        )
    elif ext == ".pdf":
        response = FileResponse(
            storage_file,
            content_type="application/pdf",
            as_attachment=True,
            filename=filename,
        )
    else:
        response = FileResponse(
            storage_file,
            content_type="application/octet-stream",
            as_attachment=True,
            filename=filename,
        )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


@login_required
def protected_verification_file_view(request, path):
    normalized = normalize_media_path(path)
    if not user_can_view_private_file(request.user, normalized):
        raise Http404()
    return _serve_private_storage_file(normalized)


@login_required
def protected_payment_proof_view(request, path):
    from requests_offers.services import user_can_view_payment_proof
    normalized = normalize_media_path(path)
    if not user_can_view_payment_proof(request.user, normalized):
        raise Http404()
    return _serve_private_storage_file(normalized)


@login_required
def protected_message_image_view(request, path):
    from messaging.services import user_can_view_message_image
    normalized = normalize_media_path(path)
    if not user_can_view_message_image(request.user, normalized):
        raise Http404()
    return _serve_private_storage_file(normalized)


def media_view(request, path):
    normalized = normalize_media_path(path)
    if is_verification_path(normalized):
        return protected_verification_file_view(request, normalized)
    if normalized == "payments/proofs" or normalized.startswith("payments/proofs/"):
        return protected_payment_proof_view(request, normalized)
    if normalized == "messages/images" or normalized.startswith("messages/images/"):
        return protected_message_image_view(request, normalized)
    from khidmeti.images import SAFE_INLINE_IMAGE_TYPES, file_extension

    if (
        not settings.DEBUG
        or file_extension(normalized) not in SAFE_INLINE_IMAGE_TYPES
        or ".." in str(path or "").split("/")
    ):
        raise Http404()
    from pathlib import Path

    root = Path(settings.MEDIA_ROOT).resolve()
    candidate = (root / normalized).resolve()
    if root not in candidate.parents or not candidate.is_file():
        raise Http404()
    response = FileResponse(
        candidate.open("rb"),
        content_type=SAFE_INLINE_IMAGE_TYPES[file_extension(normalized)],
        as_attachment=False,
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "public, max-age=86400"
    return response
