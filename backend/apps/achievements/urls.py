from django.urls import path

from . import views

app_name = "achievements"

urlpatterns = [
    path("", views.list_page, name="list"),
    path("report/<slug:slug>/", views.report, name="report"),
    path("new/", views.new, name="new"),
    path("outside/", views.outside_list, name="outside"),
    path("outside/new/", views.outside_new, name="outside_new"),
    path("outside/<int:pk>/edit/", views.outside_edit, name="outside_edit"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/edit/", views.edit, name="edit"),
]
