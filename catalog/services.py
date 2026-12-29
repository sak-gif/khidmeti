from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from .models import Category, City, Moughataa, Profession

HOME_PROFESSIONS = (
    ("plumbing", _("سباكة"), "water"),
    ("electricity", _("كهرباء"), "bolt"),
    ("painting", _("دهان"), "brush"),
    ("carpentry", _("نجارة"), "hammer"),
    ("air_conditioning", _("تكييف"), "snowflake"),
    ("mechanics", _("ميكانيك"), "wrench"),
    ("tailoring", _("خياطة"), "scissors"),
    ("cleaning", _("تنظيف"), "broom"),
    ("programming", _("برمجة"), "code"),
)

ICON_BY_SLUG = {key: icon for key, _, icon in HOME_PROFESSIONS}
ICON_BY_SLUG["design"] = "design"

HOW_IT_WORKS_TEXT = _(
    "انشر طلبك، ثم قارن العروض، ثم اختر مقدم الخدمة وقيّمه بعد انتهاء العمل."
)

MAURITANIA_CITIES = [
    ("nouakchott", "نواكشوط", "Nouakchott", 18.0735, -15.9582),
    ("nouadhibou", "نواذيبو", "Nouadhibou", 20.9333, -17.0333),
    ("rosso", "روصو", "Rosso", 16.5138, -15.8050),
    ("kaedi", "كيهيدي", "Kaédi", 16.1500, -13.5000),
    ("zouerate", "ازويرات", "Zouerate", 22.7187, -12.4525),
    ("atar", "أطار", "Atar", 20.5169, -13.0499),
    ("selibaby", "سيليبابي", "Sélibaby", 15.1589, -12.1829),
    ("kiffa", "كيفة", "Kiffa", 16.6166, -11.4045),
    ("aleg", "ألاك", "Aleg", 17.0531, -13.9131),
    ("tidjikja", "تجكجة", "Tidjikja", 18.5564, -11.4271),
    ("nema", "النعمة", "Néma", 16.6162, -7.2535),
    ("aioun", "العيون", "Aïoun", 16.6614, -9.6149),
    ("akjoujt", "أكجوجت", "Akjoujt", 19.7466, -14.3853),
]

NOUAKCHOTT_MOUGHATAAS = [
    ("tevragh-zeina", "تفرغ زينة", "Tevragh Zeina"),
    ("toujounine", "توجنين", "Toujounine"),
    ("ksar", "لكصر", "Ksar"),
    ("teyarett", "تيارت", "Teyarett"),
    ("dar-naim", "دار النعيم", "Dar Naïm"),
    ("arafat", "عرفات", "Arafat"),
    ("el-mina", "الميناء", "El Mina"),
    ("riad", "الرياض", "Riyad"),
    ("sebkha", "السبخة", "Sebkha"),
]

CATEGORY_SEED = [
    ("building", "البناء والحرف", "Bâtiment et artisanat", "hammer", [
        ("masonry", "بناء", "Maçonnerie"), ("plumbing", "سباكة", "Plomberie"), ("electricity", "كهرباء", "Électricité"),
        ("painting", "دهان", "Peinture"), ("carpentry", "نجارة", "Menuiserie"), ("welding", "حدادة", "Soudure"), ("tiling", "تبليط", "Carrelage"),
    ]),
    ("home", "خدمات منزلية", "Services à domicile", "broom", [
        ("cleaning", "تنظيف", "Nettoyage"), ("cooking", "طبخ", "Cuisine"), ("childcare", "رعاية أطفال", "Garde d'enfants"),
        ("gardening", "بستنة", "Jardinage"), ("moving", "نقل أثاث", "Déménagement"),
    ]),
    ("repair", "الإصلاح والصيانة", "Réparation et maintenance", "wrench", [
        ("mechanics", "ميكانيك", "Mécanique"), ("air_conditioning", "تكييف", "Climatisation"),
        ("appliances", "إصلاح أجهزة", "Réparation d'appareils"), ("phones", "إصلاح هواتف", "Réparation de téléphones"), ("computers", "إصلاح حواسيب", "Réparation d'ordinateurs"),
    ]),
    ("digital", "الخدمات الرقمية", "Services numériques", "code", [
        ("programming", "برمجة", "Programmation"), ("design", "تصميم", "Design"), ("photography", "تصوير", "Photographie"),
        ("video", "مونتاج فيديو", "Montage vidéo"), ("marketing", "تسويق", "Marketing"),
    ]),
    ("professional", "خدمات مهنية", "Services professionnels", "list", [
        ("translation", "ترجمة", "Traduction"), ("accounting", "محاسبة", "Comptabilité"),
        ("tutoring", "دروس خصوصية", "Cours particuliers"), ("consulting", "استشارات", "Conseil"),
    ]),
    ("local", "مهن وخدمات محلية", "Métiers et services locaux", "scissors", [
        ("tailoring", "خياطة", "Couture"), ("dyeing", "صباغة", "Teinture"), ("henna", "حناء", "Henné"),
        ("hairdressing", "تصفيف الشعر", "Coiffure"), ("event_cooking", "طبخ مناسبات", "Cuisine événementielle"),
        ("transport", "نقل", "Transport"), ("water_delivery", "توصيل ماء", "Livraison d'eau"),
        ("solar", "تركيب طاقة شمسية", "Installation solaire"),
    ]),
]


