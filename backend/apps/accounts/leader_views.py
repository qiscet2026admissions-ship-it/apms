"""Admin's page for the Principal's and the Chairman's logins (BR-343)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.core import roles
from apps.core.permissions import require

from . import leaders, sign_in_limit
from .forms import LeaderForm


def _role(slug):
    for role in roles.LEADERS:
        if role.lower() == slug:
            return role
    raise Http404


@login_required
def leader_list(request):
    require(request.user, "leader.manage")
    posts = []
    for role in roles.LEADERS:
        holder = leaders.holder(role)
        until = sign_in_limit.stopped_until(holder) if holder else None
        posts.append({"slug": role.lower(), "label": roles.LABELS[role], "holder": holder, "stopped_until": until})
    return render(request, "accounts/leaders.html", {"posts": posts, "tries": sign_in_limit.TRIES})


@login_required
@transaction.atomic
def leader_give(request, role):
    """The new holder's login. Saving it switches the present holder's off."""
    require(request.user, "leader.manage")
    code = _role(role)
    form = LeaderForm(request.POST or None)
    if request.method == "POST":
        leaders.lock(code)  # a second click on Save waits for the first, then finds the Login ID taken
    if form.is_valid():
        data = form.cleaned_data
        user = leaders.give(
            request.user,
            code,
            full_name=data["full_name"],
            login_id=data["login_id"],
            phone=data["phone"],
            password=data["initial_password"],
        )
        messages.success(request, f"{roles.LABELS[code]} login created: {user.login_id}")
        return redirect("accounts:leaders")
    context = {"form": form, "label": roles.LABELS[code], "holder": leaders.holder(code)}
    return render(request, "accounts/leader_form.html", context)


@login_required
@require_POST
def leader_end(request, role):
    require(request.user, "leader.manage")
    if user := leaders.end(request.user, _role(role)):
        messages.success(request, f"Login ended: {user.login_id}")
    return redirect("accounts:leaders")
