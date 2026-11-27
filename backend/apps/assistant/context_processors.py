from django.conf import settings

from apps.core.permissions import can


def assistant(request):
    """Show the Ask button when the assistant is configured, switched on and allowed (D-08)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or getattr(user, "must_change_password", False):
        return {}
    return {"assistant_on": bool(settings.APMS_LLM_API_KEY) and can(user, "assistant.use")}
