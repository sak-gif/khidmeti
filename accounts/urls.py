from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register_view, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("me/", views.profile_view, name="profile"),
    path("me/mode/", views.switch_mode_view, name="switch_mode"),
    path("me/privacy/", views.privacy_center_view, name="privacy_center"),
    path("me/privacy/info/", views.update_personal_info_view, name="update_personal_info"),
    path("me/privacy/export/", views.export_my_data_view, name="export_my_data"),
    path("me/privacy/delete-request/", views.request_deletion_view, name="request_deletion"),
    path("me/privacy/delete-cancel/", views.cancel_deletion_view, name="cancel_deletion"),
]
