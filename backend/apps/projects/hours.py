"""A Mentor's project hour across one Section: open the first Batch, Save & next, finish with what is left.

Coverage means an entry was saved for this run, whatever the attendance. The run lives in the signed-in
session, so the Mentor can leave and resume; it starts again on a new day or a new semester.
"""

from django.utils import timezone

from apps.batches.models import SectionOffering
from apps.core.permissions import can
from apps.dashboard.services import active_semester

from .models import ProgressLog, Project

RUN_KEY = "project_hour_runs"


def mentor_offerings(user, semester=None):
    """Sections where this Mentor currently has a Batch whose project takes project hours."""
    semester = semester or active_semester()
    if semester is None:
        return []
    # Start from the open projects, as projects_for does. Excluding closed projects across an assignment's
    # Batches would drop the whole Section as soon as one of its Batches completed.
    ids = (
        Project.objects.filter(
            batch__offering__semester=semester,
            batch__mentor_assignment__active=True,
            batch__mentor_assignment__faculty__user=user,
        )
        .exclude(status__in=Project.CLOSED_STATUSES)
        .values("batch__offering_id")
    )
    from apps.academics.models import offering_sort_key

    return sorted(
        SectionOffering.objects.filter(pk__in=ids).select_related("year", "branch", "section", "semester"),
        key=offering_sort_key,
    )


def projects_for(user, offering):
    """The Batches of this Section the Mentor may record a project hour for now, in Batch order.

    Another Mentor's Batches in a shared Section are left out.
    """
    projects = (
        Project.objects.filter(
            batch__offering=offering,
            batch__mentor_assignment__active=True,
            batch__mentor_assignment__faculty__user=user,
        )
        .exclude(status__in=Project.CLOSED_STATUSES)
        .select_related(
            "batch__offering__semester__academic_year",
            "batch__offering__year",
            "batch__offering__branch",
            "batch__offering__section",
            "batch__mentor_assignment__faculty__user",
        )
        .order_by("batch__number")
    )
    return [p for p in projects if can(user, "progress.create", p)]


def _runs(session):
    return session.get(RUN_KEY, {})


def run(session, offering):
    """{"day", "semester", "logs": {project pk: log pk}} for today's run in this Section."""
    data = _runs(session).get(str(offering.pk))
    today = timezone.localdate().isoformat()
    if not data or data.get("day") != today or data.get("semester") != offering.semester_id:
        return {"day": today, "semester": offering.semester_id, "logs": {}}
    return data


def save_run(session, offering, data):
    runs = dict(_runs(session))
    runs[str(offering.pk)] = data
    session[RUN_KEY] = runs


def clear_run(session, offering):
    runs = dict(_runs(session))
    runs.pop(str(offering.pk), None)
    session[RUN_KEY] = runs


def covered(data, projects):
    """{project pk: log} for entries this run saved that still exist and belong to these Batches."""
    wanted = {int(pk): log_pk for pk, log_pk in data["logs"].items()}
    ids = {p.pk for p in projects}
    logs = ProgressLog.objects.visible().filter(pk__in=wanted.values(), project_id__in=ids)
    return {log.project_id: log for log in logs if wanted.get(log.project_id) == log.pk}


def next_project(projects, done, after=None):
    """The next Batch without an entry, starting after ``after`` and wrapping round."""
    order = list(projects)
    if after is not None:
        at = next((i for i, p in enumerate(order) if p.pk == after), -1)
        order = order[at + 1 :] + order[: at + 1]
    return next((p for p in order if p.pk not in done), None)


def resumable(session, user):
    """The Section of a run started today that still has Batches to cover, else None."""
    today = timezone.localdate().isoformat()
    started = [int(pk) for pk, data in _runs(session).items() if data.get("day") == today and data.get("logs")]
    if not started:
        return None
    for offering in mentor_offerings(user):
        if offering.pk not in started:
            continue
        projects = projects_for(user, offering)
        if next_project(projects, covered(run(session, offering), projects)) is not None:
            return offering
    return None
