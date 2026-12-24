"""Projects, milestones, reviews, dates and project hours on Admin's dashboard: true to the records, absent without."""
# ruff: noqa: F811 (fixtures shared through admin_fixtures.py)

import datetime
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.achievements.models import Achievement
from apps.dashboard import overview, progress, viz
from apps.dashboard.services import active_semester
from apps.dashboard.tests.admin_fixtures import admin, backup, deadline, full, signed_in  # noqa: F401
from apps.evaluations import services as evaluations
from apps.projects.models import MilestoneProgress, ProgressAttendance, ProgressLog, Project
from apps.projects.tests.test_deliverable_review_fixes import _requirement
from apps.results.models import ResultRelease
from apps.reviews import scheduling
from conftest import service_marks

LATER = ("projects", "milestones", "reviews", "coming", "hours")  # the blocks tested here, by the ids of their headings


@pytest.fixture
def html(client, admin):
    client.force_login(admin)
    return lambda: " ".join(client.get("/").content.decode().split())


def _due(semester, number, days):
    """That milestone of the semester falls due in so many days."""
    moment = timezone.now() + datetime.timedelta(days=days)
    semester.milestones.filter(sequence_no=number).update(default_deadline=moment, offset_days=None)
    return moment


# ------------------------------------------------------------------ projects and achievements


def test_project_types_open_the_batches_that_have_them(client, admin, full):
    Project.objects.filter(batch__number=1).update(project_type="PRODUCT")
    found = progress.projects(active_semester())
    assert [(row["text"], row["n"]) for row in found["types"]] == [("Product / Prototype", 1)]
    assert found["untyped"]["n"] == 1
    client.force_login(admin)
    for row in (*found["types"], found["untyped"]):
        assert client.get(row["url"]).context["page"].paginator.count == row["n"]


def test_the_largest_type_comes_first_and_sets_the_scale(full, admin):
    Project.objects.filter(batch__number=1).update(project_type="PRODUCT")
    Project.objects.filter(batch__number=2).update(project_type="APPLICATION")
    found = progress.projects(active_semester())
    assert [row["text"] for row in found["types"]] == [
        "Application",
        "Product / Prototype",
    ]  # equal: as listed in a project
    assert [row["share"] for row in found["types"]] == [100, 100] and found["untyped"] is None


def _achieve(admin, kind="PAPER", status="VERIFIED", **extra):
    return Achievement.objects.create(
        title="A",
        kind=kind,
        scope="PERSONAL",
        submitted_by=admin,
        achieved_on=timezone.localdate(),
        status=status,
        **{"academic_year": active_semester().academic_year, **extra},
    )


def test_verified_achievements_of_the_year_by_kind(client, admin, full):
    _achieve(admin), _achieve(admin), _achieve(admin, kind="PATENT")
    _achieve(admin, status="SUBMITTED")
    found = progress.projects(active_semester())
    assert [(row["text"], row["n"]) for row in found["achievements"]] == [("Papers", 2), ("Patents", 1)]
    client.force_login(admin)
    for row in found["achievements"]:
        assert client.get(row["url"]).context["page"].paginator.count == row["n"]


# ------------------------------------------------------------------ milestones


def _milestones():
    semester = active_semester()
    return progress.milestones(semester, overview.batch_states(semester), timezone.now())


def test_milestones_up_to_the_next_one_due(admin, full):
    semester = active_semester()
    _due(semester, 2, days=3), _due(semester, 3, days=30)
    found = _milestones()
    assert found["years"] == ["IV Year"]
    assert [row["name"] for row in found["rows"]] == ["M1 Problem Selection", "M2 System Design"]
    assert found["rows"][1]["due"] == viz.day(timezone.now() + datetime.timedelta(days=3), year=False)


def test_a_milestone_counts_what_is_approved_waiting_and_late(admin, full):
    semester = active_semester()
    _due(semester, 2, days=3), _due(semester, 3, days=30)
    one, two = full["offering"].batches.order_by("number")
    first = deadline(one, days=9)
    assert _milestones()["rows"][0]["cells"] == [
        {"n": 0, "total": 2, "words": "2 waiting for the Mentor", "parts": [{"tone": "wait", "n": 2}]}
    ]
    MilestoneProgress.objects.filter(pk=first.pk).update(status="APPROVED")
    deadline(one, milestone=2, days=-3)
    _requirement(first.definition)
    deadline(two, days=1)
    m1, m2 = _milestones()["rows"]
    assert m1["cells"] == [
        {
            "n": 1,
            "total": 2,
            "words": "1 approved, 1 overdue, returned or blocked",
            "parts": [{"tone": "good", "n": 1}, {"tone": "bad", "n": 1}],
        }
    ]
    assert m2["cells"] == [{"n": 0, "total": 2, "words": "2 not there yet", "parts": [{"tone": "none", "n": 2}]}]


def test_a_milestone_every_batch_has_passed_is_left_out(admin, full):
    semester = active_semester()
    _due(semester, 2, days=3), _due(semester, 3, days=30)
    for batch in full["offering"].batches.all():
        MilestoneProgress.objects.filter(pk=deadline(batch, days=9).pk).update(status="APPROVED")
    assert [row["name"] for row in _milestones()["rows"]] == ["M2 System Design"]
    Project.objects.update(status="COMPLETED")
    assert _milestones() is None


