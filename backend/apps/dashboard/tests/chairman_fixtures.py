"""Six projects a person can count by hand, for the Chairman's pages. It is Wednesday 16 September 2026.

| Project | Branches     | Year | Title              | TRL | Field | Steps finished                 |
|---------|--------------|------|--------------------|-----|-------|--------------------------------|
| A       | CSE          | IV   | Smart Irrigation   | 5   | IoT   | 1 on 6 Sep, 2 on Tuesday       |
| B       | CSE          | IV   | -                  | 1   | -     | none                           |
| P1      | CSE, ECE, ME | IV   | Blood Bank Finder  | 8   | Web   | all 3, over 30 days ago        |
| P2      | ECE          | IV   | Soil Sensor        | 4   | IoT   | 1 on 10 Sep                    |
| P3      | ME           | IV   | -                  | 2   | -     | none, but the project is ended |
| Y2      | ECE          | II   | attendance Kiosk   | 1   | Other | none                           |

P1, P2 and P3 are in a Prime Section. Steps 1 and 2 were due on 10 August and 10 September; step 3 is due on
30 November.
"""

import datetime
import re
from html import unescape
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.academics.models import ProjectDomain, Student
from apps.accounts import leaders
from apps.accounts.models import User
from apps.achievements.models import Achievement
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.batches.tests.test_hod_phase3_scope import prime_world  # noqa: F401  (fixture)
from apps.core import roles
from apps.dashboard.tests.test_dashboards import run, submit  # noqa: F401  (run is a fixture)
from apps.projects import services as projects
from apps.projects.models import MilestoneProgress, Project
from apps.results import services as results
from apps.reviews.models import Review
from apps.years.models import AcademicYear, SemesterProject
from conftest import enrollment_ids

A = Achievement


def main(html):
    """The words of the page itself, without the header and the menu."""
    words = re.sub(r"<[^>]+>", " ", html[html.index("<main") : html.index("</main>")])
    return " ".join(unescape(words).split())


def at(month, day, hour=12):
    return timezone.make_aware(datetime.datetime(2026, month, day, hour))


NOW = at(9, 16)


def finish(project, *moments):
    """Approve the first steps of a project, one at each moment."""
    projects.ensure_progress(project)
    for number, moment in enumerate(moments, 1):
        MilestoneProgress.objects.filter(project=project, definition__sequence_no=number).update(
            status=MilestoneProgress.Status.APPROVED, approved_at=moment
        )


@pytest.fixture
def chairman(make_user, head):
    admin = make_user("ADM_CH", roles=[roles.ADMIN])
    person = {"full_name": "Sri N. Rao", "login_id": "CHAIRMAN", "phone": "9849000001", "password": "Demo@2026"}
    user = leaders.give(admin, roles.CHAIRMAN, **person)
    User.objects.filter(pk=user.pk).update(must_change_password=False)
    return User.objects.get(pk=user.pk)


@pytest.fixture
def principal(make_user):
    return make_user("PRINCIPAL", roles=[roles.PRINCIPAL], full_name="Dr. K. Prasad", phone="9849000002")


