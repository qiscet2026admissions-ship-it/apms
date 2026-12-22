from django.urls import path

from . import correction_views, views

app_name = "batches"

urlpatterns = [
    path("mentors/", views.mentor_assignment, name="mentor_assignment"),
    path("coordinators/", views.coordinators, name="coordinators"),
    path("mentors/<int:pk>/replace/", views.replace_mentor, name="replace_mentor"),
    path("batches/", views.formation_index, name="formation"),
    path("batches/changes/", views.change_index, name="changes"),
    path("batches/export/", views.export_index, name="export"),
    path("batches/section/setup/<int:year>/<int:branch>/<int:section>/", views.section_setup, name="section_setup"),
    path("batches/section/<int:pk>/", views.board, name="board"),
    path("batches/<int:pk>/edit/", views.batch_edit, name="edit"),
    path("batches/<int:pk>/leader/", views.batch_set_leader, name="set_leader"),
    path("batches/<int:pk>/transfer/", views.batch_transfer, name="transfer"),
    path("batches/<int:pk>/students/add/", views.batch_add_student, name="add_student"),
    path("batches/<int:pk>/students/quick-add/", views.batch_quick_add, name="quick_add"),
    path("batches/<int:pk>/students/find/", views.batch_find_action, name="find_action"),
    path("batches/<int:pk>/students/remove/", views.batch_remove_student, name="remove_student"),
    path("batches/<int:pk>/reassign/", views.batch_reassign, name="reassign"),
    path("batches/<int:pk>/correct/mentor/", correction_views.mentor, name="admin_mentor"),
    path("batches/<int:pk>/correct/leader/", correction_views.leader, name="admin_leader"),
    path("batches/<int:pk>/correct/move/", correction_views.move, name="admin_move"),
    path("batches/changes/<int:pk>/decide/", views.batch_change_decision, name="decide_change"),
    path("batches/changes/<int:pk>/withdraw/", views.batch_change_withdraw, name="withdraw_change"),
    path("batches/changes/<int:pk>/remind/", views.batch_change_remind, name="remind_change"),
]
