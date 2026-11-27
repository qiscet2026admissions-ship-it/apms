import datetime

import pytest

from apps.batches import services as batches
from apps.core import roles
from apps.evaluations import services as evals
from apps.results import services as results
from apps.results.tests.test_results_rankings import FULL, marks
from apps.reviews import scheduling
from apps.reviews import services as review_services
from conftest import mark_published


def enr(o, *rolls):
    return [o.enrollments.get(student__roll_number=r).pk for r in rolls]


def page(client, user, role):
    client.force_login(user)
    session = client.session
    session["active_role"] = role
    session.save()
    response = client.get("/")
    assert response.status_code == 200
    return response


@pytest.fixture
def run(section, head, make_faculty, semester):
    """Batch 1 (Kumar: 001-002) and Batch 2 (Menon: 003-006); Review 1 published, Reviewer Shah for both."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002"), enr(o, "22CS001")[0])
    b2 = batches.create_batch(
        section["menon"], o, 2, enr(o, "22CS003", "22CS004", "22CS005", "22CS006"), enr(o, "22CS003")[0]
    )
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER])
    r1 = semester.reviews.get(number=1)
    review_services.update_settings(
        head,
        r1,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="COMMON",
        deadline=datetime.date(2099, 1, 1),
        expected_trl=None,
    )
    for b in (b1, b2):
        scheduling.assign_reviewer(head, r1, b, shah)
    mark_published(r1)
    r1.refresh_from_db()
    return {"o": o, "b1": b1, "b2": b2, "r1": r1, "shah": shah.user, **section, "head": head}


def submit(user, review, batch, kind):
    ev = evals.get_or_start(user, review, batch, kind)
    rolls = {m.enrollment.student.roll_number: FULL for m in evals.members(batch)}
    evals.submit(user, ev, marks(ev, rolls, FULL), [])


def test_head_sees_open_work_and_the_progress_matrix(client, run):
    response = page(client, run["head"], roles.HEAD)
    html = response.content.decode()
    # The open Section is named with the reviews it holds up (Review 1 is already scheduled for it).
    assert "1 Section blocks Review 2–3: Batches not finalised (IV Year · CSE · Section II)." in html
    stats = {s["label"]: s["value"] for s in response.context["stats"]}
    assert stats["Batches"] == 2 and stats["Students"] == 6
    matrix = response.context["matrix"]
    assert [r["project"].batch.number for r in matrix] == [1, 2]
    assert response.context["milestone_numbers"] == [1, 2, 3]
    assert response.context["selected"] == run["o"]


def test_head_is_told_when_results_can_be_released(client, run):
    for b, mentor in ((run["b1"], run["kumar"]), (run["b2"], run["menon"])):
        submit(mentor, run["r1"], b, "MENTOR")
        submit(run["shah"], run["r1"], b, "REVIEWER")
    html = page(client, run["head"], roles.HEAD).content.decode()
    assert "Review 1: results ready to release for 1 Section." in html


def test_mentor_sees_only_own_batches_and_pending_work(client, run):
    response = page(client, run["kumar"], roles.MENTOR)
    assert [c["batch"].number for c in response.context["cards"]] == [1]
    texts = [a["text"] for a in response.context["attention"]]
    assert any("Form and confirm the Batches" in t for t in texts)
    assert [(r["batch"].number, r["done"]) for r in response.context["evaluations"]] == [(1, False)]
    submit(run["kumar"], run["r1"], run["b1"], "MENTOR")
    response = page(client, run["kumar"], roles.MENTOR)
    assert [(r["batch"].number, r["done"]) for r in response.context["evaluations"]] == [(1, True)]


def test_the_selected_role_decides_what_the_dashboard_shows(client, run, head):
    """Faculty holding both roles see only the work of the role they selected (replaces BR-22's combined view)."""
    scheduling.assign_reviewer(head, run["r1"], run["b2"], run["kumar"].faculty)  # Kumar reviews Menon's Batch
    as_mentor = page(client, run["kumar"], roles.MENTOR).context
    assert [c["batch"].number for c in as_mentor["cards"]] == [1]
    assert [(r["batch"].number, r["kind"]) for r in as_mentor["evaluations"]] == [(1, "MENTOR")]
    assert {s["label"]: s["value"] for s in as_mentor["stats"]} == {"My Batches": 1}
    assert as_mentor["to_evaluate"] == 1  # counted in the My Evaluations header, not a tile
    as_reviewer = page(client, run["kumar"], roles.REVIEWER).context
    assert as_reviewer["cards"] == [] and not as_reviewer["is_mentor"]
    assert [(r["batch"].number, r["kind"]) for r in as_reviewer["evaluations"]] == [(2, "REVIEWER")]
    assert {s["label"]: s["value"] for s in as_reviewer["stats"]} == {"Batches I Review": 1}
    assert as_reviewer["to_evaluate"] == 1


def test_evaluations_page_follows_the_selected_role(client, run, head):
    from django.urls import reverse

    scheduling.assign_reviewer(head, run["r1"], run["b2"], run["kumar"].faculty)
    page(client, run["kumar"], roles.REVIEWER)
    table = client.get(reverse("evaluations:list")).content.decode().split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    # One role on screen: no "As" column; each button still names the role it opens.
    assert " as Reviewer</span>" in table and " as Mentor</span>" not in table and ">Reviewer</td>" not in table


def test_reviewer_worklist(client, run):
    response = page(client, run["shah"], roles.REVIEWER)
    stats = {s["label"]: s["value"] for s in response.context["stats"]}
    assert stats == {"Batches I Review": 2} and response.context["to_evaluate"] == 2
    assert not response.context["is_mentor"]
    submit(run["shah"], run["r1"], run["b1"], "REVIEWER")
    context = page(client, run["shah"], roles.REVIEWER).context
    stats = {s["label"]: s["value"] for s in context["stats"]}
    assert stats == {"Batches I Review": 2} and context["to_evaluate"] == 1


def test_student_summary_shows_released_marks_only(client, run):
    priya = run["b1"].members.get(enrollment__student__roll_number="22CS001").enrollment.student.user
    response = page(client, priya, roles.STUDENT)
    (review,) = response.context["reviews"]
    assert not review["released"] and review["score"] is None
    for b, mentor in ((run["b1"], run["kumar"]), (run["b2"], run["menon"])):
        submit(mentor, run["r1"], b, "MENTOR")
        submit(run["shah"], run["r1"], b, "REVIEWER")
    results.release(run["head"], run["r1"], run["o"])
    response = page(client, priya, roles.STUDENT)
    (review,) = response.context["reviews"]
    assert review["released"] and review["score"] == 10
    html = response.content.decode()
    assert '<strong>10</strong></a> <span class="text-secondary">/ 10</span>' in html
    assert 'aria-label="Review 1 marks: 10 of 10 (100%)"' in html  # the bar against the maximum


def test_student_without_a_batch(client, section):
    student = section["students"][5].user
    html = page(client, student, roles.STUDENT).content.decode()
    assert "You are not in a Batch yet" in html


def test_admin_dashboard(client, make_user, monkeypatch, tmp_path):
    monkeypatch.setenv("APMS_BACKUP_ROOT", str(tmp_path))
    make_user("22CS500", roles=[roles.STUDENT], must_change_password=True)
    admin = make_user("EMP0001", roles=[roles.ADMIN])
    texts = [a["text"] for a in page(client, admin, roles.ADMIN).context["attention"]]
    assert "1 user still on the default password." in texts
    assert "No Head of Projects is assigned." in texts
    assert "No backup has been made yet." in texts


def test_assigned_batches_lists_the_batches_a_reviewer_reviews(client, run, head):
    from django.urls import reverse

    scheduling.assign_reviewer(head, run["r1"], run["b2"], run["kumar"].faculty)  # Kumar mentors 1, reviews 2
    page(client, run["kumar"], roles.REVIEWER)
    html = client.get(reverse("projects:list")).content.decode()
    assert reverse("projects:detail", args=[run["b2"].project.pk]) in html
    assert reverse("projects:detail", args=[run["b1"].project.pk]) not in html
    page(client, run["kumar"], roles.MENTOR)
    html = client.get(reverse("projects:list")).content.decode()
    assert reverse("projects:detail", args=[run["b1"].project.pk]) in html


def test_head_is_told_about_review_setup_not_overdue_batches_the_chart_shows(client, run):
    items = {a["text"]: a["link"] for a in page(client, run["head"], roles.HEAD).context["attention"]}
    # Overdue milestones are charted in "Where Batches Are" on the same dashboard, so they are not an item.
    assert not any("overdue milestone" in t for t in items)
    assert any(t.startswith("Review 2: Set the evaluation deadline.") for t in items)
    # Review 1 is scheduled for the only Section, so nothing blocks it.
    assert not any(t.startswith("Review 1 cannot be scheduled") for t in items)


def test_head_set_up_steps_need_action_and_the_matrix_says_a_uniform_section_once(client, run):
    response = page(client, run["head"], roles.HEAD)
    levels = {a["text"]: a["level"] for a in response.context["attention"]}
    assert all(level != "info" for level in levels.values()), levels  # the Head's own steps, not information
    formation = next(t for t in levels if "Batches not finalised" in t)
    assert levels[formation] == "danger"  # a real blocker: red, as on the review page
    assert "<optgroup label=" in response.content.decode()  # Section choices grouped by Year


def test_matrix_summary_only_when_every_row_reads_the_same():
    from types import SimpleNamespace as N

    from apps.dashboard.services import matrix_summary

    current = N(definition=N(sequence_no=1), display="Overdue")
    row = {"approved": 0, "current": current, "issue": False, "project": N(current_trl=1, status="ACTIVE")}
    assert matrix_summary([row] * 12) == "All 12 Batches: M1 overdue · TRL 1"
    other = {**row, "project": N(current_trl=2, status="ACTIVE")}
    assert matrix_summary([row, other]) == "" and matrix_summary([row]) == ""
