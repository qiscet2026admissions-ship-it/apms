from django.urls import path

from . import views

app_name = "questions"

urlpatterns = [
    path("questions/", views.question_list, name="list"),
    path("questions/ask/", views.ask, name="ask"),
    path("questions/tags/", views.tag_list, name="tags"),
    path("questions/tags/<int:pk>/rename/", views.rename_tag, name="rename_tag"),
    path("questions/tags/<int:pk>/remove/", views.remove_tag, name="remove_tag"),
    path("questions/<int:pk>/", views.question_detail, name="detail"),
    path("questions/<int:pk>/edit/", views.edit_question, name="edit"),
    path("questions/<int:pk>/delete/", views.delete_question, name="delete"),
    path("questions/<int:pk>/vote/", views.vote_question, name="vote"),
    path("questions/<int:pk>/answers/", views.answer, name="answer"),
    path("questions/<int:pk>/answers/<int:answer_pk>/edit/", views.edit_answer, name="edit_answer"),
    path("questions/<int:pk>/answers/<int:answer_pk>/delete/", views.delete_answer, name="delete_answer"),
    path("questions/<int:pk>/answers/<int:answer_pk>/vote/", views.vote_answer, name="vote_answer"),
    path("questions/<int:pk>/answers/<int:answer_pk>/accept/", views.accept_answer, name="accept"),
]
