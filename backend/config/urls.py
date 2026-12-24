from django.contrib import admin
from django.urls import include, path

from apps.core.views import healthz

urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    path("django-admin/", admin.site.urls),
    path("", include("apps.accounts.urls")),
    path("", include("apps.core.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("achievements/", include("apps.achievements.urls")),
    path("files/", include("apps.files.urls")),
    path("", include("apps.academics.urls")),
    path("", include("apps.years.urls")),
    path("", include("apps.batches.urls")),
    path("", include("apps.projects.urls")),
    path("", include("apps.saved.urls")),
    path("", include("apps.reviews.urls")),
    path("", include("apps.evaluations.urls")),
    path("", include("apps.disputes.urls")),
    path("", include("apps.results.urls")),
    path("", include("apps.rankings.urls")),
    path("", include("apps.announcements.urls")),
    path("", include("apps.feedback.urls")),
    path("", include("apps.resources.urls")),
    path("", include("apps.questions.urls")),
    path("", include("apps.stock.urls")),
    path("", include("apps.help.urls")),
    path("", include("apps.reports.urls")),
    path("", include("apps.audit.urls")),
    path("", include("apps.assistant.urls")),
    path("", include("apps.dashboard.urls")),
]
