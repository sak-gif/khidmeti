from django.conf import settings
from django.conf.urls.i18n import set_language
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path

from profiles.views import protected_verification_file_view
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("style-guide/", views.style_guide, name="style_guide"),
    path("accounts/", include("accounts.urls")),
    path("profiles/", include("profiles.urls")),
    path("requests/", include("requests_offers.urls")),
    path("i18n/setlang/", set_language, name="set_language"),
    path("admin/", admin.site.urls),
]

urlpatterns += [re_path(r"^media/(?P<path>profiles/verification/.+)$", protected_verification_file_view)]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
