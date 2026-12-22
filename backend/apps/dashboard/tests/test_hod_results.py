"""HoD landing page results: Section figures inside every chart, released marks only."""

import datetime
import math
import re
from decimal import ROUND_HALF_UP, Decimal

import pytest

from apps.academics.models import Student
from apps.achievements.models import Achievement
from apps.batches import hod_scope
from apps.batches.tests.test_hod_phase3_scope import prime_world  # noqa: F401  (fixture)
from apps.core import roles
from apps.dashboard import hod, hod_results, viz
from apps.dashboard.tests.hod_fixtures import cse_hod  # noqa: F401  (fixture)
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.dashboard.tests.test_hod_sections import _offer
from apps.projects import services as projects
from apps.projects.models import MilestoneDefinition, MilestoneProgress, Project
from apps.results import services as results
from apps.results.tests.test_results_rankings import evaluate_all, world  # noqa: F401  (fixture)
from apps.reviews.models import Review
from apps.years.models import SemesterProject

pytestmark = pytest.mark.usefixtures("file_root")

# ------------------------------------------------------------------ pie geometry


def test_pie_slices_start_at_twelve_and_run_clockwise():
    s = viz.pie([("All completed", 3, "good"), ("Some not completed", 1, "low")])
    assert [x.d for x in s] == [
        "M50 50 L50.00 2.00 A48 48 0 1 1 2.00 50.00 Z",
        "M50 50 L2.00 50.00 A48 48 0 0 1 50.00 2.00 Z",
    ]
    assert [(x.x, x.y) for x in s] == [("70.36", "70.36"), ("29.64", "29.64")]
    assert [(x.label, x.count, x.tone, x.full) for x in s] == [
        ("All completed", 3, "good", False),
        ("Some not completed", 1, "low", False),
    ]


def test_pie_skips_zero_counts_and_draws_a_lone_slice_as_a_circle():
    (only,) = viz.pie([("A", 0, "good"), ("B", 5, "low")])
    assert (only.full, only.d, only.x, only.y, only.count) == (True, "", "50.00", "50.00", 5)


def test_pie_with_nothing_to_count_is_empty():
    assert viz.pie([("A", 0, "good")]) == []


def test_pie_puts_a_thin_slices_count_just_outside_its_rim():
    # 39 Sections in one band and one each in the next two: a 9° slice is narrower than its count
    big, mid, low = viz.pie([("A", 39, "good"), ("B", 1, "mid"), ("C", 1, "low")])
    assert (big.outside, mid.outside, low.outside) == (False, True, True)
    assert all(48 < math.dist((50, 50), (float(s.x), float(s.y))) < 60 for s in (mid, low))
    assert math.dist((float(mid.x), float(mid.y)), (float(low.x), float(low.y))) >= 8  # a digit apart


def test_pie_keeps_a_count_inside_a_slice_wide_enough_for_it():
    # one Section in fifteen is 24°: room enough inside
    _, one = viz.pie([("A", 14, "good"), ("B", 1, "mid")])
    assert not one.outside and math.dist((50, 50), (float(one.x), float(one.y))) < 48


# ------------------------------------------------------------------ Section figures


def _cards(user, params=None):
    scope = hod_scope.resolve_hod_scope(user, params or {}, require_access=False)
    rows = hod.batches(scope)
    return {c.key: c for c in hod_results.cards(scope, rows, hod.section_groups(scope, rows))}


def test_share_never_rounds_to_all_or_nothing_falsely():
    assert [hod_results.share(*p) for p in [(199, 200), (1, 400), (0, 5), (5, 5), (1, 2)]] == [99, 1, 0, 100, 50]


def test_cards_come_in_the_agreed_order(run, cse_hod):  # noqa: F811
    assert [(c.key, c.title) for c in _cards(cse_hod).values()] == [
        ("projects", "Projects completed"),
        ("milestones", "Milestones completed"),
        ("marks", "Average marks"),
        ("trl", "Target TRL reached"),
        ("achievements", "Achievements"),
        ("types", "Project types"),
    ]


