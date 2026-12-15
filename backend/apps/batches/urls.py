from django.urls import path

from . import views

app_name = "batches"

urlpatterns = [
    path("mentors/", views.mentor_assignment, name="mentor_assignment"),
    path("mentors/<int:pk>/replace/", views.replace_mentor, name="replace_mentor"),
    path("batches/", views.formation_index, name="formation"),
    path("batches/section/<int:pk>/", views.board, name="board"),
    path("batches/<int:pk>/edit/", views.batch_edit, name="edit"),
    path("batches/<int:pk>/leader/", views.batch_set_leader, name="set_leader"),
    path("batches/<int:pk>/transfer/", views.batch_transfer, name="transfer"),
    path("batches/<int:pk>/reassign/", views.batch_reassign, name="reassign"),
    path("batches/changes/<int:pk>/decide/", views.batch_change_decision, name="decide_change"),
]
