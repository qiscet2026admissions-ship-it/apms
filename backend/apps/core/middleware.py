from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from .permissions import ActionNotAllowed


class ActionNotAllowedMiddleware:
    """Turn ActionNotAllowed / PermissionDenied into the 'not allowed' page (Interface §52)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if isinstance(exception, ActionNotAllowed):
            reason = exception.reason
        elif isinstance(exception, PermissionDenied):
            reason = str(exception) or "You do not have access to this page."
        else:
            return None
        return render(request, "errors/not_allowed.html", {"reason": reason}, status=403)
