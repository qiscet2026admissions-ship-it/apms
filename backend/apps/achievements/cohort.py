"""Where an achievement sits: Year, Branch, Semester, Section and Mentor, for the achievements table.

A project achievement takes them from its Batch. Any other takes them from its first student's Batch in the
achievement's academic year (the later semester when there are two), else from the student's own record, with no
Semester or Mentor.
"""

from dataclasses import dataclass

from django.db.models import F, Q

from apps.batches.models import BatchMember

NONE = "—"


@dataclass(frozen=True)
class Cohort:
    year: str = NONE
    branch: str = NONE
    semester: str = NONE
    section: str = NONE
    mentor: str = NONE


def _from_batch(batch):
    o = batch.offering
    return Cohort(
        year=str(o.year),
        branch=o.branch.code if o.branch_id else NONE,
        semester=f"{o.semester.academic_year.name} · {o.semester.label}",
        section=o.section.code,
        mentor=batch.mentor_assignment.faculty.user.full_name,
    )


def _from_student(student):
    return Cohort(
        year=str(student.current_year) if student.current_year else NONE,
        branch=student.branch.code,
        section=student.current_section.code if student.current_section else NONE,
    )


BATCH_FIELDS = (
    "offering__year",
    "offering__branch",
    "offering__section",
    "offering__semester__academic_year",
    "mentor_assignment__faculty__user",
)


def attach(achievements):
    """Set `a.cohort` on each achievement; returns them as a list. Students must be prefetched with
    branch, current_year and current_section; project Batches selected with BATCH_FIELDS."""
    items = list(achievements)
    loose = {a.pk: a.students.all()[0] for a in items if a.project is None and a.students.all()}
    batches = {}
    if loose:
        members = (
            BatchMember.objects.filter(
                enrollment__student__in=loose.values(),
                batch__offering__semester__academic_year_id__in={a.academic_year_id for a in items},
            )
            .select_related(*(f"batch__{f}" for f in BATCH_FIELDS), "enrollment")
            .order_by("batch__offering__semester__semester_no")
        )
        for m in members:  # the later semester wins
            batches[(m.enrollment.student_id, m.batch.offering.semester.academic_year_id)] = m.batch
    for a in items:
        if a.project is not None:
            a.cohort = _from_batch(a.project.batch)
        elif a.pk in loose:
            student = loose[a.pk]
            batch = batches.get((student.pk, a.academic_year_id))
            a.cohort = _from_batch(batch) if batch else _from_student(student)
        else:
            a.cohort = Cohort()
    return items


def where(**lookups):
    """Achievements whose Batch matches every Batch lookup (e.g. offering__section_id=3), by the rule above: the
    project's Batch, else a student's Batch in the achievement's academic year. One call keeps all lookups on the
    same Batch. A student with no Batch that year matches nothing here."""
    via_project = Q(**{f"project__batch__{k}": v for k, v in lookups.items()})
    via_student = Q(
        project__isnull=True,
        students__enrollments__offering__semester__academic_year=F("academic_year"),
        **{f"students__enrollments__membership__batch__{k}": v for k, v in lookups.items()},
    )
    return via_project | via_student
