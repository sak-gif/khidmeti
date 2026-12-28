from django.urls import path
from . import views

app_name = "requests_offers"

urlpatterns = [
    path("", views.request_list_view, name="list"),
    path("new/", views.request_create_view, name="create"),
    path("<int:pk>/", views.request_detail_view, name="detail"),
    path("<int:pk>/cancel/", views.request_cancel_view, name="cancel"),
    path("<int:pk>/offers/", views.offer_create_view, name="offer_create"),
    path("offers/<int:offer_id>/edit/", views.offer_edit_view, name="offer_edit"),
    path("offers/<int:offer_id>/accept/", views.offer_accept_view, name="offer_accept"),
    path("missions/<int:pk>/", views.mission_detail_view, name="mission_detail"),
    path("missions/<int:pk>/<str:action>/", views.mission_action_view, name="mission_action"),
]
