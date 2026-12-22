from django.db.models import Q

from apps.core import roles

from .models import AcademicYear, SemesterProject


def closed_semesters(path=""):
    return Q(**{f"{path}status__in": SemesterProject.CLOSED_STATUSES}) | Q(
        **{f"{path}academic_year__status": AcademicYear.Status.ARCHIVED}
    )


def visible_semesters(user, qs):
    """Closed semesters are visible to managers, HoDs (current year only) and Mentors with a Batch in the semester."""
    if user.role_codes() & {roles.ADMIN, roles.HEAD}:
        return qs
    if user.has_role(roles.HOD):
        return qs.filter(
            academic_year__status=AcademicYear.Status.ACTIVE,
            status__in=(SemesterProject.Status.ACTIVE, *SemesterProject.CLOSED_STATUSES),
        )
    visible = ~closed_semesters()
    if user.has_role(roles.MENTOR):
        visible |= Q(offerings__batches__mentor_assignment__faculty__user=user)
    return qs.filter(visible).distinct()
