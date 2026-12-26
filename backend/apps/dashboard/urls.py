from django.urls import path

from . import chairman_views, hod_views, views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/batches/", views.head_batches, name="head_batches"),
    path("dashboard/remind/", views.remind, name="remind"),
    path("dashboard/remind-mentors/", views.remind_mentors, name="remind_mentors"),
    path("dashboard/find-person/", views.find_person, name="find_person"),
    path("hod/export/", hod_views.export, name="hod_export"),
    path("hod/branches/<int:pk>/", hod_views.branch, name="branch"),
    path("hod/mentors/", hod_views.mentors, name="hod_mentors"),
    path("hod/sections/<int:pk>/", hod_views.section, name="hod_section"),
    path("hod/search/", hod_views.search, name="hod_search"),
    path("chairman/", chairman_views.home, name="chairman"),
    path("chairman/projects/", chairman_views.projects, name="chairman_projects"),
    path("chairman/projects/<int:pk>/", chairman_views.project, name="chairman_project"),
]
