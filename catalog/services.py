from django.utils.translation import gettext_lazy as _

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

HOW_IT_WORKS_TEXT = _(
    "انشر طلبك، ثم قارن العروض، ثم اختر مقدم الخدمة وقيّمه بعد انتهاء العمل."
)


def get_home_professions():
    return [
        {"key": key, "label": label, "icon": icon}
        for key, label, icon in HOME_PROFESSIONS
    ]


def get_how_it_works_text():
    return HOW_IT_WORKS_TEXT


def get_top_providers():
    return []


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
