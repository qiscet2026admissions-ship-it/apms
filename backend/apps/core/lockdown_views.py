import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AnonymousUser
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from apps.accounts.models import User

from . import lockdown, lockdown_db, roles
from .permissions import require

DONE = {
    "set_up": "The emergency passphrase is set.",
    "change": "The emergency passphrase was changed.",
    "unlock": "APMS is unlocked.",
    "retry": "The database is locked.",
}


def _other_admins(user):
    return User.objects.filter(is_active=True, userrole__role__code=roles.ADMIN).exclude(pk=user.pk)


def _act(user, action, post):
    password, passphrase = post.get("password", ""), post.get("passphrase", "")
    if action == "set_up":
        lockdown.set_up(user, password, passphrase, post.get("again", ""))
    elif action == "lock":
        lockdown.lock(user, password, passphrase)
    elif action == "unlock":
        lockdown.unlock(user, password, passphrase)
    elif action == "change":
        lockdown.change_passphrase(user, password, passphrase, post.get("new", ""), post.get("again", ""))
    elif action == "hand_over":
        chosen = post.get("admin", "")
        new_admin = _other_admins(user).filter(pk=chosen).first() if chosen.isdigit() else None
        if new_admin is None:
            raise lockdown.LockdownError("Choose the Admin to hand over to.")
        lockdown.hand_over(user, password, passphrase, new_admin)
    elif action == "retry":
        problem = lockdown.try_database_again()
        if problem:
            raise lockdown.LockdownError(f"The database is still not locked: {problem}")
    else:
        raise Http404


@sensitive_post_parameters("password", "passphrase", "new", "again")
@login_required
@require_http_methods(["GET", "POST"])
def page(request):
    """Set up, lock, unlock, change the passphrase and hand over (BR-329). Works only over https."""
    if not lockdown.configured():
        raise Http404
    require(request.user, "lockdown.manage")
    user, error, failed = request.user, "", ""
    if request.method == "POST":
        action = failed = request.POST.get("action", "")
        try:
            if not request.is_secure():
                raise lockdown.LockdownError("Open this page at the secure address.")
            _act(user, action, request.POST)
        except lockdown.LockdownError as exc:
            error = str(exc)
        else:
            if action == "lock":  # every session is gone, this one included
                problem = lockdown.database_problem
                request.session.flush()
                request.user = AnonymousUser()
                return render(request, "core/locked.html", {"problem": problem})
            if action == "hand_over":
                messages.success(request, "Handed over. The new Admin must open this page and set a passphrase.")
            else:
                messages.success(request, DONE[action])
            return redirect("core:lockdown")
    state = lockdown.current()
    locked = state is not None and state.locked
    context = {
        "error": error,
        "failed": failed,
        "secure": request.is_secure(),
        "secure_url": f"https://{request.get_host().rsplit(':', 1)[0]}{request.path}",
        "unreadable": lockdown.unreadable(),
        "may_set_up": lockdown.may_set_up(user),
        "designated": state is not None and state.admin_id == user.pk,
        "admin": User.objects.filter(pk=state.admin_id).first() if state else None,
        "locked": locked,
        "locked_at": datetime.datetime.fromtimestamp(state.locked_at, tz=timezone.get_current_timezone())
        if locked
        else None,
        "database_blocked": lockdown_db.blocked() if locked else None,
        "database_problem": lockdown.database_problem,
        "min_length": lockdown.MIN_PASSPHRASE,
        "other_admins": _other_admins(user),
    }
    return render(request, "core/lockdown.html", context)
