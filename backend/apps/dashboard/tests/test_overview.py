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
from apps.projects.models import DeadlineExtension, MilestoneProgress
from apps.projects.services import instant_from_parts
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


def test_the_records_of_every_milestone_are_read_unsorted(run, semester):  # noqa: F811
    """17,000 of them on the live portal, only looked up by Batch: the model's order cost 130 of 150 ms."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    _progress(overview.batch_states(semester)[0].batch)  # makes its records: ids first, then the current one
    with CaptureQueriesContext(connection) as q:
        overview.batch_states(semester)
    read = [x["sql"] for x in q if x["sql"].startswith('SELECT "projects_milestoneprogress"')]
    assert len(read) == 2 and not [sql for sql in read if "ORDER BY" in sql]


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


# ------------------------------------------------------- the current milestone


def _by_hand(project, definitions, extensions):
    """The first pending milestone of one project, found by reading them all in order."""
    for definition in definitions:
        row = MilestoneProgress.objects.filter(project=project, definition=definition).first()
        if row is None:
            extension = extensions.get((definition.pk, project.pk), extensions.get((definition.pk, None)))
            return definition.pk, None, instant_from_parts(definition, project, extension)
        if row.status == MilestoneProgress.Status.PENDING:
            return definition.pk, row.pk, row.effective_deadline
    return None


def _progress_row(project, definition, status="PENDING"):
    values = {"status": status, "effective_deadline": definition.default_deadline}
    row, _ = MilestoneProgress.objects.update_or_create(project=project, definition=definition, defaults=values)
    return row


@pytest.fixture
def six_batches(section, semester, make_student, head):
    """Six Batches of one Section with milestones 1-3: recorded, missing, approved, extended and switched off."""
    from apps.batches import services as batches

    offering = section["offering"]
    for n in range(7, 13):
        make_student(f"22CS0{n:02d}")
    batches.sync_enrollments(offering)
    ids = [offering.enrollments.get(student__roll_number=f"22CS0{n:02d}").pk for n in range(1, 13)]
    pairs = [ids[n : n + 2] for n in range(0, 12, 2)]
    made = [batches.create_batch(section["kumar"], offering, n, pair, pair[0]) for n, pair in enumerate(pairs, 1)]
    projects = [batch.project for batch in made]
    m1, m2, m3 = semester.milestones.order_by("sequence_no")
    MilestoneProgress.objects.filter(project__in=projects).delete()
    for project in projects[:2]:  # every row recorded: one starts at M1, one at M3
        for definition in (m1, m2, m3):
            _progress_row(project, definition)
    MilestoneProgress.objects.filter(project=projects[1], definition__in=[m1, m2]).update(status="APPROVED")
    _progress_row(projects[2], m2)  # M1 is missing, a later one is recorded
    _progress_row(projects[3], m1, "APPROVED")  # M2 and M3 are missing
    _progress_row(projects[4], m2, "APPROVED")  # approved out of order: M1 is still first
    for definition in (m1, m2, m3):
        _progress_row(projects[5], definition, "APPROVED")  # nothing left
    late = timezone.make_aware(datetime.datetime(2027, 1, 5, 23, 59))
    DeadlineExtension.objects.create(definition=m1, new_deadline=late, set_by=head)
    DeadlineExtension.objects.create(
        definition=m1, project=projects[4], new_deadline=late + datetime.timedelta(days=9), set_by=head
    )
    return projects


@pytest.mark.parametrize("switched_off", [None, 1, 2])
def test_the_current_milestone_is_the_first_pending_one(six_batches, semester, switched_off):
    if switched_off:
        semester.milestones.filter(sequence_no=switched_off).update(active=False)
    definitions = list(semester.milestones.filter(active=True).order_by("sequence_no"))
    extensions = {}
    for extension in DeadlineExtension.objects.filter(definition__semester=semester):
        extensions.setdefault((extension.definition_id, extension.project_id), extension.new_deadline)
    current, needs_files = overview._current_milestones(semester, six_batches)
    found = {pk: (row.definition_id, row.pk, row.effective_deadline) for pk, row in current.items()}
    expected = {p.pk: _by_hand(p, definitions, extensions) for p in six_batches}
    assert found == {pk: row for pk, row in expected.items() if row}
    assert six_batches[5].pk not in current and needs_files.keys() == {d.pk for d in definitions}


def test_only_the_current_milestones_are_loaded(six_batches, semester, monkeypatch):
    """A semester has 18 milestones for each of a thousand Batches: reading them all took a second."""
    loaded = []
    build = MilestoneProgress.from_db.__func__
    monkeypatch.setattr(
        MilestoneProgress,
        "from_db",
        classmethod(lambda cls, *args, **kwargs: loaded.append(1) or build(cls, *args, **kwargs)),
    )
    current, _ = overview._current_milestones(semester, six_batches)
    assert len(loaded) == sum(row.pk is not None for row in current.values()) == 2
