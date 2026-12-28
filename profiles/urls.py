from django.urls import path

from . import views

app_name = "profiles"

urlpatterns = [
    path("search/", views.search_providers_view, name="search"),
    path("me/", views.my_profile_view, name="my_profile"),
    path("me/gallery/add/", views.gallery_add_view, name="gallery_add"),
    path("me/gallery/<int:item_id>/delete/", views.gallery_delete_view, name="gallery_delete"),
    path("me/verification/", views.verification_submit_view, name="verification_submit"),
    path("<int:pk>/", views.provider_detail_view, name="detail"),
    path("favorite/<int:provider_id>/", views.toggle_favorite_view, name="toggle_favorite"),
]
