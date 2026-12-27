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

HOW_IT_WORKS_TEXT = _(
    "انشر طلبك، ثم قارن العروض، ثم اختر مقدم الخدمة وقيّمه بعد انتهاء العمل."
)

MAURITANIA_CITIES = [
    ("nouakchott", "نواكشوط", 18.0735, -15.9582),
    ("nouadhibou", "نواذيبو", 20.9333, -17.0333),
    ("rosso", "روصو", 16.5138, -15.8050),
    ("kaedi", "كيهيدي", 16.1500, -13.5000),
    ("zouerate", "ازويرات", 22.7187, -12.4525),
    ("atar", "أطار", 20.5169, -13.0499),
    ("selibaby", "سيليبابي", 15.1589, -12.1829),
    ("kiffa", "كيفة", 16.6166, -11.4045),
    ("aleg", "ألاك", 17.0531, -13.9131),
    ("tidjikja", "تجكجة", 18.5564, -11.4271),
    ("nema", "النعمة", 16.6162, -7.2535),
    ("aioun", "العيون", 16.6614, -9.6149),
    ("akjoujt", "أكجوجت", 19.7466, -14.3853),
]

NOUAKCHOTT_MOUGHATAAS = [
    ("tevragh-zeina", "تفرغ زينة"),
    ("toujounine", "توجنين"),
    ("ksar", "لكصر"),
    ("teyarett", "تيارت"),
    ("dar-naim", "دار النعيم"),
    ("arafat", "عرفات"),
    ("el-mina", "الميناء"),
    ("riad", "الرياض"),
    ("sebkha", "السبخة"),
]

CATEGORY_SEED = [
    ("building", "البناء والحرف", "hammer", [
        ("masonry", "بناء"), ("plumbing", "سباكة"), ("electricity", "كهرباء"),
        ("painting", "دهان"), ("carpentry", "نجارة"), ("welding", "حدادة"), ("tiling", "تبليط"),
    ]),
    ("home", "خدمات منزلية", "broom", [
        ("cleaning", "تنظيف"), ("cooking", "طبخ"), ("childcare", "رعاية أطفال"),
        ("gardening", "بستنة"), ("moving", "نقل أثاث"),
    ]),
    ("repair", "الإصلاح والصيانة", "wrench", [
        ("mechanics", "ميكانيك"), ("air_conditioning", "تكييف"),
        ("appliances", "إصلاح أجهزة"), ("phones", "إصلاح هواتف"), ("computers", "إصلاح حواسيب"),
    ]),
    ("digital", "الخدمات الرقمية", "code", [
        ("programming", "برمجة"), ("design", "تصميم"), ("photography", "تصوير"),
        ("video", "مونتاج فيديو"), ("marketing", "تسويق"),
    ]),
    ("professional", "خدمات مهنية", "list", [
        ("translation", "ترجمة"), ("accounting", "محاسبة"),
        ("tutoring", "دروس خصوصية"), ("consulting", "استشارات"),
    ]),
    ("local", "مهن وخدمات محلية", "scissors", [
        ("tailoring", "خياطة"), ("dyeing", "صباغة"), ("henna", "حناء"),
        ("hairdressing", "تصفيف الشعر"), ("event_cooking", "طبخ مناسبات"),
        ("transport", "نقل"), ("water_delivery", "توصيل ماء"),
        ("solar", "تركيب طاقة شمسية"),
    ]),
]


def get_home_professions():
    active = list(
        Profession.objects.filter(is_active=True).order_by("order", "name")[:9]
    )
    if active:
        return [
            {"key": p.slug, "label": p.name, "icon": p.icon or ICON_BY_SLUG.get(p.slug, "list")}
            for p in active
        ]
    return [{"key": key, "label": label, "icon": icon} for key, label, icon in HOME_PROFESSIONS]


def get_how_it_works_text():
    return HOW_IT_WORKS_TEXT


def get_top_providers():
    from profiles.models import ProviderProfile

    return list(
        ProviderProfile.objects.select_related("user", "city")
        .prefetch_related("professions")
        .filter(verification_status=ProviderProfile.VerificationStatus.VERIFIED)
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
    for order, (slug, name, icon, professions) in enumerate(CATEGORY_SEED, start=1):
        category, _ = Category.objects.update_or_create(
            slug=slug,
            defaults={"name": name, "icon": icon, "order": order, "is_active": True},
        )
        for p_order, (p_slug, p_name) in enumerate(professions, start=1):
            Profession.objects.update_or_create(
                slug=p_slug,
                defaults={
                    "category": category,
                    "name": p_name,
                    "icon": ICON_BY_SLUG.get(p_slug, icon),
                    "order": p_order,
                    "is_active": True,
                },
            )

    for slug, name, lat, lon in MAURITANIA_CITIES:
        City.objects.update_or_create(
            slug=slug,
            defaults={"name": name, "latitude": lat, "longitude": lon, "is_active": True},
        )

    nouakchott = City.objects.get(slug="nouakchott")
    for slug, name in NOUAKCHOTT_MOUGHATAAS:
        Moughataa.objects.update_or_create(
            city=nouakchott,
            slug=slug,
            defaults={"name": name},
        )
