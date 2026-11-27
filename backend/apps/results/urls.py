from django.urls import path

from . import views

app_name = "results"

urlpatterns = [
    path("results/", views.release_page, name="release"),
    path("results/<int:review_id>/project/<int:project_id>/print/", views.print_results, name="print"),
]
