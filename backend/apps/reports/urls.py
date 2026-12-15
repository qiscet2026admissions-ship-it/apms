from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("reports/", views.index, name="index"),
    path("reports/deliverables/", views.deliverables_report, name="deliverables"),
    path("reports/projects/<int:semester_id>/", views.projects_report, name="projects"),
    path("reports/review/<int:review_id>/", views.review_report, name="review"),
    path("reports/progress/<int:semester_id>/", views.progress_report, name="progress"),
    path("reports/mentors/<int:semester_id>/", views.mentors_report, name="mentors"),
    path("reports/titles/", views.titles_report, name="titles"),
    path("reports/users/<str:kind>/", views.users_report, name="users"),
]
