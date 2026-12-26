from apps.core import permissions, roles
from apps.core.permissions import deny


def _active_faculty(user, target):
    """The Head of Projects must be an Active faculty member (BR-19, BR-42)."""
    faculty = getattr(target, "faculty", None) if hasattr(target, "faculty") else None
    if faculty is None:
        return deny("Only a faculty member can be made Head of Projects.")
    if faculty.status != "ACTIVE" or not target.is_active:
        return deny("Only an active faculty member can be made Head of Projects.")
    return None


def mentor_password_reset_members(user):
    from apps.academics.models import Faculty
    from apps.batches.models import BatchMember
    from apps.years.models import AcademicYear, SemesterProject

    return BatchMember.objects.filter(
        batch__mentor_assignment__active=True,
        batch__mentor_assignment__faculty__status=Faculty.Status.ACTIVE,
        batch__mentor_assignment__faculty__user=user,
        batch__mentor_assignment__faculty__user__is_active=True,
        batch__mentor_assignment__faculty__user__roles__code=roles.MENTOR,
        batch__offering__semester__status=SemesterProject.Status.ACTIVE,
        batch__offering__semester__academic_year__status=AcademicYear.Status.ACTIVE,
        enrollment__student__user__roles__code=roles.STUDENT,
        enrollment__student__user__is_staff=False,
        enrollment__student__user__is_superuser=False,
    ).exclude(enrollment__student__user__roles__code__in=set(roles.ALL_ROLES) - {roles.STUDENT})


def _mentor_password_reset_allowed(user, member):
    if not user.has_role(roles.MENTOR):
        return deny("Your role does not allow this action.")
    if member is not None and not mentor_password_reset_members(user).filter(
        pk=member.pk, enrollment__student__user_id=member.enrollment.student.user_id
    ).exists():
        return deny("Choose a student in one of your current batches.")
    return None


def hod_access_decision(user, obj=None):
    """HoD access requires an active HoD login, an active linked Faculty record and at least one assigned branch.

    The Principal sees what every HoD sees and needs neither."""
    from .models import HodAppointment

    if user.has_role(roles.PRINCIPAL):
        return None
    if not user.has_role(roles.HOD):
        return deny("Your role does not allow this action.")
    appointment = HodAppointment.objects.select_related("faculty").filter(user=user).first()
    if appointment is None:
        return deny("No Head of Department appointment is linked to this account.")
    if appointment.faculty.status != "ACTIVE":
        return deny("Your faculty record is not active.")
    if not appointment.branch_assignments.exists():
        return deny("No branches are currently assigned to your Head of Department account.")
    return None


permissions.register("user.list", [roles.ADMIN, roles.HEAD])
permissions.register("user.reset_password", [roles.ADMIN])
permissions.register("user.reset_student_password", [roles.MENTOR], state=[_mentor_password_reset_allowed])
permissions.register("user.assign_head", [roles.ADMIN], state=[_active_faculty])  # BR-19, BR-20
permissions.register("hod.manage", [roles.ADMIN, roles.HEAD])
permissions.register("leader.manage", [roles.ADMIN])  # the Principal's and the Chairman's logins (BR-343)
# The pages made for the Chairman (BR-346). The Head chooses the projects for visitors.
permissions.register("chairman.view", [roles.HEAD, roles.PRINCIPAL, roles.CHAIRMAN])
permissions.register("hod.restore", [roles.ADMIN])
permissions.register("hod.view", [roles.HOD, roles.PRINCIPAL], state=[hod_access_decision])
# Scoped HoD reports only: never the general report.export, whose reports include unreleased marks.
permissions.register("hod.export", [roles.HOD], state=[hod_access_decision])
