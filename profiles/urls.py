from django.urls import path

from . import views

app_name = "profiles"

urlpatterns = [
    path("search/", views.search_providers_view, name="search"),
    path("favorite/<int:provider_id>/", views.toggle_favorite_view, name="toggle_favorite"),
]
