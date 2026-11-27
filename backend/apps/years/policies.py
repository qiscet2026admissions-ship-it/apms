from apps.core import permissions, roles
from apps.core.permissions import deny

from .models import AcademicYear, SemesterProject

MANAGERS = [roles.ADMIN, roles.HEAD]  # Permission Matrix §8–9


def _is_draft(user, year):
    return None if year.status == AcademicYear.Status.DRAFT else deny("Only a Draft academic year can be activated.")


def _still_draft(user, year):
    if year.status == AcademicYear.Status.DRAFT:
        return None
    return deny("Only a Draft academic year can be discarded; an activated year is archived instead.")


def _semester_editable(user, semester):
    if semester.academic_year.status == AcademicYear.Status.ARCHIVED:
        return deny("Archived academic years are read-only.")
    if semester.status not in (SemesterProject.Status.CONFIGURATION, SemesterProject.Status.ACTIVE):
        return deny(f"{semester.label} is {semester.get_status_display()} and can no longer be changed.")
    return None


permissions.register("academic_year.manage", MANAGERS)
permissions.register("academic_year.view_draft", MANAGERS)  # BR-09
permissions.register("academic_year.activate", MANAGERS, state=[_is_draft])
permissions.register("academic_year.discard", MANAGERS, state=[_still_draft])  # decision D-06
permissions.register("semester.configure", MANAGERS, state=[_semester_editable])
permissions.register("semester.configure_milestones", MANAGERS, state=[_semester_editable])


def _semester_active(user, semester):
    return None if semester.status == SemesterProject.Status.ACTIVE else deny(f"{semester.label} is not active.")


def _year_active(user, year):
    return None if year.status == AcademicYear.Status.ACTIVE else deny("Only the active academic year can be archived.")


def _year_archived(user, year):
    return None if year.status == AcademicYear.Status.ARCHIVED else deny("This academic year is not archived.")


# Semester transition and archiving (UC-18, UC-19, Permission Matrix §8–9).
permissions.register("semester.complete", MANAGERS, state=[_semester_active])
permissions.register("academic_year.archive", MANAGERS, state=[_year_active])
permissions.register("academic_year.unarchive", MANAGERS, state=[_year_archived])
