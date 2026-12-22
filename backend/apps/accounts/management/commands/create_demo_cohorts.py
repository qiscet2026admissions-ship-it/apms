import random

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.academics.models import Branch, Department, Faculty, Section, Student, YearDefinition
from apps.accounts.management.commands.create_demo_users import demo_contact
from apps.accounts.models import Role, User, UserRole
from apps.core import roles

# code, name, roll-number prefix
BRANCHES = [
    ("CSE", "Computer Science", "CS"),
    ("ECE", "Electronics", "EC"),
    ("EEE", "Electrical and Electronics", "EE"),
    ("MECH", "Mechanical", "ME"),
    ("CIVIL", "Civil", "CE"),
    ("IT", "Information Technology", "IT"),
    ("AIML", "Artificial Intelligence and Machine Learning", "AM"),
    ("DS", "Data Science", "DS"),
    ("CSBS", "Computer Science and Business Systems", "CB"),
    ("CHEM", "Chemical", "CH"),
]
SECTIONS = ["I", "II", "III", "IV", "V"]  # roll numbers use A–E for these
INTAKE = {4: "22", 3: "23", 2: "24", 1: "25"}  # roll numbers start with the year students joined
FIRST = (
    "Aarav Aditi Akhil Ananya Arjun Bhavana Charan Deepa Divya Farhan Gauri Harish Ishaan Jaya Karthik Kavya "
    "Lakshmi Manoj Meera Naveen Nikhil Pooja Pranav Priya Rahul Revathi Rohan Sai Sandeep Sneha Suresh Swathi "
    "Tejas Uma Varun Vidya Vikram Yamini"
).split()
INITIALS = "ABCDGKLMNPRSTV"


class Command(BaseCommand):
    help = (
        "Fill every Year × Branch × Section (Semester I) with Active demo students and add Mentor/Reviewer "
        "faculty (DEBUG only)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--per-section", type=int, default=60, help="Students in each Section (default 60).")
        parser.add_argument("--faculty", type=int, default=40, help="Mentor/Reviewer faculty (default 40).")
        parser.add_argument("--password", default="Demo@2026", help="Password for every new account.")
        parser.add_argument("--years", default="1,2,3,4", help="Year numbers to fill, comma-separated.")
        parser.add_argument("--branches", default="", help="Branch codes to fill (default: all ten).")
        parser.add_argument("--sections", default="", help="Section codes to fill (default: I–V).")
        parser.add_argument(
            "--only-empty", action="store_true", help="Leave a Section that already has students as it is."
        )

    def handle(self, *args, per_section, faculty, password, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is only for development (DEBUG=True).")
        wanted_years = {int(n) for n in options["years"].split(",") if n.strip()}
        years = list(YearDefinition.objects.filter(year_number__in=set(INTAKE) & wanted_years))
        if len(years) != len(set(INTAKE) & wanted_years):
            raise CommandError("Run create_demo_users first.")
        codes = {c.strip() for c in options["branches"].split(",") if c.strip()}
        self.branches = [b for b in BRANCHES if not codes or b[0] in codes]
        picked = {c.strip() for c in options["sections"].split(",") if c.strip()}
        self.sections = [
            (letter, code) for letter, code in zip("ABCDE", SECTIONS, strict=True) if not picked or code in picked
        ]
        self.only_empty = options["only_empty"]
        self.rng = random.Random(2026)
        self.hashed = make_password(password)
        self.taken = set(User.objects.values_list("login_id", flat=True))

        with transaction.atomic():
            for code, name, _ in self.branches:
                dept, _ = Department.objects.get_or_create(code=code, defaults={"name": name})
                Branch.objects.get_or_create(code=code, defaults={"department": dept, "name": name})
            for _, code in self.sections:
                Section.objects.get_or_create(code=code, defaults={"display_name": f"Section {code}"})
            students = sum(self._students(year, per_section) for year in years)
            added = self._faculty(faculty)

        self.stdout.write(
            self.style.SUCCESS(
                f"{students} students and {added} faculty added. Semester I now has "
                f"{Student.objects.filter(status='ACTIVE').count()} Active students across {len(self.branches)} "
                f"branches × {len(self.sections)} Sections. Password for new accounts: {password}"
            )
        )

    def _users(self, logins, names, contact=False):
        return User.objects.bulk_create(
            User(
                login_id=login,
                full_name=name,
                password=self.hashed,
                must_change_password=False,
                **(demo_contact(login, name) if contact else {}),
            )
            for login, name in zip(logins, names, strict=True)
        )

    def _grant(self, users, *codes):
        for code in codes:
            role = Role.objects.get(code=code)
            UserRole.objects.bulk_create(UserRole(user=u, role=role) for u in users)

    def _students(self, year, per_section):
        semester_no = year.course_semester(1)
        created = 0
        for code, _, prefix in self.branches:
            branch = Branch.objects.get(code=code)
            for letter, section_code in self.sections:
                section = Section.objects.get(code=section_code)
                have = Student.objects.filter(
                    branch=branch,
                    current_year=year,
                    current_semester_no=semester_no,
                    current_section=section,
                    status="ACTIVE",
                ).count()
                if have and self.only_empty:
                    continue
                rolls, n = [], 0
                while len(rolls) < per_section - have:
                    n += 1
                    roll = f"{INTAKE[year.year_number]}{prefix}{letter}{n:02d}"
                    if roll not in self.taken:
                        rolls.append(roll)
                        self.taken.add(roll)
                names = [f"{self.rng.choice(FIRST)} {self.rng.choice(INITIALS)}" for _ in rolls]
                users = self._users(rolls, names)
                self._grant(users, roles.STUDENT)
                Student.objects.bulk_create(
                    Student(
                        user=u,
                        roll_number=u.login_id,
                        branch=branch,
                        current_year=year,
                        current_semester_no=semester_no,
                        current_section=section,
                    )
                    for u in users
                )
                created += len(users)
        return created

    def _faculty(self, count):
        """EMP2001, EMP2002 …, spread over the departments."""
        departments = list(Department.objects.filter(code__in=[b[0] for b in self.branches]).order_by("code"))
        ids = [f"EMP{2000 + n}" for n in range(1, count + 1)]
        new = [e for e in ids if e not in self.taken]
        self.taken.update(new)
        names = [f"Dr. {self.rng.choice(FIRST)} {self.rng.choice(INITIALS)}" for _ in new]
        users = self._users(new, names, contact=True)
        self._grant(users, roles.MENTOR, roles.REVIEWER)
        Faculty.objects.bulk_create(
            Faculty(user=u, employee_id=u.login_id, department=departments[int(u.login_id[-2:]) % len(departments)])
            for u in users
        )
        return len(users)