# ------------------------------------------------------------------ reviews


def test_how_far_each_review_has_come(client, admin, review_world):
    w, today = review_world, timezone.localdate()
    row = progress.reviews(active_semester(), timezone.now())[0]
    assert (row["name"], row["sections"], row["of"]) == ("Review 1", 1, 1)
    assert (row["marks"], row["expected"], row["released"], row["week"]) == (0, 4, 0, 0)  # its session was yesterday
    evaluation = evaluations.get_or_start(w["kumar"], w["r1"], w["b1"], "MENTOR")
    evaluations.submit(w["kumar"], evaluation, service_marks(evaluation), [])
    second = active_semester().reviews.get(number=2)
    for days in (6, 7):
        scheduling.save_session(
            w["head"],
            second,
            w["o"],
            date=today + datetime.timedelta(days=days),
            start_time=datetime.time(10, 0),
            venue=w["venue"],
            batches=[w["b1"] if days == 6 else w["b2"]],
        )
    ResultRelease.objects.create(review=w["r1"], offering=w["o"], released_by=w["head"])
    one, two = progress.reviews(active_semester(), timezone.now())
    assert (one["marks"], one["expected"], one["released"]) == (1, 4, 1)
    assert (two["name"], two["sections"], two["week"], two["expected"]) == ("Review 2", 0, 1, 0)
    client.force_login(admin)
    for url in (one["url"], one["marks_url"], one["results_url"], two["sessions_url"]):
        assert client.get(url).status_code == 200


# ------------------------------------------------------------------ coming up


def _coming(now=None):
    return [(row["when"], row["what"]) for row in progress.coming_up(active_semester(), now or timezone.now())]


def test_the_next_dates_in_order(client, admin, full, head):
    semester, now = active_semester(), timezone.now()
    m2, m3 = _due(semester, 2, days=3), _due(semester, 3, days=30)
    review = semester.reviews.get(number=1)
    session = now + datetime.timedelta(days=5)
    marks, final = now + datetime.timedelta(days=9), now + datetime.timedelta(days=60)
    type(review).objects.filter(pk=review.pk).update(evaluation_deadline=marks)
    type(semester).objects.filter(pk=semester.pk).update(final_submission_deadline=final)
    venue = scheduling.save_venue(head, None, "Lab 9", 60)
    scheduling.save_session(
        head,
        review,
        full["offering"],
        date=timezone.localdate(session),
        start_time=datetime.time(10, 0),
        venue=venue,
        batches=list(full["offering"].batches.all()),
    )
    assert _coming() == [
        (viz.day(m2, year=False), "M2 System Design"),
        (viz.day(session, year=False), "Review 1: 1 session"),
        (viz.day(marks, year=False), "Marks for Review 1"),
        (viz.day(m3, year=False), "M3 Final Project Submission"),
        (viz.day(final, year=False), "Final submission"),
    ]
    client.force_login(admin)
    for row in progress.coming_up(active_semester(), now):
        assert client.get(row["url"]).status_code == 200, row["what"]


def test_the_sessions_of_a_review_are_one_row(admin, full, head):
    """In a review week every day has sessions: day by day they would push all other dates off the list."""
    review, venue = active_semester().reviews.get(number=1), scheduling.save_venue(head, None, "Lab 9", 60)
    for days, batch in zip((2, 4), full["offering"].batches.all(), strict=True):
        scheduling.save_session(
            head,
            review,
            full["offering"],
            date=timezone.localdate() + datetime.timedelta(days=days),
            start_time=datetime.time(10, 0),
            venue=venue,
            batches=[batch],
        )
    first, last = (viz.day(timezone.now() + datetime.timedelta(days=days), year=False) for days in (2, 4))
    rows = [(row["when"], row["what"], row["detail"]) for row in progress.coming_up(active_semester(), timezone.now())]
    assert [row for row in rows if "session" in row[1]] == [(first, "Review 1: 2 sessions", f"until {last}")]


def test_dates_ahead_and_weeks_leave_the_year_out(admin, full):
    """In December every coming date is next year's: "4 Jan" says enough, and fits."""
    semester, december = active_semester(), datetime.datetime(2026, 12, 23, 10, tzinfo=datetime.UTC)
    semester.milestones.filter(sequence_no=2).update(
        default_deadline=datetime.datetime(2027, 1, 4, 18, tzinfo=datetime.UTC), offset_days=None
    )
    coming = progress.coming_up(semester, december)
    assert ("4 Jan", "M2 System Design") in [(row["when"], row["what"]) for row in coming]
    found = progress.milestones(semester, overview.batch_states(semester), december)
    assert "4 Jan" in [row["due"] for row in found["rows"]]
    log = _meet(full["offering"].batches.first(), days=0)
    type(log).objects.filter(pk=log.pk).update(created_at=december)
    weeks = progress.hours(semester, datetime.datetime(2027, 1, 13, 10, tzinfo=datetime.UTC))["weeks"]
    assert [week["from"] for week in weeks] == ["3 Dec", "10 Dec", "17 Dec", "24 Dec", "31 Dec", "7 Jan"]