def get_home_professions():
    active = list(
        Profession.objects.filter(is_active=True, category__is_active=True).order_by("order", "name")[:9]
    )
    if active:
        return [
            {"key": p.slug, "label": p.display_name, "icon": ICON_BY_SLUG[p.slug] if p.slug == "design" else (p.icon or ICON_BY_SLUG.get(p.slug, "list"))}
            for p in active
        ]
    from django.utils.translation import get_language
    lang = (get_language() or "")
    if lang.startswith("fr"):
        # fallback labels from seeded FR names
        fr = {p[0]: p[2] for cat in CATEGORY_SEED for p in cat[4]}
        return [{"key": key, "label": fr.get(key, str(label)), "icon": icon} for key, label, icon in HOME_PROFESSIONS]
    return [{"key": key, "label": str(label), "icon": icon} for key, label, icon in HOME_PROFESSIONS]


def get_how_it_works_text():
    return HOW_IT_WORKS_TEXT


def get_top_providers():
    from accounts.models import User
    from accounts.services import active_suspension_q
    from profiles.models import ProviderProfile

    suspended_ids = User.objects.filter(active_suspension_q()).values("pk")
    return list(
        ProviderProfile.objects.select_related("user", "city")
        .prefetch_related("professions")
        .filter(
            verification_status=ProviderProfile.VerificationStatus.VERIFIED,
            user__is_active=True,
        )
        .exclude(user_id__in=suspended_ids)
        .order_by("-updated_at")[:6]
    )


def get_home_copy():
    return {
        "choose_profession": _("اختر المهنة"),
        "all_professions": _("عرض كل المهن"),
        "search_placeholder": _("ابحث عن مهنة أو خدمة"),
        "post_request": _("انشر طلبك"),
        "how_it_works": _("كيف تعمل خدمتي؟"),
        "top_providers": _("أفضل المزوّدين"),
        "no_providers_title": _("لا يوجد مزوّدون بعد"),
        "no_providers_text": _("سيظهر المزوّدون المعتمدون هنا قريباً."),
    }


def seed_catalog():
    for order, (slug, name, name_fr, icon, professions) in enumerate(CATEGORY_SEED, start=1):
        category, _ = Category.objects.update_or_create(
            slug=slug,
            defaults={"name": name, "name_fr": name_fr, "icon": icon, "order": order, "is_active": True},
        )
        for p_order, (p_slug, p_name, p_name_fr) in enumerate(professions, start=1):
            Profession.objects.update_or_create(
                slug=p_slug,
                defaults={
                    "category": category,
                    "name": p_name,
                    "name_fr": p_name_fr,
                    "icon": ICON_BY_SLUG.get(p_slug, icon),
                    "order": p_order,
                    "is_active": True,
                },
            )

    for slug, name, name_fr, lat, lon in MAURITANIA_CITIES:
        City.objects.update_or_create(
            slug=slug,
            defaults={"name": name, "name_fr": name_fr, "latitude": lat, "longitude": lon, "is_active": True},
        )

    nouakchott = City.objects.get(slug="nouakchott")
    for slug, name, name_fr in NOUAKCHOTT_MOUGHATAAS:
        Moughataa.objects.update_or_create(
            city=nouakchott,
            slug=slug,
            defaults={"name": name, "name_fr": name_fr},
        )


