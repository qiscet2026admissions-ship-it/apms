from django.urls import path

from . import views

app_name = "help"

urlpatterns = [
    path("help/", views.article_list, name="list"),
    path("help/manage/", views.manage, name="manage"),
    path("help/manage/new/", views.edit, name="new"),
    path("help/manage/<int:pk>/", views.edit, name="edit"),
    path("help/manage/<int:pk>/publish/", views.publish, name="publish"),
    path("help/manage/<int:pk>/hide/", views.hide, name="hide"),
    path("help/<int:pk>/", views.article_detail, name="detail"),
    path("help/<int:pk>/file/", views.article_file, name="file"),
]