def test_a_milestone_is_one_row_at_the_semester_s_date(admin, full):
    """Approval in time gives a Batch dates of its own: with a row for each, the date of all others would drop off."""
    semester = active_semester()
    m2, m3 = _due(semester, 2, days=3), _due(semester, 3, days=30)
    one, two = full["offering"].batches.order_by("number")

    def rows():
        return [
            (row["when"], row["what"], row["detail"]) for row in progress.coming_up(active_semester(), timezone.now())
        ]

    deadline(one, milestone=2, days=-8)
    assert rows() == [
        (viz.day(m2, year=False), "M2 System Design", "1 Batch on another date"),
        (viz.day(m3, year=False), "M3 Final Project Submission", ""),
    ]
    late = deadline(two, milestone=2, days=1)
    assert rows()[0][2] == "2 Batches on other dates"
    MilestoneProgress.objects.filter(pk=late.pk).update(status="APPROVED")
    assert rows()[0][2] == "1 Batch on another date"


def test_what_is_over_or_far_down_the_list_is_not_coming_up(admin, full):
    """M1 to M3 were due before today, and a semester's worth of dates would bury the next ones."""
    assert _coming() == [] or all(not what.startswith("M") for _, what in _coming())
    semester = active_semester()
    for n in range(4, 12):
        semester.milestones.create(
            sequence_no=n, name=f"Step {n}", default_deadline=timezone.now() + datetime.timedelta(days=n)
        )
    assert [what for _, what in _coming()] == [f"M{n} Step {n}" for n in range(4, 10)]


# ------------------------------------------------------------------ project hours


def _meet(batch, days, present=(), absent=(), withdrawn=False):
    held = timezone.now() - datetime.timedelta(days=days)
    log = ProgressLog.objects.create(
        project=batch.project,
        mentor=batch.mentor_assignment.faculty,
        work_completed="a",
        pending_work="b",
        created_at=held,
        withdrawn_at=held if withdrawn else None,
    )
    for came, students in ((True, present), (False, absent)):
        for student in students:
            ProgressAttendance.objects.create(log=log, student=student, present=came)
    return log


def test_project_hours_of_the_last_days_and_weeks(admin, full):
    one, two = full["offering"].batches.order_by("number")
    first, second, third, *_ = full["students"]
    _meet(one, days=1, present=[first, second], absent=[third])
    _meet(one, days=6, present=[first, second, third])
    _meet(two, days=2, absent=full["students"][3:], withdrawn=True)  # taken back: it never counted
    _meet(two, days=15)
    _meet(two, days=50)
    found = progress.hours(active_semester(), timezone.now())
    assert (found["meetings"], found["batches"], found["attendance"]) == (2, 1, 83)
    assert [week["n"] for week in found["weeks"]] == [0, 0, 0, 1, 0, 2]
    assert found["weeks"][-1]["from"] == viz.day(timezone.now() - datetime.timedelta(days=6), year=False)


def test_no_attendance_without_a_meeting_this_week(admin, full):
    _meet(full["offering"].batches.first(), days=15, present=full["students"][:1])
    found = progress.hours(active_semester(), timezone.now())
    assert (found["meetings"], found["batches"], found["attendance"]) == (0, 0, None)


# ------------------------------------------------------------------ the page


def test_a_block_without_data_is_left_out(html, semester):
    """No Batch yet, and every date of this semester is over."""

    def shown():
        page = html()
        return [name for name in LATER if f'id="{name}-title"' in page]

    assert shown() == []
    type(semester).objects.update(final_submission_deadline=timezone.now() + datetime.timedelta(days=1))
    assert shown() == ["coming"]


def test_no_table_takes_a_serial_number_column(html, admin, review_world):
    """js/sno.js numbers the rows of every table on the site that does not decline; these tables have no room for it."""
    tables = re.findall(r"<table[^>]*>", html())
    assert len(tables) >= 4 and all("data-no-sno" in table for table in tables)


def test_every_block_with_data_is_shown(html, admin, review_world):
    Project.objects.filter(batch=review_world["b1"]).update(project_type="PRODUCT")
    _meet(review_world["b1"], days=1, present=review_world["students"][:1])
    _due(review_world["semester"], 3, days=3)
    page = html()
    # Of the bars, only those with a total stand on a track: 1 Batch of a type is not 100% of anything.
    assert re.findall(r'<b>(Product / Prototype|Faculty)</b><span class="([^"]*)"', page) == [
        ("Faculty", "adm-bar"),
        ("Product / Prototype", "adm-bar is-plain"),
    ]
    assert "<h3>Last 7 days</h3>" in page and "<h3>Meetings each week</h3>" in page
    where = [page.index(f'id="{name}-title"') for name in LATER]
    assert where == sorted(where) and page.index('id="mentors-title"') < where[0]
    assert reverse("reports:progress", args=[review_world["semester"].pk]) in page
