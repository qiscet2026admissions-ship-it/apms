from django.urls import path

from . import views

app_name = "resources"

urlpatterns = [
    path("resources/", views.resource_list, name="list"),
    path("resources/new/", views.resource_form, name="create"),
    path("resources/<int:pk>/", views.resource_detail, name="detail"),
    path("resources/<int:pk>/edit/", views.resource_form, name="edit"),
    path("resources/<int:pk>/withdraw/", views.withdraw, name="withdraw"),
    path("resources/<int:pk>/restore/", views.restore, name="restore"),
]
