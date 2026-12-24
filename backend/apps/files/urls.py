from django.urls import path

from . import views

app_name = "files"

urlpatterns = [
    path("<int:pk>/", views.download, name="download"),
    path("<int:pk>/view/", views.view, name="view"),
    path("<int:pk>/preview/", views.preview, name="preview"),
    path("<int:pk>/preview/content/", views.preview_content, name="preview_content"),
]
