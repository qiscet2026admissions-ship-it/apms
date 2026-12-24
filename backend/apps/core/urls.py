from django.urls import path

from . import lockdown_views, views

app_name = "core"

urlpatterns = [
    path("updates/", views.updates, name="updates"),
    path("not-built/", views.not_built, name="not_built"),
    path("backups/", views.backups, name="backups"),
    path("backups/<str:name>/restore/", views.restore_backup, name="restore"),
    path("lockdown/", lockdown_views.page, name="lockdown"),
]
