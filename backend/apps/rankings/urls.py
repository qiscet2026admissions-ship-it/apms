from django.urls import path

from . import views

app_name = "rankings"

urlpatterns = [path("rankings/", views.index, name="index")]