def _unique_slug(model, name, *, exclude_pk=None):
    from django.utils.text import slugify

    base = slugify(name, allow_unicode=True)[:120] or "item"
    candidate = base
    i = 2
    qs = model.objects.all()
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    while qs.filter(slug=candidate).exists():
        suffix = f"-{i}"
        candidate = f"{base[:140 - len(suffix)]}{suffix}"
        i += 1
    return candidate


def _clean_category_name(name):
    text = (name or "").strip()
    if not text:
        raise ValidationError(_("اسم التصنيف مطلوب."))
    if len(text) > 120:
        raise ValidationError(_("اسم التصنيف طويل جداً (الحد الأقصى 120 حرف)."))
    return text


def _clean_order(order):
    try:
        value = int(order or 0)
    except (TypeError, ValueError):
        raise ValidationError(_("قيمة الترتيب غير صالحة."))
    if value < 0:
        raise ValidationError(_("قيمة الترتيب غير صالحة."))
    return value


def create_category(*, admin, name, icon="", order=0, is_active=True):
    from accounts.services import ensure_staff_user

    ensure_staff_user(admin)
    clean_name = _clean_category_name(name)
    if Category.objects.filter(name=clean_name).exists():
        raise ValidationError(_("يوجد تصنيف بهذا الاسم بالفعل."))
    return Category.objects.create(
        name=clean_name,
        slug=_unique_slug(Category, clean_name),
        icon=(icon or "").strip()[:50],
        order=_clean_order(order),
        is_active=bool(is_active),
    )


@transaction.atomic
def update_category(*, admin, category, name=None, icon=None, order=None, is_active=None):
    from accounts.services import ensure_staff_user

    ensure_staff_user(admin)
    obj = Category.objects.select_for_update().get(pk=category.pk)
    if name is not None:
        clean_name = _clean_category_name(name)
        if Category.objects.exclude(pk=obj.pk).filter(name=clean_name).exists():
            raise ValidationError(_("يوجد تصنيف بهذا الاسم بالفعل."))
        obj.name = clean_name
    if icon is not None:
        obj.icon = icon.strip()[:50]
    if order is not None:
        obj.order = _clean_order(order)
    if is_active is not None:
        obj.is_active = bool(is_active)
    if not obj.slug:
        obj.slug = _unique_slug(Category, obj.name, exclude_pk=obj.pk)
    obj.save()
    return obj


def set_category_active(*, admin, category, is_active):
    from accounts.services import ensure_staff_user

    ensure_staff_user(admin)
    return update_category(admin=admin, category=category, is_active=is_active)


def create_profession(*, admin, category, name, icon="", order=0, is_active=True):
    from accounts.services import ensure_staff_user

    ensure_staff_user(admin)
    clean_name = _clean_category_name(name)
    if Profession.objects.filter(category=category, name=clean_name).exists():
        raise ValidationError(_("توجد مهنة بهذا الاسم في هذا التصنيف بالفعل."))
    return Profession.objects.create(
        category=category,
        name=clean_name,
        slug=_unique_slug(Profession, clean_name),
        icon=(icon or "").strip()[:50],
        order=_clean_order(order),
        is_active=bool(is_active),
    )


@transaction.atomic
def update_profession(*, admin, profession, name=None, icon=None, order=None, is_active=None, category=None):
    from accounts.services import ensure_staff_user

    ensure_staff_user(admin)
    obj = Profession.objects.select_for_update().get(pk=profession.pk)
    cat = category if category is not None else obj.category
    if name is not None:
        clean_name = _clean_category_name(name)
        if Profession.objects.exclude(pk=obj.pk).filter(category=cat, name=clean_name).exists():
            raise ValidationError(_("توجد مهنة بهذا الاسم في هذا التصنيف بالفعل."))
        obj.name = clean_name
    if category is not None:
        obj.category = category
    if icon is not None:
        obj.icon = icon.strip()[:50]
    if order is not None:
        obj.order = _clean_order(order)
    if is_active is not None:
        obj.is_active = bool(is_active)
    if not obj.slug:
        obj.slug = _unique_slug(Profession, obj.name, exclude_pk=obj.pk)
    obj.save()
    return obj


def set_profession_active(*, admin, profession, is_active):
    from accounts.services import ensure_staff_user

    ensure_staff_user(admin)
    return update_profession(admin=admin, profession=profession, is_active=is_active)
