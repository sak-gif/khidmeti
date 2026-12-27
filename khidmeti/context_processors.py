from django.utils.translation import gettext_lazy as _


def site_context(request):
    return {
        "site_city": _("نواكشوط، تفرغ زينة"),
    }
