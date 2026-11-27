from apps.core.permissions import can

from .models import AcademicYear, SemesterProject


def academic_context(request):
    """Header text for the academic year and semester being run (Interface §5)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    year = AcademicYear.objects.filter(status=AcademicYear.Status.ACTIVE).first()
    if year:
        semester = year.semesters.filter(status=SemesterProject.Status.ACTIVE).first()
        return {"academic_context": f"{year.name} | {semester.label}" if semester else year.name}
    if can(user, "academic_year.view_draft"):
        draft = AcademicYear.objects.filter(status=AcademicYear.Status.DRAFT).first()
        if draft:
            return {"academic_context": f"{draft.name} (Draft)"}
    return {}
