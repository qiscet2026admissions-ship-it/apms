from django.urls import path

from . import views

app_name = "evaluations"

urlpatterns = [
    path("evaluations/", views.worklist, name="list"),
    path("evaluations/review/<int:review_id>/", views.progress, name="progress"),
    path("evaluations/review/<int:review_id>/remind/", views.remind_overdue, name="remind"),
    path("evaluations/<int:review_id>/<int:batch_id>/<str:kind>/", views.evaluation_form, name="form"),
]
