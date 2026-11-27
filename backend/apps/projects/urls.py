from django.urls import path

from . import views

app_name = "projects"

urlpatterns = [
    path("projects/", views.project_list, name="list"),
    path("projects/mine/", views.my_project, name="mine"),
    path("projects/<int:pk>/", views.project_detail, name="detail"),
    path("milestones/<int:pk>/extend/", views.global_extension, name="extend"),
]