def test_projects_completed_counts_each_section(run, semester, master, head, cse_hod):  # noqa: F811
    _offer(head, semester, master, "I", run["kumar"].faculty)  # a Section with no Batches
    Project.objects.filter(pk=run["b2"].project.pk).update(status=Project.Status.COMPLETED)
    card = _cards(cse_hod)["projects"]
    assert card.figure == "50%"
    assert card.lines == [
        hod_results.Line(
            "IV CSE",
            [
                hod_results.Value("I", "–", "none", "IV Year · CSE · Section I: none yet"),
                hod_results.Value("II", "50", "low", "IV Year · CSE · Section II: 50%"),
            ],
        )
    ]
    assert card.legend == [("All completed", "good"), ("Some not completed", "low"), ("None yet", "none")]
    assert [(s.label, s.count, s.tone) for s in card.slices] == [
        ("Some not completed", 1, "low"),
        ("None yet", 1, "none"),
    ]
    assert card.aria == "Projects completed by Section: All completed 0, Some not completed 1, None yet 1."


def test_milestones_completed_counts_approved_rows_over_every_milestone(run, semester, cse_hod):  # noqa: F811
    for b in (run["b1"], run["b2"]):
        projects.ensure_progress(b.project)
    MilestoneProgress.objects.filter(project=run["b1"].project, definition__sequence_no=1).update(status="APPROVED")
    milestones = MilestoneDefinition.objects.filter(semester=semester, active=True).count()
    card = _cards(cse_hod)["milestones"]
    expected = hod_results.share(1, 2 * milestones)
    assert card.figure == f"{expected}%"
    assert [(v.text, v.tone) for v in card.lines[0].values] == [(str(expected), "low")]
    assert card.legend == [("90% or more", "good"), ("75–89%", "mid"), ("Below 75%", "low")]


def test_target_trl_uses_the_latest_opened_review_with_one(run, semester, cse_hod):  # noqa: F811
    assert _cards(cse_hod)["trl"].empty  # Review 1 is only published
    Review.objects.filter(semester=semester, number=1).update(expected_trl=3, status=Review.Status.EVALUATION_OPEN)
    Project.objects.filter(pk=run["b1"].project.pk).update(current_trl=3)
    card = _cards(cse_hod)["trl"]
    assert card.figure == "50%"
    assert [(v.text, v.tone) for v in card.lines[0].values] == [("50", "mid")]
    assert card.legend == [("All projects", "good"), ("Half or more", "mid"), ("Under half", "low")]


def test_project_types_count_each_type_and_the_unset(run, cse_hod):  # noqa: F811
    Project.objects.filter(pk=run["b1"].project.pk).update(project_type=Project.ProjectType.RESEARCH)
    card = _cards(cse_hod)["types"]
    assert card.figure == "2" and card.lines == []
    assert [(s.label, s.count, s.tone) for s in card.slices] == [("Research", 1, "t2"), ("Type not set", 1, "none")]
    assert card.legend == [("Research", "t2"), ("Type not set", "none")]
    assert card.aria == "Project types: Research 1, Type not set 1."


def test_no_cards_without_permitted_batches(section, cse_hod):  # noqa: F811
    assert _cards(cse_hod) == {}


# ------------------------------------------------------------------ students: released marks, achievements


def _half_up(value):
    return int(Decimal(value).quantize(Decimal(1), ROUND_HALF_UP))


def test_marks_count_only_released_reviews(world, cse_hod):  # noqa: F811
    evaluate_all(world)
    assert _cards(cse_hod)["marks"].empty  # submitted but not released: an HoD sees no marks
    results.release(world["head"], world["r1"], world["o"])
    rows = [r for b in (world["b1"], world["b2"]) for r in results.batch_results(world["r1"], b)["rows"]]
    expected = _half_up(sum(r["total"] * 10 for r in rows) / len(rows))  # each out of 10, as a percentage
    card = _cards(cse_hod)["marks"]
    assert card.figure == str(expected)
    assert [(v.numeral, v.text) for v in card.lines[0].values] == [("II", str(expected))]


