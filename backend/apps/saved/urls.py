from django.urls import path

from . import views

app_name = "saved"
urlpatterns = [
    path("saved/", views.bookmarks, name="bookmarks"),
    path("saved/following/", views.following, name="following"),
    path("saved/shortlists/", views.shortlists, name="shortlists"),
    path("saved/shortlists/new/", views.shortlist_new, name="shortlist_new"),
    path("saved/shortlists/people/", views.people_search, name="people_search"),
    path("saved/shortlists/<int:pk>/", views.shortlist, name="shortlist"),
    path("saved/shortlists/<int:pk>/edit/", views.shortlist_edit, name="shortlist_edit"),
    path("saved/shortlists/<int:pk>/delete/", views.shortlist_delete, name="shortlist_delete"),
    path("saved/shortlists/remark/<int:pk>/", views.remark, name="remark"),
    path("saved/shortlists/remove/<int:pk>/", views.entry_remove, name="entry_remove"),
    path("saved/<int:pk>/shortlists/", views.add_to_shortlist, name="add_to_shortlist"),
    path("saved/<int:pk>/bookmark/", views.bookmark, name="bookmark"),
    path("saved/<int:pk>/note/", views.note, name="note"),
    path("saved/<int:pk>/follow/", views.follow, name="follow"),
    path("saved/<int:pk>/updates/", views.follow_settings, name="follow_settings"),
    path("saved/following/updates/", views.follow_defaults, name="follow_defaults"),
]
