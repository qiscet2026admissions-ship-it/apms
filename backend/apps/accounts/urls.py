from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("account/password/", views.password_change, name="password_change"),
    path("account/profile/", views.profile, name="profile"),
    path("account/role/", views.switch_role, name="switch_role"),
    path("users/", views.user_list, name="user_list"),
    path("users/<int:pk>/reset-password/", views.reset_password, name="reset_password"),
    path("users/<int:pk>/make-head/", views.assign_head, name="assign_head"),
]
