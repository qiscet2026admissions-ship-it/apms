"""Evaluation screen: earlier reviews' remarks (never marks) and the Batch's progress register since its last review."""

import datetime

from django.urls import reverse
from django.utils import timezone

from apps.evaluations import services as evals
from apps.projects.models import ProgressAttendance, ProgressLog
from apps.results.tests.test_results_rankings import FULL, marks, world  # noqa: F401  (fixture)
from apps.reviews import scheduling
from conftest import mark_published

R1_REVIEWER = "Rework the sensor calibration before Review 2."
R1_MENTOR = "Team needs weekly stand-ups."


def _review_1(w):
    """Batch 1's Review 1, submitted by both evaluators with remarks."""
    for kind, user, remark in (("MENTOR", w["kumar"], R1_MENTOR), ("REVIEWER", w["shah"], R1_REVIEWER)):
        ev = evals.get_or_start(user, w["r1"], w["b1"], kind)
        evals.submit(user, ev, marks(ev, {"22CS001": FULL, "22CS002": FULL}, FULL), [], remark)


def _review_2(w, make_faculty):
    r2 = w["semester"].reviews.get(number=2)
    iyer = make_faculty("EMP1201")
    scheduling.assign_reviewer(w["head"], r2, w["b1"], iyer)
    mark_published(r2)
    return r2, iyer.user


def _page(client, user, review, batch, kind):
    client.force_login(user)
    return client.get(reverse("evaluations:form", args=[review.pk, batch.pk, kind])).content.decode()


def _card(html, name):
    return html.split(f'class="card mb-3 {name}', 1)[1].split("</div>\n    </div>", 1)[0] if name in html else ""


def _log(project, days_ago, blockers="None", **fields):
    values = {"work_completed": "Wired the board", "pending_work": "Enclosure", "next_action": "Field test"}
    log = ProgressLog.objects.create(
        project=project, mentor=project.batch.mentor_assignment.faculty, issues_blockers=blockers, **(values | fields)
    )
    ProgressLog.objects.filter(pk=log.pk).update(created_at=timezone.now() - datetime.timedelta(days=days_ago))
    return log


# ------------------------------------------------------------------ earlier remarks


def test_a_later_reviewer_reads_the_earlier_reviewers_remarks_but_no_marks(client, world, make_faculty):  # noqa: F811
    _review_1(world)
    r2, iyer = _review_2(world, make_faculty)
    card = _card(_page(client, iyer, r2, world["b1"], "reviewer"), "eval-earlier")
    assert R1_REVIEWER in card and "Review 1 · Reviewer" in card
    assert R1_MENTOR not in card and "/ 6" not in card  # never the Mentor's remarks, never marks


def test_the_mentor_reads_the_reviewers_and_their_own_earlier_remarks(client, world, make_faculty):  # noqa: F811
    _review_1(world)
    r2, _ = _review_2(world, make_faculty)
    card = _card(_page(client, world["kumar"], r2, world["b1"], "mentor"), "eval-earlier")
    assert R1_REVIEWER in card and R1_MENTOR in card


def test_review_1_has_no_earlier_reviews(client, world):  # noqa: F811
    _review_1(world)
    assert "Earlier reviews" not in _page(client, world["shah"], world["r1"], world["b1"], "reviewer")


def test_unsubmitted_and_empty_remarks_are_left_out(world, make_faculty):  # noqa: F811
    ev = evals.get_or_start(world["shah"], world["r1"], world["b1"], "REVIEWER")
    evals.save_draft(world["shah"], ev, {}, [], "Draft thought")
    r2, _ = _review_2(world, make_faculty)
    assert evals.earlier_remarks(r2, world["b1"], "REVIEWER") == []


