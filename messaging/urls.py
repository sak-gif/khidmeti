from django.urls import path

from . import views

app_name = "messaging"

urlpatterns = [
    path("", views.conversation_list_view, name="list"),
    path("<int:pk>/", views.conversation_detail_view, name="detail"),
    path("mission/<int:mission_id>/", views.conversation_from_mission_view, name="from_mission"),
]
