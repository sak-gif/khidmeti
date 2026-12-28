import math

from django.db import transaction
from django.db.models import Avg, Count, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from catalog.models import City, Moughataa, Neighborhood, Profession
from .models import Favorite, ProviderProfile


def haversine_km(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2):
        return None
    r = 6371.0
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dphi = math.radians(float(lat2) - float(lat1))
    dl = math.radians(float(lon2) - float(lon1))
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 1)


def resolve_city(city_value, user=None):
    if city_value:
        value = str(city_value).strip()
        city = City.objects.filter(Q(slug=value) | Q(name=value)).first()
        if city:
            return city
        if value.isdigit():
            city = City.objects.filter(pk=int(value)).first()
            if city:
                return city
    if user and getattr(user, "is_authenticated", False):
        profile = getattr(user, "provider_profile", None)
        if profile and profile.city_id:
            return profile.city
    return City.objects.filter(slug="nouakchott").first() or City.objects.first()


def _base_queryset():
    from accounts.models import User
    from accounts.services import active_suspension_q

    suspended_ids = User.objects.filter(active_suspension_q()).values("pk")
    return (
        ProviderProfile.objects.select_related("user", "city", "moughataa", "neighborhood")
        .filter(user__is_active=True)
        .exclude(user_id__in=suspended_ids)
        .prefetch_related("professions")
        .annotate(
            avg_rating=Avg("user__reviews_received__rating"),
            missions_count=Count("missions", distinct=True),
            reviews_count=Count("user__reviews_received", distinct=True),
        )
    )


def _safe_int(value, *, minimum=1):
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return None
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= minimum else None


def _safe_float(value, *, minimum=0.0):
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        parsed = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")) or parsed < minimum:
        return None
    return parsed


def _apply_filters(qs, *, profession=None, q=None, moughataa=None, neighborhood=None,
                   min_rating=None, max_price=None, availability=None, verified=None):
    moughataa_id = _safe_int(moughataa)
    neighborhood_id = _safe_int(neighborhood)
    min_rating_val = _safe_float(min_rating)
    max_price_val = _safe_float(max_price)

    if profession:
        qs = qs.filter(Q(professions__slug=profession) | Q(professions__name__icontains=profession)).distinct()
    if q:
        qs = qs.filter(
            Q(user__name__icontains=q)
            | Q(bio__icontains=q)
            | Q(service_area__icontains=q)
            | Q(professions__name__icontains=q)
            | Q(professions__slug__icontains=q)
            | Q(professions__category__name__icontains=q)
        ).distinct()
    if moughataa_id is not None:
        qs = qs.filter(moughataa_id=moughataa_id)
    if neighborhood_id is not None:
        qs = qs.filter(neighborhood_id=neighborhood_id)
    if min_rating_val is not None:
        qs = qs.filter(avg_rating__gte=min_rating_val)
    if max_price_val is not None:
        qs = qs.filter(
            Q(starting_price__lte=max_price_val)
            | Q(hourly_rate__lte=max_price_val)
            | Q(daily_rate__lte=max_price_val)
        )
    if availability in dict(ProviderProfile.Availability.choices):
        qs = qs.filter(availability=availability)
    if verified in ("1", "true", "True", True):
        qs = qs.filter(verification_status=ProviderProfile.VerificationStatus.VERIFIED)
    return qs


def _distance_for(provider, origin_city):
    if not origin_city or not provider.city:
        return None
    return haversine_km(origin_city.latitude, origin_city.longitude, provider.city.latitude, provider.city.longitude)


def _sort(items, sort):
    if sort == "rating":
        return sorted(items, key=lambda x: (-(x.avg_rating or 0), -(x.missions_count or 0)))
    if sort == "missions":
        return sorted(items, key=lambda x: (-(x.missions_count or 0), -(x.avg_rating or 0)))
    if sort == "seniority":
        return sorted(items, key=lambda x: (-x.experience_years, -x.created_at.timestamp()))
    # proximity default
    return sorted(items, key=lambda x: (x.distance_km if x.distance_km is not None else 999999, -(x.avg_rating or 0)))


