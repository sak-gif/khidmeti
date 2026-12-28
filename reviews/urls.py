from django.urls import path

from . import views

app_name = "reviews"

urlpatterns = [
    path("missions/<int:mission_id>/rate/", views.submit_review_view, name="submit"),
    path("<int:review_id>/reply/", views.reply_review_view, name="reply"),
    path("<int:review_id>/report/", views.report_review_view, name="report"),
]