@pytest.fixture
def college(run, prime_world, semester, master, make_student):  # noqa: F811
    head = run["head"]
    SemesterProject.objects.filter(pk=semester.pk).update(activated_at=at(7, 1))
    Student.objects.filter(roll_number="22CS102").update(branch=master["me"])  # P1 now has three branches
    make_student("23CS001", year=3, semester=5, section="I")  # a Year without projects
    for roll in ("25EC001", "25EC002"):
        make_student(roll, year=2, semester=3, section="I", branch="ece")
    place = (semester, master["years"][2], master["ece"], master["sections"]["I"])
    batches.assign_mentor(head, *place, run["kumar"].faculty)
    second_year = SectionOffering.objects.get(semester=semester, year=master["years"][2])
    batches.sync_enrollments(second_year)
    ids = enrollment_ids(second_year, "25EC001", "25EC002")
    y2 = batches.create_batch(run["kumar"], second_year, 1, ids, ids[0])

    found = {"A": run["b1"], "B": run["b2"], "P1": prime_world["b1"], "P2": prime_world["b2"], "P3": prime_world["b3"]}
    project = {name: batch.project for name, batch in {**found, "Y2": y2}.items()}
    field = {d.name: d for d in ProjectDomain.objects.all()}
    problem = "Fields are watered by guesswork.\nWater runs out in May."
    for name, values in {
        "A": {
            "title": "Smart Irrigation",
            "current_trl": 5,
            "domain": field["IoT"],
            "project_type": Project.ProjectType.INDUSTRY,
            "description": problem,
            "abstract": "A valve that opens when the soil is dry.",
            "technologies": "ESP32, moisture sensor",
        },
        "P1": {
            "title": "Blood Bank Finder",
            "current_trl": 8,
            "domain": field["Web"],
            "objectives": "Find donors near a hospital.",
        },
        "P2": {"title": "Soil Sensor", "current_trl": 4, "domain": field["IoT"]},
        "P3": {"current_trl": 2, "status": Project.Status.COMPLETED, "completed_at": at(9, 1)},
        "Y2": {"title": "attendance Kiosk", "domain": field["Other"]},
    }.items():
        Project.objects.filter(pk=project[name].pk).update(**values)
    finish(project["A"], at(9, 6), at(9, 15))
    finish(project["P1"], at(7, 20), at(7, 27), at(8, 3))
    finish(project["P2"], at(9, 10))
    Review.objects.filter(pk=run["r1"].pk).update(evaluation_deadline=at(10, 5))
    _achievements(head, semester, project)
    people = list(User.objects.all())  # names and numbers a page would give away if it showed them
    for user in people:
        if user.login_id != "PRINCIPAL":
            user.full_name, user.phone = f"Person {user.pk}", f"98480{user.pk:05d}"
    User.objects.bulk_update(people, ["full_name", "phone"])
    project = {name: Project.objects.get(pk=p.pk) for name, p in project.items()}
    return {**prime_world, **run, "project": project, "semester": semester}


def stop_the_clock(monkeypatch, module):
    """For this module it is NOW, so the words of its page do not depend on the day the test runs."""
    clock = {"localdate": timezone.localdate, "localtime": timezone.localtime, "now": lambda: NOW}
    monkeypatch.setattr(module, "timezone", SimpleNamespace(**clock))


def allow_marks(college):
    """Review 1 takes marks for the next ten years, whatever today's date is."""
    Review.objects.filter(pk=college["r1"].pk).update(evaluation_deadline=at(12, 31) + datetime.timedelta(days=3650))
    college["r1"].refresh_from_db()


def submit_marks(college):
    """Full marks from the Mentor and the Reviewer in Review 1 for both CSE Batches, released to the students."""
    allow_marks(college)
    for mentor, batch in ((college["kumar"], college["b1"]), (college["menon"], college["b2"])):
        submit(mentor, college["r1"], batch, "MENTOR")
        submit(college["shah"], college["r1"], batch, "REVIEWER")
    results.release(college["head"], college["r1"], college["o"])


def _achievements(head, semester, project):
    student = {s.roll_number: s for s in Student.objects.all()}
    earlier = AcademicYear.objects.create(
        name="2025–26", start_year=2025, end_year=2026, status="ARCHIVED", created_by=head
    )

    def add(day, title, kind, *rolls, of=None, status=A.Status.VERIFIED, year=semester.academic_year, **details):
        found = A.objects.create(
            kind=kind,
            scope=A.Scope.PROJECT if of else A.Scope.PERSONAL,
            project=of,
            status=status,
            academic_year=year,
            title=title,
            achieved_on=day,
            submitted_by=head,
            **details,
        )
        found.students.set(student[roll] for roll in rolls)

    day = datetime.date
    add(day(2026, 9, 1), "Drip valve", A.Kind.PATENT, of=project["A"], patent_status="PUBLISHED")
    add(day(2026, 9, 10), "Soil study", A.Kind.PAPER, "22EC102", "22CS001", indexing="SCOPUS")
    add(day(2026, 8, 20), "Donor search", A.Kind.PAPER, of=project["P1"], indexing="UGC_CARE")
    add(day(2026, 9, 12), "Smart India", A.Kind.COMPETITION, of=project["P2"], result="WINNER", level="NATIONAL")
    add(day(2026, 8, 1), "Quiz", A.Kind.COMPETITION, "22ME101", result="RUNNER_UP", level="COLLEGE")
    # None of these is earned this year: only took part, not checked yet, another year, another kind
    add(day(2026, 9, 14), "Expo", A.Kind.COMPETITION, of=project["A"], result="PARTICIPANT", level="STATE")
    add(day(2026, 9, 15), "New pump", A.Kind.PATENT, of=project["A"], status="SUBMITTED", patent_status="FILED")
    add(day(2025, 9, 15), "Old valve", A.Kind.PATENT, "22CS001", year=earlier, patent_status="GRANTED")
    add(day(2026, 9, 13), "Online course", A.Kind.OTHER, "22CS001")
