from django.conf.urls.i18n import set_language
from django.contrib import admin
from django.urls import include, path, re_path

from profiles.views import media_view
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("health/", views.health, name="health"),
    path("privacy/", views.privacy_policy, name="privacy_policy"),
    path("style-guide/", views.style_guide, name="style_guide"),
    path("accounts/", include("accounts.urls")),
    path("profiles/", include("profiles.urls")),
    path("requests/", include("requests_offers.urls")),
    path("messages/", include("messaging.urls")),
    path("notifications/", include("notifications.urls")),
    path("reviews/", include("reviews.urls")),
    path("i18n/setlang/", set_language, name="set_language"),
    path("dashboard/", include("dashboard.urls")),
    path("admin/", admin.site.urls),
    re_path(r"^media/(?P<path>.*)$", media_view),
]
