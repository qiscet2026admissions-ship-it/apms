from django.urls import path

from . import views

app_name = "disputes"

urlpatterns = [
    path("issues/", views.challenge_list, name="list"),
    path("issues/<int:pk>/", views.challenge_detail, name="detail"),
    path("issues/raise/<int:project_id>/", views.raise_challenge, name="raise"),
]
