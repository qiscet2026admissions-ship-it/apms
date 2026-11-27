from django.urls import path

from . import views

app_name = "batches"

urlpatterns = [
    path("mentors/", views.mentor_assignment, name="mentor_assignment"),
    path("mentors/<int:pk>/replace/", views.replace_mentor, name="replace_mentor"),
    path("batches/", views.formation_index, name="formation"),
    path("batches/section/<int:pk>/", views.board, name="board"),
    path("batches/<int:pk>/edit/", views.batch_edit, name="edit"),
]
