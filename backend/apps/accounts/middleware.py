from django.shortcuts import redirect, render
from django.urls import reverse

from apps.core import roles


class ForcePasswordChangeMiddleware:
    """Users with a default password can only reach the change-password page (BR-28)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.must_change_password:
            allowed = {reverse("accounts:password_change"), reverse("accounts:logout")}
            if request.path not in allowed and not request.path.startswith(("/static/", "/healthz/")):
                return redirect("accounts:password_change")
        return self.get_response(request)


class ChairmanPagesMiddleware:
    """The Chairman opens only the pages made for them, and a project's files (BR-346). Checked before any view runs,
    so a page added later is closed to them until it is listed here."""

    OPEN = frozenset(
        {
            "healthz",
            "accounts:login",
            "accounts:logout",
            "accounts:password_change",
            "accounts:profile",
            "dashboard:home",
            "dashboard:chairman",
            "dashboard:chairman_projects",
            "dashboard:chairman_project",
            "reports:project_reports",
            "files:download",
            "files:preview",
            "files:preview_content",
            "files:view",
        }
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        user = request.user
        if request.resolver_match.view_name in self.OPEN or not user.is_authenticated:
            return None
        if not user.has_role(roles.CHAIRMAN):
            return None
        reason = "You do not have access to this page."
        return render(request, "errors/not_allowed.html", {"reason": reason}, status=403)
