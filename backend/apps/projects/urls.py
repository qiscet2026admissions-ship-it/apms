from django.urls import path

from . import deliverable_views, hour_views, problem_views, similarity_views, views, workspace_views

app_name = "projects"

urlpatterns = [
    path("projects/", views.project_list, name="list"),
    path("projects/mine/", views.my_project, name="mine"),
    path("projects/<int:pk>/", views.project_detail, name="detail"),
    path("projects/<int:pk>/problem/save/", problem_views.save, name="problem_save"),
    path("projects/<int:pk>/similar/", similarity_views.panel, name="similar"),
    path("projects/<int:pk>/similar/retry/", similarity_views.retry, name="similar_retry"),
    path("projects/<int:pk>/similar/check/", similarity_views.check, name="similar_check"),
    path("projects/<int:pk>/similar/check/<str:token>/", similarity_views.preview, name="similar_preview"),
    path("projects/<int:pk>/deliverables/save/", deliverable_views.save_item, name="deliverable_save"),
    path("projects/<int:pk>/deliverables/submit/", deliverable_views.submit_version, name="deliverable_submit"),
    path("projects/<int:pk>/deliverables/conflict/", deliverable_views.resolve_conflict, name="deliverable_conflict"),
    path("projects/<int:pk>/deliverables/guidance/", deliverable_views.save_guidance, name="deliverable_guidance"),
    path("projects/<int:pk>/work/", workspace_views.work, name="work"),
    path("projects/<int:pk>/work/<int:section>/", workspace_views.section, name="work_section"),
    path("projects/new-work/", workspace_views.new_work, name="new_work"),
    path("projects/hours/", hour_views.start, name="hours_start"),
    path("projects/hours/<int:offering_pk>/", hour_views.run, name="hours"),
    path("milestones/approvals/", deliverable_views.inbox, name="inbox"),
    path("milestones/approvals/session/", deliverable_views.session_summary, name="session"),
    path("milestones/review/<int:pk>/", deliverable_views.review, name="review"),
    path("milestones/<int:pk>/extend/", views.global_extension, name="extend"),
]
