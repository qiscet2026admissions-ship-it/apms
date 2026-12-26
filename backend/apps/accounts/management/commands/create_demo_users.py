import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.academics.models import Branch, Department, Faculty, Section, Student, YearDefinition
from apps.accounts import leaders
from apps.accounts import services as accounts
from apps.accounts.demo_media import attach_photo
from apps.accounts.models import User
from apps.core import roles
from apps.core.permissions import ActionNotAllowed

# login_id, name, roles, must change password, faculty department / student placement
DEMO_USERS = [
    ("EMP0001", "Admin Office", [roles.ADMIN], False, None),
    ("EMP1021", "Dr. S. Rao", [roles.HEAD], False, "CSE"),
    ("EMP1021F", "Dr. S. Rao", [roles.MENTOR, roles.REVIEWER], False, "CSE"),  # her faculty login
    ("EMP1088", "Dr. A. Kumar", [roles.MENTOR, roles.REVIEWER], False, "CSE"),
    ("EMP1102", "Dr. P. Shah", [roles.REVIEWER], False, "ECE"),
    ("EMP1005", "Dr. M. Iyer", [roles.REVIEWER], False, "CSE"),  # also Head of Department: see HOD below
    ("22CS041", "Priya N", [roles.STUDENT], False, ("CSE", 4, 7, "II")),
    ("22CS099", "New Student", [roles.STUDENT], True, ("CSE", 4, 7, "II")),
]

# A dedicated Head of Department login for a faculty member, as an Admin appoints one (BR-323).
HOD = {"login_id": "HOD_CSE_ECE", "faculty": "EMP1005", "branches": ["CSE", "ECE"], "admin": "EMP0001"}

# The two logins Admin gives to one person each (BR-343): role, login ID, name, phone.
LEADERS = [
    (roles.PRINCIPAL, "PRINCIPAL", "Dr. L. Verma", "9000003001"),
    (roles.CHAIRMAN, "CHAIRMAN", "Mr. H. Mehta", "9000003002"),
]


def demo_contact(employee_id, full_name):
    """A demo faculty member's email on the reserved .example domain, and a mobile of 90000 + the ID's digits:
    "Dr. A. Kumar", EMP1088 -> a.kumar@college.example, 9000001088."""
    handle = re.sub(r"\.+", ".", full_name.removeprefix("Dr. ").replace(" ", ".")).lower()
    return {"email": f"{handle}@college.example", "phone": "9" + re.sub(r"\D", "", employee_id).rjust(9, "0")}


class Command(BaseCommand):
    help = "Create demo master data and users for local development (refuses to run when DEBUG is off)."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="Demo@2026", help="Password for every demo user.")

    def handle(self, *args, password, **options):
        if not settings.DEBUG:
            raise CommandError("Demo users are only for development (DEBUG=True).")
        departments = {
            code: Department.objects.get_or_create(code=code, defaults={"name": name})[0]
            for code, name in [("CSE", "Computer Science"), ("ECE", "Electronics")]
        }
        for code, dept in departments.items():
            Branch.objects.get_or_create(code=code, defaults={"department": dept, "name": dept.name})
        for code in ["I", "II", "III"]:
            Section.objects.get_or_create(code=code, defaults={"display_name": f"Section {code}"})

        for login_id, name, role_codes, must_change, extra in DEMO_USERS:
            user = User.objects.filter(login_id=login_id).first()
            if user is None:
                user = User.objects.create_user(login_id, name, password, is_staff=roles.ADMIN in role_codes)
            user.must_change_password = must_change
            fields = ["must_change_password"]
            if isinstance(extra, str) and not (user.email or user.phone):  # faculty: contacts for the HoD pages
                for field, value in demo_contact(login_id, name).items():
                    setattr(user, field, value)
                fields += ["email", "phone"]
            user.save(update_fields=fields)
            for code in role_codes:
                user.grant_role(code)
            if isinstance(extra, str):
                Faculty.objects.get_or_create(
                    user=user, defaults={"employee_id": login_id, "department": departments[extra]}
                )
            elif isinstance(extra, tuple):
                branch, year, semester, section = extra
                student, _ = Student.objects.get_or_create(
                    user=user,
                    defaults={
                        "roll_number": login_id,
                        "branch": Branch.objects.get(code=branch),
                        "current_year": YearDefinition.objects.get(year_number=year),
                        "current_semester_no": semester,
                        "current_section": Section.objects.get(code=section),
                    },
                )
                attach_photo(student)
            self.stdout.write(f"{login_id:8}  {name:14}  {', '.join(roles.LABELS[c] for c in role_codes)}")
        self._appoint_hod(password)
        self._give_leaders(password)
        self.stdout.write(self.style.SUCCESS(f"Password for all: {password}"))

    def _give_leaders(self, password):
        admin = User.objects.get(login_id=HOD["admin"])
        for role, login_id, name, phone in LEADERS:
            user = leaders.holder(role)
            if user is None:
                user = leaders.give(admin, role, full_name=name, login_id=login_id, phone=phone, password=password)
                accounts.password_changed(user)  # signs in with the demo password, like every demo login
            self.stdout.write(f"{user.login_id:8}  {user.full_name:14}  {roles.LABELS[role]}")

    def _appoint_hod(self, password):
        if not User.objects.filter(login_id=HOD["login_id"]).exists():
            try:
                appointment = accounts.appoint_hod(
                    User.objects.get(login_id=HOD["admin"]),
                    faculty=Faculty.objects.get(employee_id=HOD["faculty"]),
                    login_id=HOD["login_id"],
                    initial_password=password,
                    branches=Branch.objects.filter(code__in=HOD["branches"]),
                )
            except ActionNotAllowed as exc:
                raise CommandError(f"Head of Department login {HOD['login_id']}: {exc.reason}") from None
            accounts.password_changed(appointment.user)  # signs in with the demo password, like every demo login
        hod = User.objects.get(login_id=HOD["login_id"])
        branches = ", ".join(HOD["branches"])
        self.stdout.write(f"{hod.login_id:8}  {hod.full_name:14}  {roles.LABELS[roles.HOD]} ({branches})")
