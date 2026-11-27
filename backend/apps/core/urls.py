from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("updates/", views.updates, name="updates"),
    path("not-built/", views.not_built, name="not_built"),
    path("backups/", views.backups, name="backups"),
]
