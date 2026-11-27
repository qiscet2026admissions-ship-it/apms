from django.urls import path

from . import views

app_name = "assistant"
urlpatterns = [
    path("assistant/conversation/", views.conversation, name="conversation"),
    path("assistant/ask/", views.ask, name="ask"),
    path("assistant/feedback/<int:pk>/", views.feedback, name="feedback"),
    path("assistant/settings/", views.manage, name="manage"),
]