def test_a_long_remark_is_trimmed_with_more(client, world, make_faculty):  # noqa: F811
    _review_1(world)
    evals.Evaluation.objects.filter(kind="REVIEWER").update(remarks="Calibrate. " * 40)
    r2, iyer = _review_2(world, make_faculty)
    card = _card(_page(client, iyer, r2, world["b1"], "reviewer"), "eval-earlier")
    assert '<div class="eval-remark">' in card and "<details><summary>" in card
    summary = card.split("<summary>", 1)[1].split("</summary>", 1)[0]
    assert "Calibrate" not in summary and "more" in summary  # the control is named "more", not the whole remark
    assert '<span class="eval-remark-less">less</span>' in summary  # open, the control reads "less" and stays visible


def test_more_shows_only_when_the_clamp_cuts_text(client, world, make_faculty):  # noqa: F811
    _review_1(world)
    evals.Evaluation.objects.filter(kind="REVIEWER").update(remarks="Calibrate. " * 40)
    r2, iyer = _review_2(world, make_faculty)
    page = _page(client, iyer, r2, world["b1"], "reviewer")
    assert "t.scrollHeight > t.clientHeight + 1" in page and "d.hidden = !cut" in page  # no inert "more" on wide rows


def test_the_reviewer_is_told_who_reads_their_remarks(client, world):  # noqa: F811
    assert "Mentors and Reviewers of later reviews see these remarks." in _page(
        client, world["shah"], world["r1"], world["b1"], "reviewer"
    )
    assert "of later reviews see these remarks" not in _page(client, world["kumar"], world["r1"], world["b1"], "mentor")


# ------------------------------------------------------------------ progress register


def _ago(days):
    return timezone.localdate() - datetime.timedelta(days=days)


def test_register_splits_at_the_batchs_review_1_session(world, make_faculty):  # noqa: F811
    from apps.reviews.models import ReviewSession

    _review_1(world)
    ReviewSession.objects.filter(review=world["r1"]).update(date=_ago(10))
    evals.Evaluation.objects.filter(kind="REVIEWER").update(submitted_at=timezone.now())  # later than the session
    project = world["b1"].project
    _log(project, 20)
    new = _log(project, 5, blockers="Sensor supplier late")
    r2, _ = _review_2(world, make_faculty)
    reg = evals.progress_register(r2, world["b1"], project)
    assert reg["previous"] == world["r1"] and reg["since"] == _ago(10)
    assert reg["recent"] == [new] and reg["older"] == 1 and reg["blocker"]


def test_a_cancelled_session_falls_back_to_the_submission_day(world, make_faculty):  # noqa: F811
    from apps.reviews.models import ReviewSession

    _review_1(world)
    ReviewSession.objects.filter(review=world["r1"]).update(status="CANCELLED")
    evals.Evaluation.objects.filter(kind="REVIEWER").update(submitted_at=timezone.now() - datetime.timedelta(days=8))
    project = world["b1"].project
    _log(project, 12)
    r2, _ = _review_2(world, make_faculty)
    reg = evals.progress_register(r2, world["b1"], project)
    assert reg["since"] == _ago(8) and reg["recent"] == [] and reg["older"] == 1


def test_earlier_entries_link_to_the_project_register(client, world, make_faculty):  # noqa: F811
    """With nothing since the last review, the summary line points where the earlier entries are listed."""
    from apps.reviews.models import ReviewSession

    _review_1(world)
    ReviewSession.objects.filter(review=world["r1"]).update(status="CANCELLED")
    evals.Evaluation.objects.filter(kind="REVIEWER").update(submitted_at=timezone.now() - datetime.timedelta(days=8))
    _log(world["b1"].project, 12)
    r2, iyer = _review_2(world, make_faculty)
    html = _page(client, iyer, r2, world["b1"], "reviewer")
    line = html.split('class="eval-register-line', 1)[1].split("</p>", 1)[0]
    target = reverse("projects:detail", args=[world["b1"].project.pk]) + "?tab=progress"
    assert f'<a href="{target}">1 earlier entry</a>' in line and "data-open-register" not in line
    summary = html.split('id="eval-register"', 1)[1].split("</summary>", 1)[0]
    assert "No entries since Review 1" in summary and "1 entry" not in summary  # counts what the card lists
    card = html.split('id="eval-register"', 1)[1].split("</details>", 1)[0]
    assert card.count("No entries since") == 1  # the empty row does not repeat the summary


