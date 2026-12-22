from django.urls import path

from . import correction_views, views

app_name = "academics"

urlpatterns = [
    path("master-data/", views.master_data, name="master_data"),
    path("master-data/<str:kind>/add/", views.master_form, name="master_add"),
    path("master-data/<str:kind>/<int:pk>/", views.master_form, name="master_edit"),
    path("master-data/<str:kind>/<int:pk>/toggle/", views.master_toggle, name="master_toggle"),
    path("master-data/<str:kind>/<int:pk>/delete/", views.master_delete, name="master_delete"),
    path("students/", views.student_list, name="student_list"),
    path("students/photos/", views.student_photos, name="photos"),
    path("students/<int:pk>/photo/remove/", views.remove_student_photo, name="photo_remove"),
    path("students/add/", views.student_create, name="student_create"),
    path("students/<int:pk>/", views.student_edit, name="student_edit"),
    path("students/<int:pk>/status/", views.student_status, name="student_status"),
    path("students/<int:pk>/correct/", correction_views.student_index, name="student_correct"),
    path("students/<int:pk>/correct/roll/", correction_views.student_roll, name="student_roll"),
    path("students/<int:pk>/correct/branch/", correction_views.student_branch, name="student_branch"),
    path("students/<int:pk>/correct/status/", correction_views.student_reverse, name="student_reverse"),
    path("faculty/", views.faculty_list, name="faculty_list"),
    path("faculty/add/", views.faculty_create, name="faculty_create"),
    path("faculty/<int:pk>/", views.faculty_edit, name="faculty_edit"),
    path("faculty/<int:pk>/status/", views.faculty_status, name="faculty_status"),
    path("faculty/<int:pk>/correct/", correction_views.faculty_index, name="faculty_correct"),
    path("faculty/<int:pk>/correct/id/", correction_views.faculty_id, name="faculty_id"),
    path("faculty/<int:pk>/correct/status/", correction_views.faculty_reverse, name="faculty_reverse"),
    path("faculty/<int:pk>/correct/hod/", correction_views.faculty_hod, name="faculty_hod"),
    path("import/", views.import_users, name="import"),
    path("import/template/<str:kind>.csv", views.import_template, name="import_template"),
    path("promotion/", views.promotion, name="promotion"),
]
