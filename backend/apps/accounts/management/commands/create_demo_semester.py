import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.academics.models import Branch, Faculty, Section, Student, YearDefinition
from apps.accounts.models import User
from apps.batches import services as batches
from apps.core import roles
from apps.reviews import services as reviews
from apps.years import services as years
from apps.years.models import AcademicYear

NAMES = [
    "Aditi R",
    "Arjun K",
    "Bhavana S",
    "Chirag M",
    "Deepa V",
    "Farhan A",
    "Gauri P",
    "Harish L",
    "Ishaan B",
    "Jaya N",
    "Meera T",
    "Rohan D",
    "Kavya S",
    "Nikhil P",
    "Pooja R",
    "Suresh G",
]


class Command(BaseCommand):
    help = "Activate a demo 2026–27 year with one Section ready for Batch formation (DEBUG only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is only for development (DEBUG=True).")
        head = User.objects.filter(userrole__role__code=roles.HEAD).first()
        if head is None:
            raise CommandError("Run create_demo_users first.")

        year = AcademicYear.objects.filter(status__in=["DRAFT", "ACTIVE"]).first() or years.create_year(head, 2026)
        sem = year.semesters.get(semester_no=1)
        if sem.status == "CONFIGURATION":
            start = datetime.date(year.start_year, 8, 10)
            if not sem.milestones.exists():
                years.replace_milestones(
                    head,
                    sem,
                    [
                        (name, start + datetime.timedelta(weeks=2 * i), "")
                        for i, name in enumerate(years.STANDARD_MILESTONES)
                    ],
                )
            if not sem.checklist_items.exists() or not sem.final_submission_deadline:
                years.save_final_submission(
                    head,
                    sem,
                    datetime.date(year.start_year, 11, 30),
                    [("Final Project Report", True), ("Source Code", True)],
                )
            if not hasattr(sem, "ranking"):
                years.set_ranking_weights(head, sem, 60, 20, 20)
            if not sem.reviews.exists():
                reviews.apply_preset(head, sem, "agreed-2026")
        if year.status == "DRAFT":
            years.activate_year(head, year)
        sem.refresh_from_db()

        cse, iv, sec2 = (
            Branch.objects.get(code="CSE"),
            YearDefinition.objects.get(year_number=4),
            Section.objects.get(code="II"),
        )
        for n, name in enumerate(NAMES, start=1):
            roll = f"22CS1{n:02d}"
            if not User.objects.filter(login_id=roll).exists():
                user = User.objects.create_user(roll, name, "Demo@2026", must_change_password=False)
                user.grant_role(roles.STUDENT)
                Student.objects.create(
                    user=user,
                    roll_number=roll,
                    branch=cse,
                    current_year=iv,
                    current_semester_no=7,
                    current_section=sec2,
                )
        for emp in ("EMP1088", "EMP1021F"):
            faculty = Faculty.objects.get(employee_id=emp)
            offering = batches.offering_for(sem, iv, cse, sec2)
            if not offering.mentor_assignments.filter(faculty=faculty, active=True).exists():
                batches.assign_mentor(head, sem, iv, cse, sec2, faculty)
        self.stdout.write(
            self.style.SUCCESS(
                f"{year.name} {sem.label} is active. IV CSE Section II has "
                f"{Student.objects.filter(current_section=sec2, current_year=iv, status='ACTIVE').count()} students "
                "and Mentors Dr. A. Kumar and Dr. S. Rao."
            )
        )