def search_providers(*, user=None, city=None, profession="", q="", moughataa="", neighborhood="",
                     min_rating="", max_price="", availability="", verified="", sort="proximity"):
    origin = resolve_city(city, user=user)
    qs = _apply_filters(_base_queryset(), profession=profession, q=q, moughataa=moughataa or None,
                        neighborhood=neighborhood or None, min_rating=min_rating or None,
                        max_price=max_price or None, availability=availability or None, verified=verified)

    all_items = list(qs)
    for p in all_items:
        p.distance_km = _distance_for(p, origin)

    fallback_city = None
    if origin:
        selected_items = [p for p in all_items if p.city_id == origin.id]
        if selected_items:
            results = selected_items
        else:
            other_cities = []
            for p in all_items:
                if p.city_id and p.distance_km is not None:
                    other_cities.append((p.distance_km, p.city))
            if other_cities:
                other_cities.sort(key=lambda x: x[0])
                nearest_distance, fallback_city = other_cities[0]
                results = [p for p in all_items if p.city_id == fallback_city.id]
                for p in results:
                    p.distance_km = nearest_distance
            else:
                results = []
    else:
        results = all_items

    results = _sort(results, sort)

    favorite_ids = set()
    if user and getattr(user, "is_authenticated", False):
        favorite_ids = set(Favorite.objects.filter(user=user, provider__in=results).values_list("provider_id", flat=True))
    for p in results:
        p.is_favorite = p.id in favorite_ids

    return {
        "results": results,
        "origin_city": origin,
        "fallback_city": fallback_city,
        "fallback_distance_km": results[0].distance_km if (fallback_city and results) else None,
        "professions": Profession.objects.filter(is_active=True).order_by("order", "name"),
        "cities": City.objects.filter(is_active=True).order_by("name"),
        "moughataas": Moughataa.objects.filter(city=origin).order_by("name") if origin else Moughataa.objects.none(),
        "neighborhoods": Neighborhood.objects.filter(moughataa_id=_safe_int(moughataa)).order_by("name") if _safe_int(moughataa) else Neighborhood.objects.none(),
    }


def toggle_favorite(*, user, provider_id):
    provider = ProviderProfile.objects.filter(pk=_safe_int(provider_id, minimum=1)).first()
    if not provider:
        raise ProviderProfile.DoesNotExist
    fav = Favorite.objects.filter(user=user, provider=provider)
    if fav.exists():
        fav.delete()
        return False
    Favorite.objects.create(user=user, provider=provider)
    return True


def get_or_create_profile(user):
    profile, _ = ProviderProfile.objects.get_or_create(user=user)
    return profile


def get_public_profile(pk):
    from accounts.models import User
    from accounts.services import active_suspension_q

    clean_pk = _safe_int(pk)
    if clean_pk is None:
        raise ProviderProfile.DoesNotExist
    suspended_ids = User.objects.filter(active_suspension_q()).values("pk")
    return (
        ProviderProfile.objects.filter(user__is_active=True)
        .exclude(user_id__in=suspended_ids)
        .select_related("user", "city", "moughataa", "neighborhood")
        .prefetch_related("professions", "gallery_items")
        .get(pk=clean_pk)
    )


def update_profile(*, user, data, photo=None):
    from khidmeti.images import prepare_raster_upload

    profile = get_or_create_profile(user)
    fields = [
        "bio", "experience_years", "city", "moughataa", "neighborhood",
        "service_area", "payment_number", "hourly_rate", "daily_rate", "starting_price", "availability",
    ]
    for field in fields:
        if field in data:
            setattr(profile, field, data[field])
    if photo is False:
        if profile.photo:
            profile.photo.delete(save=False)
        profile.photo = None
    elif photo:
        profile.photo = prepare_raster_upload(photo, max_side=1200, quality=85)
    profile.save()
    if "professions" in data:
        profile.professions.set(data["professions"])
    return profile


def add_gallery_item(*, user, image, description=""):
    from khidmeti.images import prepare_raster_upload

    profile = get_or_create_profile(user)
    prepared = prepare_raster_upload(image, max_side=1600, quality=82)
    return profile.gallery_items.create(image=prepared, description=(description or "").strip()[:255])


