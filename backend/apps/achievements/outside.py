"""Outside events: file, two-step approval, then one result on the same row."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.academics.models import Student
from apps.accounts.models import User
from apps.accounts.services import active_hod_branches
from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.dashboard.services import active_semester
from apps.files.services import store
from apps.notifications.services import notify
from apps.years.access import closed_semesters

from .models import Achievement, OutsideDecision
from .services import _year_for, active_verifier_q, detail_link, verifier_active, verifier_for

CLOSED = "This project's records are closed and read-only."
OUTSIDE_FIELDS = ("title", "achieved_on", "organiser", "level")
OPEN_LIST = (
    Achievement.Status.AWAITING_HOD,
    Achievement.Status.RETURNED,
    Achievement.Status.ATTENDING,
)


def result_when(achievement):
    """The day the result may be saved, as shown on the page: 12 Jan 2027."""
    day = achievement.achieved_on
    return f"{day.day} {day.strftime('%b %Y')}"


def _semester_open(project):
    if project is not None:
        project.semester.refresh_from_db()
        if project.semester.is_closed:
            raise ActionNotAllowed(CLOSED)
        return
    semester = active_semester()
    if semester is None or semester.is_closed:
        raise ActionNotAllowed(CLOSED)


def _lock(achievement):
    from .services import _lock_project

    if achievement.project_id:
        achievement.project = _lock_project(achievement)
    _semester_open(achievement.project)
    if achievement.academic_year.status == "ARCHIVED":
        raise ActionNotAllowed("This academic year is archived.")


def _students_for(actor, students, project):
    filer = Student.objects.filter(user=actor).first()
    if filer is None:
        raise ActionNotAllowed("You can change only your own submissions.")
    if project is None:
        return [filer]
    allowed = set(project.batch.members.values_list("enrollment__student_id", flat=True))
    chosen = {s.pk for s in students} | {filer.pk}
    if not chosen <= allowed:
        raise ActionNotAllowed("Choose students from this Batch.")
    return list(Student.objects.filter(pk__in=chosen).select_related("branch"))


def _notify(users, achievement, notification_type, title, message=""):
    notify(
        list(users),
        notification_type,
        title,
        message=message or achievement.title,
        related=achievement,
        link=detail_link(achievement),
    )


def _mentor_recipients(achievement):
    if verifier_active(achievement):
        return [achievement.verifier.user]
    return list(User.objects.filter(userrole__role__code=roles.ADMIN, is_active=True))


def _hods_for(branch_ids):
    return User.objects.filter(
        is_active=True,
        hod_appointment__faculty__status="ACTIVE",
        hod_appointment__branch_assignments__branch_id__in=branch_ids,
    ).distinct()


def _open_queue(qs):
    """Rows whose semester still accepts a decision."""
    qs = qs.exclude(closed_semesters("project__batch__offering__semester__"))
    semester = active_semester()
    if semester is None or semester.is_closed:
        qs = qs.exclude(project__isnull=True)
    return qs


@transaction.atomic
def file_outside(actor, data, students, project=None):
    require(actor, "achievement.submit")
    if project is not None:
        from apps.projects.services import lock_milestone_project

        project = lock_milestone_project(project)
    _semester_open(project)
    if project is not None:
        require(actor, "project.view", project)
    if data["achieved_on"] < timezone.localdate():
        raise ActionNotAllowed("The date cannot be in the past.")
    year = _year_for(project)
    people = _students_for(actor, students, project)
    scope = Achievement.Scope.PROJECT if project else Achievement.Scope.PERSONAL
    row = Achievement(
        kind=Achievement.Kind.COMPETITION,
        outside=True,
        status=Achievement.Status.AWAITING_MENTOR,
        scope=scope,
        project=project,
        academic_year=year,
        submitted_by=actor,
        verifier=verifier_for(scope, people[0], project),
        title=data["title"],
        achieved_on=data["achieved_on"],
        organiser=data["organiser"],
        level=data["level"],
    )
    row.save()
    row.students.set(people)
    record(actor, "outside_event.submit", row)
    _notify(_mentor_recipients(row), row, "outside_event.submitted", "Register event to approve")
    return row


@transaction.atomic
def revise_outside(actor, achievement, data, students):
    _lock(achievement)
    require(actor, "outside.revise", achievement)
    if data["achieved_on"] < timezone.localdate():
        raise ActionNotAllowed("The date cannot be in the past.")
    people = _students_for(actor, students, achievement.project)
    for field in OUTSIDE_FIELDS:
        setattr(achievement, field, data[field])
    achievement.status = Achievement.Status.AWAITING_MENTOR
    achievement.rejection_reason = ""
    achievement.decided_by = None
    achievement.decided_at = None
    achievement.verifier = verifier_for(achievement.scope, people[0], achievement.project)
    achievement.save()
    achievement.students.set(people)
    record(actor, "outside_event.submit", achievement)
    _notify(_mentor_recipients(achievement), achievement, "outside_event.submitted", "Register event to approve")
    return achievement


@transaction.atomic
def withdraw_outside(actor, achievement):
    _lock(achievement)
    require(actor, "outside.withdraw", achievement)
    record(actor, "outside_event.withdraw", achievement)
    achievement.delete()


def _branches(achievement):
    return list({s.branch for s in achievement.students.select_related("branch")})


@transaction.atomic
def approve(actor, achievement):
    _lock(achievement)
    if achievement.status == Achievement.Status.AWAITING_MENTOR:
        require(actor, "outside.decide_mentor", achievement)
        return _mentor_yes(actor, achievement)
    if achievement.status == Achievement.Status.AWAITING_HOD:
        require(actor, "outside.decide_hod", achievement)
        return _hod_yes(actor, achievement)
    raise ActionNotAllowed("This outside event is not waiting for a decision.")


def _mentor_yes(actor, achievement):
    achievement.outside_decisions.all().delete()
    branches = _branches(achievement)
    OutsideDecision.objects.bulk_create(
        [OutsideDecision(achievement=achievement, branch=branch) for branch in branches]
    )
    achievement.status = Achievement.Status.AWAITING_HOD
    achievement.decided_by = actor
    achievement.decided_at = timezone.now()
    achievement.rejection_reason = ""
    achievement.save(update_fields=["status", "decided_by", "decided_at", "rejection_reason"])
    record(actor, "outside_event.approve_mentor", achievement)
    _notify(
        _hods_for([b.pk for b in branches]),
        achievement,
        "outside_event.hod",
        "Register event to approve",
    )
    return achievement


def _hod_yes(actor, achievement):
    mine = achievement.outside_decisions.filter(decided_at__isnull=True, branch__in=active_hod_branches(actor))
    now = timezone.now()
    mine.update(decided_by=actor, decided_at=now)
    achievement.decided_by = actor
    achievement.decided_at = now
    still = achievement.outside_decisions.filter(decided_at__isnull=True).exists()
    if still:
        achievement.save(update_fields=["decided_by", "decided_at"])
        record(actor, "outside_event.approve_hod", achievement)
        return achievement
    achievement.status = Achievement.Status.ATTENDING
    achievement.save(update_fields=["status", "decided_by", "decided_at"])
    record(actor, "outside_event.approve_hod", achievement)
    _notify(
        [s.user for s in achievement.students.select_related("user")],
        achievement,
        "outside_event.approved",
        "Register event approved",
    )
    return achievement


@transaction.atomic
def send_back(actor, achievement, reason):
    _lock(achievement)
    require(actor, "outside.send_back", achievement)
    reason = (reason or "").strip()
    if not reason:
        raise ActionNotAllowed("Give a reason for sending back.")
    achievement.outside_decisions.all().delete()
    achievement.status = Achievement.Status.RETURNED
    achievement.decided_by = actor
    achievement.decided_at = timezone.now()
    achievement.rejection_reason = reason
    achievement.save(update_fields=["status", "decided_by", "decided_at", "rejection_reason"])
    record(actor, "outside_event.return", achievement)
    _notify(
        [s.user for s in achievement.students.select_related("user")],
        achievement,
        "outside_event.returned",
        "Register event sent back",
        reason,
    )
    return achievement


@transaction.atomic
def save_result(actor, achievement, result, proof_file=None, proof_url=""):
    _lock(achievement)
    require(actor, "outside.save_result", achievement)
    if achievement.achieved_on > timezone.localdate():
        raise ActionNotAllowed(f"The result can be saved on or after {result_when(achievement)}.")
    url = (proof_url or "").strip()
    if proof_file:
        achievement.proof_file = store(proof_file, actor, "achievement-proofs")
    if achievement.proof_file_id is None and not url:
        raise ActionNotAllowed("Add a proof file or a link.")
    achievement.result = result
    achievement.proof_url = url
    achievement.save(update_fields=["result", "proof_url", "proof_file"])
    record(actor, "outside_event.record_result", achievement)
    return achievement


def mentor_approval_queue(user):
    """Same split as the verify queue: a Mentor's own rows, plus orphans when the user is also Admin."""
    waiting = _open_queue(Achievement.objects.filter(outside=True, status=Achievement.Status.AWAITING_MENTOR))
    queue = Q(pk__in=[])
    if user.has_role(roles.MENTOR):
        queue |= Q(verifier__user=user) & active_verifier_q()
    if user.has_role(roles.ADMIN):
        queue |= Q(verifier__isnull=True) | ~active_verifier_q()
    return waiting.filter(queue).order_by("submitted_at", "pk")


