from django.utils.translation import gettext_lazy as _

HOME_PROFESSIONS = (
    ("plumbing", _("السباكة"), "water"),
    ("electricity", _("الكهرباء"), "bolt"),
    ("carpentry", _("النجارة"), "hammer"),
    ("painting", _("الدهان"), "brush"),
    ("air_conditioning", _("التكييف"), "snowflake"),
    ("mechanics", _("الميكانيكا"), "wrench"),
    ("cleaning", _("التنظيف"), "broom"),
    ("tailoring", _("الخياطة"), "scissors"),
    ("development", _("تطوير المواقع"), "code"),
)

HOW_IT_WORKS_STEPS = (
    (_("انشر طلبك"), _("اكتب ما تحتاجه وموقعك والميزانية التقريبية في دقائق.")),
    (_("استقبل العروض"), _("يتواصل معك مزوّدون من منطقتك بأسعار واضحة.")),
    (_("اختر العرض المناسب"), _("قارن الأسعار والتقييمات وتحدّث مع المزوّد مباشرة.")),
    (_("أنهِ المهمة وقَيّم"), _("بعد إتمام العمل وتأكيد الدفع، تقيّم الخدمة لتساعد الآخرين.")),
)


def get_home_professions():
    return [
        {"key": key, "label": label, "icon": icon}
        for key, label, icon in HOME_PROFESSIONS
    ]


def get_how_it_works_steps():
    return [{"title": title, "text": text} for title, text in HOW_IT_WORKS_STEPS]


def get_top_providers():
    return []


def get_home_copy():
    return {
        "choose_profession": _("اختر المهنة"),
        "all_professions": _("عرض كل المهن"),
        "search_placeholder": _("ابحث عن مهنة أو خدمة..."),
        "search_button": _("بحث"),
        "post_request": _("انشر طلبك"),
        "how_it_works": _("كيف تعمل خدمتي؟"),
        "top_providers": _("أفضل المزوّدين"),
        "no_providers_title": _("لا يوجد مزوّدون بعد"),
        "no_providers_text": _("سيظهر المزوّدون المعتمدون هنا قريباً."),
    }