def _achievement(semester, by, status="VERIFIED", scope="PERSONAL", project=None, students=(), on=None):
    a = Achievement.objects.create(
        kind="COMPETITION",
        scope=scope,
        status=status,
        project=project,
        academic_year=semester.academic_year,
        title="Hackathon",
        achieved_on=on,
        submitted_by=by,
    )
    a.students.set(students)
    return a


def _semester_from_july(semester):
    SemesterProject.objects.filter(pk=semester.pk).update(
        activated_at=datetime.datetime(2026, 7, 1, tzinfo=datetime.UTC), completed_at=None
    )


def test_achievements_count_verified_project_and_dated_personal(run, semester, head, cse_hod):  # noqa: F811
    _semester_from_july(semester)
    student = run["b2"].members.first().enrollment.student
    _achievement(semester, head, scope="PROJECT", project=run["b1"].project, on=datetime.date(2026, 8, 1))
    _achievement(semester, head, students=[student], on=datetime.date(2026, 9, 1))
    _achievement(semester, head, students=[student], on=datetime.date(2026, 6, 1))  # before the semester began
    _achievement(semester, head, status="SUBMITTED", students=[student], on=datetime.date(2026, 9, 2))
    card = _cards(cse_hod)["achievements"]
    assert card.figure == "2"
    assert [(v.text, v.tone) for v in card.lines[0].values] == [("2", "mid")]


def test_a_section_with_batches_and_no_achievements_is_none_not_blank(run, cse_hod):  # noqa: F811
    card = _cards(cse_hod)["achievements"]
    assert card.figure == "0"
    assert [(v.text, v.tone) for v in card.lines[0].values] == [("0", "low")]


def test_prime_section_counts_only_the_hods_own_students(prime_world):  # noqa: F811
    w = prime_world
    _semester_from_july(w["semester"])
    cse_only = {"branch": str(w["master"]["cse"].pk)}
    ece_student = Student.objects.get(roll_number="22EC101")  # in Prime Batch 1 with two CSE students
    _achievement(w["semester"], w["head"], students=[ece_student], on=datetime.date(2026, 9, 1))

    def prime():
        card = _cards(w["hod_a"].user, cse_only)["achievements"]
        return [(v.text, v.tone) for line in card.lines if line.label == "IV Prime" for v in line.values]

    assert prime() == [("0", "low")]
    _achievement(
        w["semester"], w["head"], students=[Student.objects.get(roll_number="22CS101")], on=datetime.date(2026, 9, 1)
    )
    assert prime() == [("1", "mid")]


# ------------------------------------------------------------------ the landing page


def test_home_shows_the_six_cards_above_the_tiles(client, run, cse_hod):  # noqa: F811
    html = page(client, cse_hod, roles.HOD).content.decode()
    assert "{#" not in html  # a template comment never reaches the page
    assert html.index('class="hod-results"') < html.index("hod-years")
    assert re.findall(r'<h2 class="hod-result-title"[^>]*>([^<]+)</h2>', html) == [
        "Projects completed",
        "Milestones completed",
        "Average marks",
        "Target TRL reached",
        "Achievements",
        "Project types",
    ]
    assert 'aria-label="Projects completed by Section: All completed 0, Some not completed 1."' in html
    assert html.count('<p class="hod-result-empty">None yet</p>') == 2  # no released marks, no TRL target yet
    assert 'title="IV Year · CSE · Section II: 0%"' in html


def test_home_has_no_results_without_batches(client, section, cse_hod):  # noqa: F811
    html = page(client, cse_hod, roles.HOD).content.decode()
    assert "hod-years" in html and 'class="hod-results"' not in html
