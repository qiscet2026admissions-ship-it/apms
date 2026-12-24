"""Submitting, editing and withdrawing achievements."""

from django.db import transaction
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.services import record
from apps.batches.models import BatchMember, MentorAssignment
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.dashboard.services import active_semester
from apps.files.services import store
from apps.notifications.services import notify
from apps.projects.services import lock_milestone_project
from apps.years.access import closed_semesters
from apps.years.models import AcademicYear

from .models import Achievement

Scope = Achievement.Scope


def detail_link(achievement):
    return reverse("achievements:detail", args=[achievement.pk])


def verifier_for(scope, student, project):
    """The Mentor who verifies: the Batch's Mentor for a project, the current Mentor for a personal entry."""
    if scope == Scope.PROJECT and project is not None:
        assignment = project.batch.mentor_assignment
        return assignment.faculty if assignment.active else None
    semester = active_semester()
    if semester is None:
        return None
    member = (
        BatchMember.objects.filter(enrollment__student=student, batch__offering__semester=semester)
        .select_related("batch__mentor_assignment__faculty")
        .first()
    )
    if member is None:
        return None
    assignment = member.batch.mentor_assignment
    return assignment.faculty if assignment.active else None


def active_verifier_q():
    """The orphan rule. A project item's verifier counts while they hold that Batch's active assignment;
    a personal item's verifier counts while they hold any active assignment. Otherwise the Head decides."""
    any_active = MentorAssignment.objects.filter(active=True).values("faculty")
    return Q(
        scope=Scope.PROJECT,
        project__batch__mentor_assignment__active=True,
        project__batch__mentor_assignment__faculty=F("verifier"),
    ) | Q(scope=Scope.PERSONAL, verifier__in=any_active)


def verifier_active(achievement):
    return (
        achievement.verifier_id is not None
        and Achievement.objects.filter(active_verifier_q(), pk=achievement.pk).exists()
    )


def _admins():
    """Who verifies achievements without an active Mentor (the Head neither mentors nor reviews)."""
    return list(User.objects.filter(userrole__role__code=roles.ADMIN, is_active=True))


def _notify_verifier(achievement):
    recipients = [achievement.verifier.user] if verifier_active(achievement) else _admins()
    notify(
        recipients,
        "achievement.submitted",
        "New achievement to verify",
        message=achievement.title,
        related=achievement,
        link=detail_link(achievement),
    )


def _norm(value):
    return (value or "").strip().lower()


def _check_duplicates(data, students, project, exclude=None):
    kind = data.get("kind")
    if kind == Achievement.Kind.PAPER:
        field, label = "identifier", "paper"
    elif kind == Achievement.Kind.PATENT:
        field, label = "application_number", "patent"
    else:
        return
    value = _norm(data.get(field))
    if not value:
        return
    others = Achievement.objects.filter(kind=kind).exclude(status=Achievement.Status.REJECTED)
    if exclude is not None:
        others = others.exclude(pk=exclude.pk)
    if project is not None:
        others, where = others.filter(Q(project=project) | Q(students__in=students)).distinct(), "project or student"
    else:
        others = others.filter(students__in=students).distinct()
        where = "student"
    if any(_norm(getattr(o, field)) == value for o in others):
        raise ActionNotAllowed(f"This {label} is already recorded for this {where}.")


def _year_for(project):
    if project is not None:
        year = project.batch.offering.semester.academic_year
        if year.status == AcademicYear.Status.ARCHIVED:
            raise ActionNotAllowed("This academic year is archived.")
        return year
    year = AcademicYear.objects.filter(status=AcademicYear.Status.ACTIVE).first()
    if year is None:
        raise ActionNotAllowed("There is no active academic year.")
    return year


EDITABLE = (
    "kind",
    "title",
    "description",
    "achieved_on",
    "organiser",
    "level",
    "result",
    "authors",
    "venue",
    "venue_type",
    "indexing",
    "identifier",
    "inventors",
    "application_number",
    "patent_office",
    "patent_status",
    "filed_on",
    "published_on",
    "granted_on",
    "proof_url",
)


def _need_proof(proof_file, proof_url):
    if proof_file is None and not (proof_url or "").strip():
        raise ActionNotAllowed("Add a proof file or a link.")


