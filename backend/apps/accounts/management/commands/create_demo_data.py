import importlib
import io
import types

from django.apps import apps as django_apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.accounts import demo_clock as clock

# The data migrations that seed what every database needs: roles, years, sections, domains, stock catalog.
SEEDS = [
    ("apps.accounts.migrations.0002_seed_roles", "seed"),
    ("apps.accounts.migrations.0003_seed_hod_role", "seed_hod"),
    ("apps.accounts.migrations.0005_seed_principal_chairman", "seed"),
    ("apps.academics.migrations.0002_seed_years", "seed"),
    ("apps.academics.migrations.0005_seed_project_domains", "seed"),
    ("apps.academics.migrations.0006_year_project_optional", "optional_first_year"),
    ("apps.academics.migrations.0007_seed_prime_sections", "seed"),
    ("apps.stock.migrations.0001_initial", "seed_catalog"),
    ("apps.reviews.migrations.0007_project_room_venue", "link_project_rooms"),
]
# Besides the walkthrough Section (IV CSE II): the default extra Sections, 15 students each.
SMALL = {"years": "4", "branches": "CSE,ECE", "sections": "I,II,III", "per_section": 15, "faculty": 6}
# For the Head of Department (HOD_CSE_ECE): CSE Sections I–IV in II, III and IV Year, 10 students each. Formed after
# the Sections above, each with two new Mentors (EMP2007 to EMP2024), so the walkthrough Mentors keep their Batches.
HOD_SECTIONS = {"years": "2,3,4", "branches": "CSE", "sections": "I,II,III,IV", "per_section": 10, "faculty": 24}


class Command(BaseCommand):
    help = (
        "Build the stakeholder walkthrough in one go: IV CSE Section II halfway through the semester, a few other "
        "Sections with Review 1 released, CSE Sections in II, III and IV Year for the Head of Department, and the "
        "people, files and messages around them. Dates count from today. --reset empties the database first; "
        "--full adds about 12,000 students (DEBUG only)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete ALL data in this database first.")
        parser.add_argument("--full", action="store_true", help="Also fill every Year, Branch and Section.")

    def handle(self, *args, reset, full, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is only for development (DEBUG=True).")
        quiet = {"verbosity": 0, "stdout": io.StringIO()}
        if reset:
            name = connection.settings_dict.get("NAME")
            self.stdout.write(f"Emptying {connection.vendor} database {name} ...")
            call_command("flush", interactive=False, verbosity=0)
            self._seed()
        elif django_apps.get_model("years", "AcademicYear").objects.exists():
            raise CommandError("This database already has an academic year. Run again with --reset to rebuild it.")

        from apps.accounts.demo_story import Story

        with transaction.atomic():
            with clock.at(clock.day(clock.SEMESTER_START - 10)):
                call_command("create_demo_users", **quiet)
                call_command("create_demo_semester", **quiet)
                call_command("create_demo_cohorts", only_empty=True, **SMALL, **quiet)
                if full:
                    self.stdout.write("Adding every Year, Branch and Section (this takes a while) ...")
                    call_command("create_demo_cohorts", only_empty=True, **quiet)
            with clock.at(clock.day(clock.SEMESTER_START + 1)):
                call_command("create_demo_batches", **quiet)
                call_command("create_demo_cohorts", only_empty=True, **HOD_SECTIONS, **quiet)
                call_command("create_demo_batches", **quiet)
            Story().build()

        self.stdout.write(self.style.SUCCESS(SUMMARY.format(today=clock.anchor().strftime("%d %b %Y"))))

    def _seed(self):
        editor = types.SimpleNamespace(connection=connection)
        for module, function in SEEDS:
            getattr(importlib.import_module(module), function)(django_apps, editor)


SUMMARY = """Demo data ready as of {today}. Password for everyone: Demo@2026

  EMP1021      Head of Projects    Review 1 released in 6 Sections; Review 2 half marked; who is behind
  EMP1088      Mentor + Reviewer   Batch 1 (Industry) M6 to review; Batch 3 (Application) returned M5
  EMP1021F     Mentor + Reviewer   Batch 2 (Product) M5 waiting 5 days; Batch 4 (Research) overdue, challenged
  EMP1102      Reviewer            Review 2 marks to finish; the challenge on Batch 4
  HOD_CSE_ECE  Head of Department  CSE and ECE Sections by Year; Batches that need attention; read-only
  PRINCIPAL    Principal           Results of every branch side by side, then any branch as its HoD sees it; read-only
  CHAIRMAN     Chairman            Student projects on one page; any project with all APMS holds of it; read-only
  22CS041      Student             Batch 1 Leader: M6 sent early, hackathon verified, question answered
  22CS109      Student             Batch 3 Leader: M5 returned with the Mentor's notes, a reminder
  EMP0001      Admin               Users and feedback reports (feedback needs APMS_FEEDBACK_ENABLED=true)

Walkthrough script: docs/demo-walkthrough.md"""
