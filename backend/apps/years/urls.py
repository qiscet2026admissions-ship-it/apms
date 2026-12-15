from django.urls import path

from . import views

app_name = "years"

urlpatterns = [
    path("academic-years/", views.year_list, name="list"),
    path("academic-years/<int:pk>/", views.year_detail, name="detail"),
    path("academic-years/<int:pk>/activate/", views.year_activate, name="activate"),
    path("academic-years/<int:pk>/action/", views.year_action, name="action"),
    path("semester-setup/", views.semester_setup, name="semester_setup"),
    path("semesters/<int:pk>/closure/", views.semester_closure, name="closure"),
    path(
        "semesters/<int:pk>/milestones/<int:definition_id>/deliverables/",
        views.milestone_deliverables,
        name="deliverables",
    ),
    path("semesters/<int:pk>/<str:tab>/", views.semester_config, name="semester"),
]