@transaction.atomic
def submit(actor, data, students, proof_file=None, project=None):
    require(actor, "achievement.submit")
    if project is not None:
        project = lock_milestone_project(project)
    year = _year_for(project)
    if project is not None:
        require(actor, "project.view", project)
        if project.semester.is_closed:
            raise ActionNotAllowed("This project's records are closed and read-only.")
    _need_proof(proof_file, data.get("proof_url"))
    _check_duplicates(data, students, project)
    scope = Scope.PROJECT if project else Scope.PERSONAL
    data = {k: v for k, v in data.items() if k in EDITABLE}
    a = Achievement(
        **data,
        scope=scope,
        project=project,
        academic_year=year,
        submitted_by=actor,
        verifier=verifier_for(scope, students[0] if students else None, project),
    )
    if proof_file is not None:
        a.proof_file = store(proof_file, actor, "achievement-proofs")
    a.save()
    a.students.set(students)
    _notify_verifier(a)
    return a


@transaction.atomic
def update(actor, achievement, data, students, proof_file=None):
    if achievement.outside:
        raise ActionNotAllowed("This outside event is changed from its own form.")
    _lock_project(achievement)
    require(actor, "achievement.edit_own", achievement)
    data = {k: v for k, v in data.items() if k in EDITABLE}
    _check_duplicates(data, students, achievement.project, exclude=achievement)
    proof_url = data.get("proof_url", achievement.proof_url)
    _need_proof(proof_file or achievement.proof_file, proof_url)
    for field, value in data.items():
        setattr(achievement, field, value)
    if proof_file is not None:
        achievement.proof_file = store(proof_file, actor, "achievement-proofs")
    resubmitted = achievement.status == Achievement.Status.REJECTED
    if resubmitted:
        achievement.status = Achievement.Status.SUBMITTED
        achievement.rejection_reason = ""
    achievement.save()
    achievement.students.set(students)
    if resubmitted:
        _notify_verifier(achievement)
    return achievement


@transaction.atomic
def withdraw(actor, achievement):
    if achievement.outside:
        raise ActionNotAllowed("This outside event is withdrawn from its own page.")
    _lock_project(achievement)
    require(actor, "achievement.edit_own", achievement)
    achievement.delete()


def mentor_scope(user):
    """Achievements a Mentor verifies, or that credit a student in one of their active Batches."""
    qs = Achievement.objects.filter(
        Q(verifier__user=user)
        | Q(
            students__enrollments__membership__batch__mentor_assignment__faculty__user=user,
            students__enrollments__membership__batch__mentor_assignment__active=True,
        )
    )
    return visible_project_records(user, qs).distinct()


def visible_project_records(user, qs):
    if user.role_codes() & {roles.HEAD, roles.ADMIN}:
        return qs
    visible = ~closed_semesters("project__batch__offering__semester__")
    if user.has_role(roles.MENTOR):
        visible |= Q(project__batch__mentor_assignment__faculty__user=user)
    return qs.filter(visible)


def queue_for(user):
    """Submitted items the user may verify, oldest first."""
    submitted = Achievement.objects.filter(status=Achievement.Status.SUBMITTED)
    active = active_verifier_q()
    queue = Q(pk__in=[])
    if user.has_role(roles.MENTOR):
        queue |= Q(verifier__user=user) & active
    if user.has_role(roles.ADMIN):
        queue |= Q(verifier__isnull=True) | ~active
    return (
        submitted.filter(queue)
        .exclude(closed_semesters("project__batch__offering__semester__"))
        .order_by("submitted_at", "pk")
    )


def _decide(actor, achievement, status, code, reason=""):
    achievement.status = status
    achievement.decided_by = actor
    achievement.decided_at = timezone.now()
    achievement.rejection_reason = reason
    achievement.save(update_fields=["status", "decided_by", "decided_at", "rejection_reason"])
    record(actor, code, achievement)


def _notify_students(achievement, notification_type, title, message=""):
    users = [s.user for s in achievement.students.select_related("user")]
    notify(users, notification_type, title, message=message, related=achievement, link=detail_link(achievement))


def _lock_project(achievement):
    if achievement.project_id:
        achievement.project = lock_milestone_project(achievement.project)