def mentor_outside_list(user):
    """Approved or still with a Head of Department, for Batches this Mentor holds or personal rows they were given."""
    rows = Achievement.objects.filter(outside=True, status__in=OPEN_LIST)
    batch = Q(
        scope=Achievement.Scope.PROJECT,
        project__batch__mentor_assignment__faculty__user=user,
        project__batch__mentor_assignment__active=True,
    )
    personal = Q(scope=Achievement.Scope.PERSONAL, verifier__user=user)
    return rows.filter(batch | personal).distinct().order_by("-achieved_on", "-pk")


def waiting_for_hod(branches):
    """Events that still need a yes from the Head of Department of one of these branches."""
    waiting = Achievement.objects.filter(
        outside=True,
        status=Achievement.Status.AWAITING_HOD,
        outside_decisions__decided_at__isnull=True,
        outside_decisions__branch__in=branches,
    )
    return _open_queue(waiting).distinct().order_by("submitted_at", "pk")


def hod_approval_queue(user):
    return waiting_for_hod(active_hod_branches(user))


def hod_branch_list(user):
    branches = active_hod_branches(user)
    return (
        Achievement.objects.filter(outside=True, status=Achievement.Status.ATTENDING, students__branch__in=branches)
        .distinct()
        .order_by("-achieved_on", "-pk")
    )


def branch_lines(achievement):
    """(code, Approved or Waiting) once a Head of Department owes a yes or has given it."""
    if achievement.status not in (Achievement.Status.AWAITING_HOD, Achievement.Status.ATTENDING):
        return []
    return [
        (row.branch.code, "Approved" if row.decided_at else "Waiting")
        for row in achievement.outside_decisions.select_related("branch")
    ]
