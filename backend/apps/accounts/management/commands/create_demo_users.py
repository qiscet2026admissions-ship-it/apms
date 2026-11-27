from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.academics.models import Branch, Department, Faculty, Section, Student, YearDefinition
from apps.accounts.models import User
from apps.core import roles

# login_id, name, roles, must change password, faculty department / student placement
DEMO_USERS = [
    ("EMP0001", "Admin Office", [roles.ADMIN], False, None),
    ("EMP1021", "Dr. S. Rao", [roles.HEAD], False, "CSE"),
    ("EMP1021F", "Dr. S. Rao", [roles.MENTOR, roles.REVIEWER], False, "CSE"),  # her faculty login
    ("EMP1088", "Dr. A. Kumar", [roles.MENTOR, roles.REVIEWER], False, "CSE"),
    ("EMP1102", "Dr. P. Shah", [roles.REVIEWER], False, "ECE"),
    ("22CS041", "Priya N", [roles.STUDENT], False, ("CSE", 4, 7, "II")),
    ("22CS099", "New Student", [roles.STUDENT], True, ("CSE", 4, 7, "II")),
]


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
            user.save(update_fields=["must_change_password"])
            for code in role_codes:
                user.grant_role(code)
            if isinstance(extra, str):
                Faculty.objects.get_or_create(
                    user=user, defaults={"employee_id": login_id, "department": departments[extra]}
                )
            elif isinstance(extra, tuple):
                branch, year, semester, section = extra
                Student.objects.get_or_create(
                    user=user,
                    defaults={
                        "roll_number": login_id,
                        "branch": Branch.objects.get(code=branch),
                        "current_year": YearDefinition.objects.get(year_number=year),
                        "current_semester_no": semester,
                        "current_section": Section.objects.get(code=section),
                    },
                )
            self.stdout.write(f"{login_id:8}  {name:14}  {', '.join(roles.LABELS[c] for c in role_codes)}")
        self.stdout.write(self.style.SUCCESS(f"Password for all: {password}"))
