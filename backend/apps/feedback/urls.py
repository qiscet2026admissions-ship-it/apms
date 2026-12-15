from django.urls import path

from . import views

app_name = "feedback"
urlpatterns = [
    path("feedback/", views.report_list, name="list"),
    path("feedback/new/", views.report_create, name="create"),
    path("feedback/<int:pk>/", views.report_detail, name="detail"),
    path("feedback/<int:pk>/reply/", views.reply, name="reply"),
    path("feedback/<int:pk>/withdraw/", views.withdraw, name="withdraw"),
    path("feedback/<int:pk>/redact/", views.redact, name="redact"),
]
