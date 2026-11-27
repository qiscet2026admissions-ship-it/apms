from django.urls import path

from . import views, views_schedule

app_name = "reviews"

urlpatterns = [
    path("reviews/", views.review_list, name="list"),
    path("reviews/<int:pk>/", views.review_detail, name="detail"),
    path("reviews/<int:pk>/publish/", views_schedule.publish, name="publish"),
    path("reviews/sessions/", views_schedule.sessions, name="sessions"),
    path("reviews/reviewers/", views_schedule.reviewer_assignment, name="reviewer_assignment"),
]
