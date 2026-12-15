"""Head overview and Mentor monitoring (Mentor and Head dashboard plan, phase 3)."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import roles
from apps.dashboard import overview
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.disputes.models import Challenge
from apps.projects import deliverables
from apps.projects.deliverable_models import MilestoneDecision
from apps.projects.models import MilestoneProgress
from apps.projects.tests.test_deliverable_review_fixes import _file, _progress, _requirement, _submit

pytestmark = pytest.mark.usefixtures("file_root")


def _student(batch):
    return batch.members.select_related("enrollment__student__user").first().enrollment.student.user


def _state(semester, batch):
    return next(s for s in overview.batch_states(semester) if s.batch.pk == batch.pk)


def _overdue_ids(semester):
    return {s.batch.pk for s in overview.batch_states(semester) if s.state == overview.OVERDUE}


def _past(progress, days=4):
    MilestoneProgress.objects.filter(pk=progress.pk).update(
        effective_deadline=timezone.now() - datetime.timedelta(days=days)
    )


def test_the_m3_example_waits_on_the_mentor_not_the_students(run, semester):  # noqa: F811
    b1 = run["b1"]
    progress, _, submission = _submit(b1, _student(b1))  # on time
    _past(progress)  # four days later the deadline has passed
    state = _state(semester, b1)
    assert state.state == overview.AWAITING and f"V{submission.version_no} to review" in state.reason
    counts = overview.overview(semester)
    # Batch 1 counts once, as awaiting its Mentor; it adds nothing to the students' overdue count.
    assert counts["awaiting"] == 1 and not _overdue_ids(semester) & {b1.pk}
    # Approval removes the pending decision.
    MilestoneProgress.objects.filter(pk=progress.pk).update(status=MilestoneProgress.Status.APPROVED)
    assert "to review" not in _state(semester, b1).reason  # the next milestone takes over


def test_a_saved_draft_is_not_a_submission(run, semester):  # noqa: F811
    b1 = run["b1"]
    progress = _progress(b1)
    requirement = _requirement(progress.definition)
    deliverables.save_item(_student(b1), progress, requirement.pk, upload=_file(), revision=0)
    _past(progress)
    state = _state(semester, b1)
    assert state.state == overview.OVERDUE and "not submitted" in state.reason


def test_a_returned_item_is_changes_requested_not_overdue(run, semester, head):  # noqa: F811
    b1 = run["b1"]
    progress, _, submission = _submit(b1, _student(b1))
    MilestoneDecision.objects.create(
        progress=progress, submission=submission, kind=MilestoneDecision.Kind.RETURN, actor=run["kumar"]
    )
    _past(progress)
    assert _state(semester, b1).state == overview.CHANGES
    assert b1.pk not in _overdue_ids(semester)


def test_suspension_and_issues_block(run, semester, head):  # noqa: F811
    b1, b2 = run["b1"], run["b2"]
    progress = _progress(b1)
    MilestoneProgress.objects.filter(pk=progress.pk).update(submissions_suspended=True)
    Challenge.objects.create(
        project=b2.project, review=run["r1"], reviewer=run["shah"].faculty, original_trl=b2.project.current_trl
    )
    assert _state(semester, b1).state == overview.BLOCKED and "suspended" in _state(semester, b1).reason
    assert _state(semester, b2).reason == "Open milestone/TRL issue"
    assert overview.overview(semester)["blocked"] == 2


def test_a_milestone_with_nothing_to_submit_goes_to_the_mentor(run, semester):  # noqa: F811
    b1 = run["b1"]
    progress = _progress(b1)
    assert not progress.definition.requirements.exists()
    _past(progress)
    state = _state(semester, b1)
    assert state.state == overview.AWAITING and "progress check" in state.reason  # never "file missing"


def test_each_count_opens_exactly_the_batches_it_counts(client, run, semester):  # noqa: F811
    b1 = run["b1"]
    _past(_progress(b1))  # Batch 1: a direct milestone overdue -> the Mentor's progress check
    progress = _progress(run["b2"])
    _requirement(progress.definition, name="Report")
    _past(progress)
    response = page(client, run["head"], roles.HEAD)
    counts = response.context["overview"]
    for state in ("overdue", "awaiting", "blocked"):
        listed = client.get(reverse("dashboard:head_batches"), {"state": state})
        assert len(listed.context["rows"]) == counts[state], state
    rows = client.get(reverse("dashboard:head_batches"), {"state": "awaiting"}).context["rows"]
    assert all(r.mentor is not None for r in rows)  # each actionable Batch names its current Mentor
    # Unknown filters recover to an authorised view instead of an error.
    assert client.get(reverse("dashboard:head_batches"), {"state": "nope", "mentor": "x"}).status_code == 200
    assert page(client, run["head"], roles.HEAD).status_code == 200
    assert client.get("/", {"view": "mentors", "year": "zz", "branch": "-1"}).status_code == 200


def test_only_the_head_opens_the_batch_lists(client, run):  # noqa: F811
    page(client, run["kumar"], roles.MENTOR)
    assert client.get(reverse("dashboard:head_batches")).status_code == 404


def test_mentors_view_has_one_row_per_mentor(client, run, semester, master, head):  # noqa: F811
    from apps.batches import services as batches

    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], run["kumar"].faculty)
    response = page(client, run["head"], roles.HEAD)
    response = client.get("/", {"view": "mentors"})
    rows = {r["faculty"].user.pk: r for r in response.context["mentor_rows"]}
    assert len([r for r in response.context["mentor_rows"] if r["faculty"].user == run["kumar"]]) == 1
    assert rows[run["kumar"].pk]["batches"] == 1 and rows[run["menon"].pk]["batches"] == 1
    html = response.content.decode()
    assert "No entry recorded" in html
    assert "score" not in html.lower().split('id="progress"', 1)[1]  # no invented score or ranking


def _count(client, path="/", **params):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    client.get(path, params)  # warm caches
    with CaptureQueriesContext(connection) as q:
        client.get(path, params)
    return len(q)


@pytest.mark.parametrize("params", [{}, {"view": "mentors"}])
def test_head_queries_do_not_grow_with_sections_or_batches(client, run, semester, master, head, make_student, params):  # noqa: F811
    from apps.batches import services as batches
    from apps.batches.models import SectionOffering
    from conftest import enrollment_ids

    page(client, run["head"], roles.HEAD)
    small = _count(client, **params)
    rolls = [f"22CS1{n:02d}" for n in range(1, 7)]
    for roll in rolls:
        make_student(roll, section="I")
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], run["kumar"].faculty)
    other = SectionOffering.objects.get(semester=semester, section=master["sections"]["I"])
    batches.sync_enrollments(other)
    for n, pair in enumerate((rolls[0:2], rolls[2:4], rolls[4:6]), 1):
        ids = enrollment_ids(other, *pair)
        batches.create_batch(run["kumar"], other, n, ids, ids[0])
    large = _count(client, **params)
    assert large <= small + 2, (small, large)  # the Section picker may add a row, never a query per Batch


def test_a_decision_waiting_seven_days_becomes_the_heads_follow_up(run, semester, head):  # noqa: F811
    from apps.core.updates import tasks

    b1 = run["b1"]
    progress, _, submission = _submit(b1, _student(b1))
    type(submission).objects.filter(pk=submission.pk).update(submitted_at=timezone.now() - datetime.timedelta(days=6))
    assert not [t for t in tasks(head, roles.HEAD, semester) if t["title"] == "Follow up a waiting decision"]
    type(submission).objects.filter(pk=submission.pk).update(submitted_at=timezone.now() - datetime.timedelta(days=8))
    (task,) = [t for t in tasks(head, roles.HEAD, semester) if t["title"] == "Follow up a waiting decision"]
    assert f"Mentor {run['kumar'].full_name}" in task["detail"] and "waiting 8 days" in task["detail"]


def test_a_prime_section_shared_by_two_branches_counts_once(client, semester, master, make_student, make_faculty, head):
    from apps.academics.models import Section
    from apps.batches import services as batches

    prime = Section.objects.get(code="PI")
    master["sections"]["PI"] = prime  # make_student looks Sections up here
    for roll, branch in (("22CS201", "cse"), ("22CS202", "cse"), ("22EC201", "ece"), ("22EC202", "ece")):
        make_student(roll, section="PI", branch=branch)
    year = master["years"][4]
    mentor = make_faculty("EMP3001")
    offering = batches.assign_mentor(head, semester, year, master["cse"], prime, mentor).offering
    batches.sync_enrollments(offering)
    ids = list(offering.enrollments.order_by("student__roll_number").values_list("pk", flat=True))
    batches.create_batch(mentor.user, offering, 1, ids[:2], ids[0])
    batches.create_batch(mentor.user, offering, 2, ids[2:], ids[2])
    page(client, head, roles.HEAD)
    counts = client.get("/").context["overview"]
    assert counts["batches"] == 2  # one offering for both branches: each Batch once
    response = client.get("/", {"view": "mentors", "branch": "prime"})
    assert response.context["filter_branch"] == "prime" and '<option value="prime" selected>Prime</option>' in (
        response.content.decode()
    )
    (row,) = response.context["mentor_rows"]
    assert row["faculty"] == mentor and row["batches"] == 2
    # The Prime Section is not listed again under a branch: CSE is not even a choice here.
    assert all(b.pk != master["cse"].pk for b in response.context["filter_branches"])