def remove_gallery_item(*, user, item_id):
    profile = get_or_create_profile(user)
    item = profile.gallery_items.filter(pk=item_id).first()
    if not item:
        return False
    if item.image:
        item.image.delete(save=False)
    item.delete()
    return True


def submit_verification(*, user, id_document=None, diploma_document=None):
    from khidmeti.images import prepare_verification_doc

    profile = get_or_create_profile(user)
    if not id_document and not profile.id_document:
        from django.core.exceptions import ValidationError
        from django.utils.translation import gettext_lazy as _
        raise ValidationError(_("يرجى رفع وثيقة الهوية."))
    if id_document:
        profile.id_document = prepare_verification_doc(id_document)
    if diploma_document:
        profile.diploma_document = prepare_verification_doc(diploma_document)
    if id_document or profile.verification_status != ProviderProfile.VerificationStatus.VERIFIED:
        profile.verification_status = ProviderProfile.VerificationStatus.PENDING
        profile.verification_note = ""
        profile.verified_at = None
    profile.save()
    return profile


def approve_verification(*, admin, provider_profile, note=""):
    from accounts.services import ensure_staff_user
    from django.core.exceptions import ValidationError
    from django.urls import reverse
    from notifications.models import Notification
    from notifications.services import notify_user

    ensure_staff_user(admin)
    with transaction.atomic():
        profile = ProviderProfile.objects.select_for_update().select_related("user").get(
            pk=provider_profile.pk
        )
        if not profile.id_document:
            raise ValidationError(_("لا توجد وثيقة هوية لمراجعتها."))
        profile.verification_status = ProviderProfile.VerificationStatus.VERIFIED
        profile.verified_at = timezone.now()
        profile.verification_note = (note or "").strip()[:1000]
        profile.save(update_fields=[
            "verification_status", "verified_at", "verification_note", "updated_at",
        ])
        notify_user(
            user=profile.user,
            kind=Notification.Kind.SYSTEM,
            title=str(_("تم توثيق حسابك")),
            body=str(_("أصبح بإمكانك إرسال العروض الآن.")),
            url=reverse("profiles:my_profile"),
        )
    return profile


def reject_verification(*, admin, provider_profile, note):
    from accounts.services import ensure_staff_user
    from django.core.exceptions import ValidationError
    from django.urls import reverse
    from notifications.models import Notification
    from notifications.services import notify_user

    ensure_staff_user(admin)
    reason_text = (note or "").strip()
    if not reason_text:
        raise ValidationError(_("سبب الرفض مطلوب."))
    if len(reason_text) > 1000:
        raise ValidationError(_("سبب الرفض طويل جداً (الحد الأقصى 1000 حرف)."))
    with transaction.atomic():
        profile = ProviderProfile.objects.select_for_update().select_related("user").get(
            pk=provider_profile.pk
        )
        profile.verification_status = ProviderProfile.VerificationStatus.REJECTED
        profile.verified_at = None
        profile.verification_note = reason_text
        profile.save(update_fields=[
            "verification_status", "verified_at", "verification_note", "updated_at",
        ])
        notify_user(
            user=profile.user,
            kind=Notification.Kind.SYSTEM,
            title=str(_("تم رفض طلب التوثيق")),
            body=reason_text,
            url=reverse("profiles:my_profile"),
        )
    return profile


def normalize_media_path(path):
    import posixpath
    return posixpath.normpath("/" + str(path).replace("\\", "/")).lstrip("/")


def is_verification_path(path):
    normalized = normalize_media_path(path)
    return normalized == "profiles/verification" or normalized.startswith("profiles/verification/")


def user_can_view_private_file(user, path):
    from accounts.services import is_user_suspended

    if (
        not user
        or not getattr(user, "is_authenticated", False)
        or not user.is_active
        or is_user_suspended(user)
    ):
        return False
    if user.is_staff or user.is_superuser:
        return is_verification_path(path)
    profile = getattr(user, "provider_profile", None)
    if not profile:
        return False
    normalized = normalize_media_path(path)
    if not normalized.startswith("profiles/verification/"):
        return False
    owned = {
        normalize_media_path(name)
        for name in (profile.id_document.name, profile.diploma_document.name)
        if name
    }
    return normalized in owned
