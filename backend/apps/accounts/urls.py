from django.contrib.auth import views as auth_views
from django.urls import path

from . import leader_views, views

app_name = "accounts"

urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("login/passphrase/", views.passphrase, name="passphrase"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("account/password/", views.password_change, name="password_change"),
    path("account/profile/", views.profile, name="profile"),
    path("account/role/", views.switch_role, name="switch_role"),
    path("users/", views.user_list, name="user_list"),
    path("users/<int:pk>/reset-password/", views.reset_password, name="reset_password"),
    path("users/<int:pk>/make-head/", views.assign_head, name="assign_head"),
    path("students/reset-password/", views.mentor_password_lookup, name="mentor_password_lookup"),
    path(
        "students/reset-password/<int:pk>/", views.mentor_student_password_reset, name="mentor_student_password_reset"
    ),
    path("hods/", views.hod_list, name="hod_list"),
    path("hods/appoint/", views.hod_appoint, name="hod_appoint"),
    path("hods/<int:pk>/", views.hod_edit, name="hod_edit"),
    path("principal-chairman/", leader_views.leader_list, name="leaders"),
    path("principal-chairman/<str:role>/", leader_views.leader_give, name="leader_give"),
    path("principal-chairman/<str:role>/end/", leader_views.leader_end, name="leader_end"),
]
