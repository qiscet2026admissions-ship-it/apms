"""Find a person from the Admin dashboard, with the pages that fix their record."""

from django.db.models import Case, Count, Q, When
from django.template.defaultfilters import pluralize
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.batches import workspace
from apps.batches.models import BatchMember, MentorAssignment
from apps.core import roles

from . import viz

SHORTEST = 2  # fewer characters match half the college
FIXES = (("Edit", "edit"), ("Change status", "status"), ("Correct record", "correct"))


def find(query, semester, limit=5, now=None):
    """(rows, total) for the people All Users lists for the same text, the likeliest first."""
    query = query.strip()
    if len(query) < SHORTEST:
        return [], 0
    found = User.objects.filter(Q(login_id__icontains=query) | Q(full_name__icontains=query))
    begins = Q(login_id__istartswith=query) | Q(full_name__istartswith=query) | Q(full_name__icontains=f" {query}")
    likeliest = Case(When(login_id__iexact=query, then=0), When(begins, then=1), default=2)
    users = list(
        found.select_related("student__current_year", "student__branch", "student__current_section", "faculty")
        .prefetch_related("roles")
        .order_by(likeliest, "full_name", "login_id")[:limit]
    )
    batches, sections = _batches(users, semester), _sections_mentored(users, semester)
    rows = [_row(user, semester, batches, sections, now or timezone.now()) for user in users]
    return rows, len(rows) if len(rows) < limit else found.count()


def _batches(users, semester):
    members = BatchMember.objects.filter(enrollment__student__user__in=users, batch__offering__semester=semester)
    return {m.enrollment.student_id: m.batch for m in members.select_related("enrollment", "batch__offering")}


def _sections_mentored(users, semester):
    assignments = MentorAssignment.objects.filter(faculty__user__in=users, active=True, offering__semester=semester)
    return dict(assignments.order_by().values_list("faculty__user").annotate(Count("pk")))


def _row(user, semester, batches, sections, now):
    student, faculty = getattr(user, "student", None), getattr(user, "faculty", None)
    record = student or faculty
    batch = batches.get(student.pk) if student else None
    active = record is None or record.status == record.Status.ACTIVE
    return {
        "name": user.full_name,
        "login_id": user.login_id,
        "place": _class(student) if student else _duties(user, semester, sections.get(user.pk, 0)),
        "batch": _batch_place(student, batch) if batch else None,
        "no_batch": bool(
            student
            and semester
            and active
            and not batch
            and student.current_year
            and student.current_year.project_required
        ),
        "status": record.get_status_display() if not active else "" if user.is_active else "Inactive",
        "signed_in": viz.signed_in(user, now),
        "actions": _fixes(user, "student" if student else "faculty" if faculty else "", record),
    }


def _batch_place(student, batch):
    """The student's Batch, naming its Section when that is no longer the student's own.

    Edit changes a student's Section at once; their Batch place stays in the old one until someone moves it.
    """
    offering = batch.offering
    here = (offering.year_id, offering.section_id) == (student.current_year_id, student.current_section_id)
    here = here and offering.branch_id in (None, student.branch_id)  # a Prime Section takes every branch
    return {
        "number": batch.number,
        "url": workspace.student_url(offering, student, ""),
        "left_in": "" if here else offering,
    }


def _class(student):
    section = student.current_section
    parts = (student.current_year, student.branch.code, section and f"Section {section.label}")
    return " · ".join(str(part) for part in parts if part)


def _duties(user, semester, sections):
    held = roles.held_roles(user)
    if roles.MENTOR in held:
        held = [code for code in held if code != roles.REVIEWER]  # nearly every Mentor reviews too
    names = {code: roles.LABELS[code] for code in held}
    if semester and roles.MENTOR in held:
        names[roles.MENTOR] = f"Mentor in {sections} Section{pluralize(sections)}" if sections else "Mentor, no Section"
    return " · ".join(names.values()) or "No role"


def _fixes(user, kind, record):
    """Each page returns to the dashboard once saved. An account without a record has only its password to fix."""
    pages = [("Reset password", reverse("accounts:reset_password", args=[user.pk]))]
    if record:
        pages += [(label, reverse(f"academics:{kind}_{page}", args=[record.pk])) for label, page in FIXES]
    return [{"label": label, "url": f"{url}?next=%2F"} for label, url in pages]
