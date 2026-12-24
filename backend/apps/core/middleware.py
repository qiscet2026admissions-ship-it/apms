from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse

from .permissions import ActionNotAllowed


class RestoreInProgressMiddleware:
    """Keep everyone out while a backup is restored. Runs before sessions, so it never touches the database."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from .restore import in_progress

        if not in_progress() or request.path == "/healthz/":
            return self.get_response(request)
        names = {
            "system_name": settings.APMS_SYSTEM_NAME,
            "college_name": settings.APMS_COLLEGE_NAME,
            "college_place": settings.APMS_COLLEGE_PLACE,
        }
        page = render_to_string("core/closed.html", names)
        return HttpResponse(
            page, status=503, headers={"Retry-After": "15", "Refresh": "15", "Cache-Control": "no-store"}
        )


class SecureCookiesMiddleware:
    """Give the https address its own secure cookies, so a session made there is never sent over http, or the reverse.

    Both addresses share a host name, and browsers share cookies between them. Runs outside the session middleware.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.names = {name: f"__Host-{name}" for name in (settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME)}

    def __call__(self, request):
        if not request.is_secure():
            return self.get_response(request)
        for name, secure_name in self.names.items():
            request.COOKIES.pop(name, None)
            if secure_name in request.COOKIES:
                request.COOKIES[name] = request.COOKIES[secure_name]
        response = self.get_response(request)
        for name, secure_name in self.names.items():
            if name in response.cookies:
                morsel = response.cookies.pop(name)
                response.cookies[secure_name] = morsel.value
                response.cookies[secure_name].update({**morsel, "secure": True})
        return response


class LockdownMiddleware:
    """Keep everyone but the designated Admin out during an emergency lockdown (BR-329)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from . import lockdown

        if not lockdown.configured() or request.path == "/healthz/":
            return self.get_response(request)
        if lockdown.may_pass(request, lockdown.sync()):
            return self.get_response(request)
        if request.user.is_authenticated:
            logout(request)
        if request.path in (reverse("accounts:login"), reverse("accounts:passphrase")):
            return self.get_response(request)
        return redirect_to_login(request.get_full_path())


class ActionNotAllowedMiddleware:
    """Turn ActionNotAllowed / PermissionDenied into the 'not allowed' page (Interface §52)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        recovery_url = ""
        recovery_label = ""
        if isinstance(exception, ActionNotAllowed):
            reason = exception.reason
            recovery_url = exception.recovery_url
            recovery_label = exception.recovery_label
        elif isinstance(exception, PermissionDenied):
            reason = str(exception) or "You do not have access to this page."
        else:
            return None
        return render(
            request,
            "errors/not_allowed.html",
            {"reason": reason, "recovery_url": recovery_url, "recovery_label": recovery_label},
            status=403,
        )