def test_register_summary_names_recent_entries(client, world, make_faculty):  # noqa: F811
    """With a previous review, the summary count carries its noun like the plain count does."""
    from apps.reviews.models import ReviewSession

    _review_1(world)
    ReviewSession.objects.filter(review=world["r1"]).update(date=_ago(10))
    _log(world["b1"].project, 2)
    r2, iyer = _review_2(world, make_faculty)
    html = _page(client, iyer, r2, world["b1"], "reviewer")
    summary = html.split('id="eval-register"', 1)[1].split("</summary>", 1)[0]
    assert "1 entry since Review 1" in summary


def test_a_session_still_ahead_does_not_split_the_register(world, make_faculty):  # noqa: F811
    from apps.reviews.models import ReviewSession

    ReviewSession.objects.filter(review=world["r1"]).update(date=_ago(-5))  # Review 1 not held yet
    project = world["b1"].project
    log = _log(project, 2)
    r2, _ = _review_2(world, make_faculty)
    reg = evals.progress_register(r2, world["b1"], project)
    assert reg["previous"] is None and reg["recent"] == [log]


def test_the_latest_entry_comes_first(world):  # noqa: F811
    project = world["b1"].project
    new = _log(project, 1, blockers="Supplier late")
    _log(project, 9)
    reg = evals.progress_register(world["r1"], world["b1"], project)
    assert reg["latest"] == new and reg["recent"][0] == new and reg["blocker"]


def test_none_is_not_a_blocker(world):  # noqa: F811
    _log(world["b1"].project, 1, blockers="None")
    reg = evals.progress_register(world["r1"], world["b1"], world["b1"].project)
    assert not reg["blocker"] and not reg["recent"][0].has_blocker


def test_the_summary_line_opens_the_register(client, world):  # noqa: F811
    _log(world["b1"].project, 1, blockers="Sensor supplier late")
    html = _page(client, world["shah"], world["r1"], world["b1"], "reviewer")
    line = html.split('class="eval-register-line', 1)[1].split("</p>", 1)[0]
    assert (
        "Progress register:" in line and "1 entry" in line and "blocker noted" in line and "data-open-register" in line
    )
    assert 'id="eval-register"' in html and "Sensor supplier late" in html


def test_the_reviewer_sees_project_hour_attendance_and_the_mentor_evaluation_does_not(client, world):  # noqa: F811
    log = _log(world["b1"].project, 1)
    ProgressAttendance.objects.create(log=log, student=world["b1"].leader, present=False)
    reviewer = _page(client, world["shah"], world["r1"], world["b1"], "reviewer")
    card = reviewer.split('id="eval-hours"', 1)[1].split("</div>\n  </div>", 1)[0]
    assert "0 of 1" in card and "22CS001" in card and "Attendance unrecorded" in card
    mentor = _page(client, world["kumar"], world["r1"], world["b1"], "mentor")
    assert 'id="eval-hours"' not in mentor


def test_files_come_before_the_register(client, world):  # noqa: F811
    _log(world["b1"].project, 1)
    html = _page(client, world["shah"], world["r1"], world["b1"], "reviewer")
    assert (
        html.index("eval-files")
        < html.index("eval-progress")
        < html.index('id="eval-register"')
        < html.index("eval-attendance")
    )


def test_no_register_without_progress_view(client, world, monkeypatch):  # noqa: F811
    from apps.evaluations import views

    _log(world["b1"].project, 1)
    real = views.can
    monkeypatch.setattr(
        views, "can", lambda u, action, obj=None: False if action == "progress.view" else real(u, action, obj)
    )
    html = _page(client, world["shah"], world["r1"], world["b1"], "reviewer")
    assert 'id="eval-register"' not in html and "eval-register-line" not in html
