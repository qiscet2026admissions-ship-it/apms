from django.urls import path

from . import views

app_name = "announcements"

urlpatterns = [
    path("announcements/", views.announcement_list, name="list"),
    path("announcements/new/", views.announcement_form, name="create"),
    path("announcements/<int:pk>/", views.announcement_detail, name="detail"),
    path("announcements/<int:pk>/edit/", views.announcement_form, name="edit"),
    path("announcements/<int:pk>/delete/", views.announcement_delete, name="delete"),
]
