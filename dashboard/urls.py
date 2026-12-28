from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.dashboard_home, name="index"),
    path("users/", views.user_list, name="user_list"),
    path("users/<int:pk>/", views.user_detail, name="user_detail"),
    path("users/<int:pk>/warn/", views.user_warn, name="user_warn"),
    path("users/<int:pk>/suspend/", views.user_suspend, name="user_suspend"),
    path("users/<int:pk>/unsuspend/", views.user_unsuspend, name="user_unsuspend"),
    path("users/<int:pk>/reset-password/", views.user_reset_password, name="user_reset_password"),
    path("users/<int:pk>/delete/", views.user_delete, name="user_delete"),
    path("users/<int:pk>/deletion-request/<int:req_id>/", views.user_deletion_request_action, name="user_deletion_request_action"),
    path("categories/", views.category_list, name="category_list"),
    path("categories/create/", views.category_create, name="category_create"),
    path("categories/<int:pk>/update/", views.category_update, name="category_update"),
    path("categories/<int:pk>/toggle/", views.category_toggle, name="category_toggle"),
    path("categories/<int:category_id>/professions/create/", views.profession_create, name="profession_create"),
    path("professions/<int:pk>/update/", views.profession_update, name="profession_update"),
    path("professions/<int:pk>/toggle/", views.profession_toggle, name="profession_toggle"),
    path("requests/", views.request_list, name="request_list"),
    path("requests/<int:pk>/cancel/", views.request_cancel, name="request_cancel"),
    path("verifications/", views.verification_list, name="verification_list"),
    path("verifications/<int:pk>/", views.verification_detail, name="verification_detail"),
    path("verifications/<int:pk>/approve/", views.verification_approve, name="verification_approve"),
    path("verifications/<int:pk>/reject/", views.verification_reject, name="verification_reject"),
    path("disputes/", views.dispute_list, name="dispute_list"),
    path("disputes/<int:pk>/", views.dispute_detail, name="dispute_detail"),
    path("disputes/<int:pk>/resolve/", views.dispute_resolve, name="dispute_resolve"),
    path("reports/", views.report_list, name="report_list"),
    path("reports/<int:pk>/", views.report_detail, name="report_detail"),
    path("reports/<int:pk>/handle/", views.report_handle, name="report_handle"),
]