@transaction.atomic
def verify(actor, achievement):
    if achievement.outside:
        raise ActionNotAllowed("An outside event is approved, not verified.")
    _lock_project(achievement)
    require(actor, "achievement.verify", achievement)
    _decide(actor, achievement, Achievement.Status.VERIFIED, "achievement.verify")
    _notify_students(achievement, "achievement.verified", "Achievement verified", achievement.title)
    if achievement.project_id:
        from apps.saved import following

        following.tell(
            "achievements",
            [achievement.project],
            f"{following.name(achievement.project)}: achievement verified",
            detail_link(achievement),
            actor=actor,
            told=[s.user for s in achievement.students.select_related("user")],
            action="achievement.view",
            obj=achievement,
        )
    return achievement


@transaction.atomic
def reject(actor, achievement, reason):
    _lock_project(achievement)
    require(actor, "achievement.verify", achievement)
    reason = (reason or "").strip()
    if not reason:
        raise ActionNotAllowed("Give a reason for rejecting.")
    _decide(actor, achievement, Achievement.Status.REJECTED, "achievement.reject", reason)
    _notify_students(achievement, "achievement.rejected", "Achievement rejected", reason)
    return achievement


@transaction.atomic
def reopen(actor, achievement):
    _lock_project(achievement)
    require(actor, "achievement.reopen", achievement)
    achievement.status = Achievement.Status.SUBMITTED
    achievement.decided_by = None
    achievement.decided_at = None
    achievement.save(update_fields=["status", "decided_by", "decided_at"])
    record(actor, "achievement.reopen", achievement)
    return achievement


def may_open_proof(user, record):
    """files.access_rules['achievement-proofs']: anyone who may view the achievement."""
    return any(can(user, "achievement.view", a) for a in Achievement.objects.filter(proof_file=record))


def _active_year():
    return AcademicYear.objects.filter(status=AcademicYear.Status.ACTIVE).first()


def _verified_this_year(queryset):
    year = _active_year()
    if year is None:
        return queryset.none()
    return queryset.filter(status=Achievement.Status.VERIFIED, academic_year=year)


def showcase(queryset, limit=6):
    """Latest verified achievements of the active year, ready to list without further queries."""
    rows = _verified_this_year(queryset).select_related("project__batch").prefetch_related("students__user")
    return list(rows.order_by("-achieved_on", "-pk")[:limit])


WIN_RESULTS = (Achievement.Result.WINNER, Achievement.Result.RUNNER_UP)


def _counted(queryset):
    """pk, kind, and result. The model's date ordering is not part of this read."""
    return set(queryset.order_by().values_list("pk", "kind", "result"))


def totals(queryset):
    """Verified counts for the active year, plus outside-event wins stored on an approved row."""
    year = _active_year()
    rows = _counted(_verified_this_year(queryset))
    if year is not None:
        rows.update(
            _counted(
                queryset.filter(
                    outside=True,
                    status=Achievement.Status.ATTENDING,
                    academic_year=year,
                    result__in=WIN_RESULTS,
                )
            )
        )
    counts = {"papers": 0, "patents": 0, "wins": 0, "other": 0}
    for _pk, kind, result in rows:
        if kind == Achievement.Kind.PAPER:
            counts["papers"] += 1
        elif kind == Achievement.Kind.PATENT:
            counts["patents"] += 1
        elif kind == Achievement.Kind.COMPETITION and result in WIN_RESULTS:
            counts["wins"] += 1
        else:
            counts["other"] += 1
    return counts


def totals_text(counts):
    """The non-zero totals as one line: "2 papers · 1 patent". Empty when there is nothing to count."""
    words = (
        ("papers", "paper", "papers"),
        ("patents", "patent", "patents"),
        ("wins", "win", "wins"),
        ("other", "other", "other"),
    )
    return " · ".join(f"{counts[key]} {one if counts[key] == 1 else many}" for key, one, many in words if counts[key])


def dashboard_block(user, queryset, always=False):
    """The dashboard's Achievements card: queue, showcase and totals for the given achievements."""
    queue = queue_for(user)
    items = showcase(queryset)
    count = queue.count()
    counts = totals(queryset)
    return {
        "to_verify": list(queue.select_related("project__batch").prefetch_related("students__user")[:5]),
        "to_verify_count": count,
        "showcase": items,
        "totals": counts,
        "totals_text": totals_text(counts),
        "show": always or bool(items or count),
    }
