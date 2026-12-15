from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/batches/", views.head_batches, name="head_batches"),
    path("dashboard/remind/", views.remind, name="remind"),
]
