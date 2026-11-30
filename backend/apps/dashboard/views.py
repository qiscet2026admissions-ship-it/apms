from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from apps.core import roles

from . import services

TEMPLATES = {
    roles.ADMIN: "dashboard/admin.html",
    roles.HEAD: "dashboard/head.html",
    roles.MENTOR: "dashboard/faculty.html",
    roles.REVIEWER: "dashboard/faculty.html",
    roles.STUDENT: "dashboard/student.html",
}


@login_required
def home(request):
    role = roles.current_role(request)
    builder = services.BUILDERS.get(role)
    if role == roles.HEAD:
        context = builder(request.user, request.GET.get("section"), request.GET)
    else:
        context = builder(request.user) if builder else {}
    if role in (roles.MENTOR, roles.REVIEWER):
        context["compact_layout"] = True
    else:
        context["greeting"] = greeting(request.user)
    return render(request, TEMPLATES.get(role, "dashboard/home.html"), context)


def greeting(user, now=None):
    """The dashboard's title: "Good morning, Dr. A. Kumar" by local time of day."""
    hour = timezone.localtime(now).hour
    part = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
    return f"Good {part}, {user.full_name}" if user.full_name else f"Good {part}"
