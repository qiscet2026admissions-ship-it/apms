import datetime

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import services
from .models import Notification


PER_PAGE = 50
SAME_EVENT = datetime.timedelta(minutes=2)  # notifications of one kind sent this close together came from one event


def _runs(items):
    """Consecutive notifications of the same kind sent together, as [{"first", "items", "unread"}] (newest first)."""
    runs = []
    for n in items:
        last = runs[-1]["items"][-1] if runs else None
        if last and last.notification_type == n.notification_type and last.created_at - n.created_at <= SAME_EVENT:
            runs[-1]["items"].append(n)
        else:
            runs.append({"items": [n]})
    for run in runs:
        run["first"] = run["items"][0]
        run["unread"] = sum(1 for n in run["items"] if not n.is_read)
    return runs


@login_required
def notification_list(request):
    items = Notification.objects.filter(user=request.user).visible()
    page = Paginator(_runs(items), PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "notifications/list.html", {"page": page, "runs": page.object_list, "querystring": ""})


@login_required
def notification_open(request, pk):
    """Opening a notification marks it as read (BR-291), then goes to its page."""
    notification = get_object_or_404(Notification, pk=pk, user=request.user, cleared_at__isnull=True)
    services.mark_read(notification)
    return redirect(notification.link or "notifications:list")


@login_required
@require_POST
def notification_clear_all(request):
    services.clear_all(request.user)
    return redirect("notifications:list")
