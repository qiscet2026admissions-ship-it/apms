from django.urls import path

from . import hod_views, views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/batches/", views.head_batches, name="head_batches"),
    path("dashboard/remind/", views.remind, name="remind"),
    path("hod/export/", hod_views.export, name="hod_export"),
    path("hod/mentors/", hod_views.mentors, name="hod_mentors"),
    path("hod/sections/<int:pk>/", hod_views.section, name="hod_section"),
    path("hod/search/", hod_views.search, name="hod_search"),
]
