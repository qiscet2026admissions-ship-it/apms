import datetime
import logging

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.achievements import services as achievements
from apps.achievements.models import Achievement
from apps.disputes import services as disputes
from apps.notifications.models import Notification
from apps.projects import deliverables, problem
from apps.projects import services as projects
from apps.projects.models import MilestoneProgress, Project
from apps.results import services as results
from apps.saved import following, services
from apps.saved.models import Follow
from apps.submissions import services as submissions
from conftest import mark_published, service_marks

NAME = "Smart Irrigation (Batch 1, IV Year · CSE · Section II)"


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


@pytest.fixture
def follow():
    """A follower with the given categories, or the defaults."""

    def _follow(user, project, *keys):
        row = Follow.objects.create(user=user, project=project, categories=list(keys) or None)
        Follow.objects.filter(pk=row.pk).update(created_at=timezone.now() - datetime.timedelta(days=400))
        return row

    return _follow


def titles(user):
    return list(
        Notification.objects.filter(user=user, notification_type__startswith="follow.").values_list("title", flat=True)
    )


def rows_of(project):
    return projects.milestone_rows(Project.objects.get(pk=project.pk))


def approve(people, project, upto=1):
    row = rows_of(project)[upto - 1]
    if upto == 1:
        projects.approve_milestone(people.owner, row, exception_reason="Seen in class")
    else:
        projects.approve_milestones_up_to(people.owner, project, row)


def revoke(people, project):
    approve(people, project)
    Notification.objects.all().delete()
    projects.revoke_milestone(people.owner, rows_of(project)[0], "Private reason")


def verify(people, project):
    row = Achievement.objects.create(
        kind="PAPER", title="Paper", project=project, submitted_by=project.batch.leader.user,
        verifier=people.owner.faculty, status="SUBMITTED", submitted_at=timezone.now(),
        scope="PROJECT", achieved_on=timezone.localdate(), academic_year=project.semester.academic_year,
    )  # fmt: skip
    achievements.verify(people.owner, row)


def complete(people, project):
    submissions_ready(people, project)
    submissions.approve(people.owner, project, "Private remarks")


def submissions_ready(people, project):
    for row in rows_of(project):
        projects.approve_milestone(people.owner, row, exception_reason="Seen in class")
    submission = submissions.submission_for(project)
    submission.status, submission.submitted_at = "SUBMITTED", timezone.now()
    submission.save()


def incomplete(people, project):
    submissions.mark_incomplete(people.owner, project, "Private reason")


def reopen(people, project):
    incomplete(people, project)
    Notification.objects.all().delete()
    submissions.reopen(people.head, project, "Private reason")


def add_hour(people, project):
    projects.add_progress(people.owner, project, hour(project))


def hour(project):
    fields = ("work_completed", "pending_work", "issues_blockers", "next_action")
    return dict.fromkeys(fields, "Private advice")


def post(people, project):
    projects.post_message(project.batch.leader.user, project, "Private message")


def define(people, project):
    problem.define(people.owner, project, {"description": "New private description"})


CASES = [
    ("milestones", approve, f"{NAME}: M1 approved"),
    ("milestones", lambda p, j: approve(p, j, 3), f"{NAME}: M1–M3 approved"),
    ("milestones", revoke, f"{NAME}: M1 approval withdrawn"),
    ("trl", lambda p, j: projects.set_trl(p.owner, j, 4), f"{NAME}: TRL 1 → 4"),
    ("achievements", verify, f"{NAME}: achievement verified"),
    ("completion", complete, f"{NAME}: project completed"),
    ("completion", incomplete, f"{NAME}: project marked Incomplete"),
    ("completion", reopen, f"{NAME}: project reopened"),
    ("hours", add_hour, f"{NAME}: new Project Hour"),
    ("discussion", post, f"{NAME}: new discussion message"),
    ("discussion", define, f"{NAME}: problem definition updated"),
]


@pytest.mark.parametrize(("category", "act", "title"), CASES, ids=[c[2].split(": ")[1] for c in CASES])
def test_each_event_tells_only_followers_of_its_category(people, project, commit, follow, category, act, title):
    follow(people.cse_hod, project, category)
    follow(people.head, project, *(k for k in following.CATEGORIES if k != category))
    with commit():
        act(people, project)
    assert titles(people.cse_hod)[:1] == [title]
    assert title not in titles(people.head)
    for notice in Notification.objects.filter(notification_type__startswith="follow."):
        assert notice.message == "" and "rivate" not in notice.title
        assert notice.link.startswith(reverse("projects:detail", args=[project.pk])) or "achievements" in notice.link


def test_submitting_the_final_project_tells_followers(people, project, commit, follow, monkeypatch):
    follow(people.cse_hod, project, "submissions")
    monkeypatch.setattr(submissions, "missing_items", lambda rows: [])
    monkeypatch.setattr(submissions, "opens_after", lambda project: None)
    with commit():
        submissions.submit(project.batch.leader.user, project)
    assert titles(people.cse_hod) == [f"{NAME}: final project submitted"]


def test_submitting_a_milestone_tells_followers(people, project, commit, follow, file_root):
    follow(people.cse_hod, project, "submissions")
    student, row = project.batch.leader.user, rows_of(project)[0]
    with commit():
        hand_in(student, row)
    assert titles(people.cse_hod) == [f"{NAME}: M1 submitted"]


def hand_in(student, row):
    from apps.projects.tests.test_deliverables import _file, _requirement

    item = _requirement(row.definition)
    deliverables.save_item(student, row, item.pk, upload=_file(), revision=0)
    deliverables.submit_version(student, row, request_key="once")


def test_actor_and_people_already_told_get_no_second_notice(people, project, commit, follow):
    student = project.batch.leader.user
    follow(people.owner, project)
    follow(student, project)
    with commit():
        approve(people, project)
    assert titles(people.owner) == [] and titles(student) == []
    assert Notification.objects.filter(user=student, notification_type="milestone.approved").count() == 1
    with commit():
        projects.set_trl(people.owner, project, 2)  # nobody else tells the Batch about TRL
    assert titles(student) == [f"{NAME}: TRL 1 → 2"]


def test_follower_with_two_roles_gets_one_notice(people, project, commit, follow):
    assert len(people.cse_staff.role_codes()) == 2
    follow(people.cse_staff, project)
    with commit():
        approve(people, project)
    assert len(titles(people.cse_staff)) == 1


def test_follower_who_lost_access_gets_nothing(people, project, commit, follow):
    follow(people.ece_staff, project)  # not a Mentor of this Section
    inactive = people.head
    follow(inactive, project)
    type(inactive).objects.filter(pk=inactive.pk).update(is_active=False)
    with commit():
        approve(people, project)
    assert titles(people.ece_staff) == [] and titles(inactive) == []


def test_section_mentor_is_not_told_what_they_cannot_read(people, project, commit, follow):
    follow(people.cse_staff, project, *following.CATEGORIES)
    with commit():
        post(people, project)
        add_hour(people, project)
    assert titles(people.cse_staff) == []


def test_untitled_project_is_named(people, project, commit, follow):
    Project.objects.filter(pk=project.pk).update(title="")
    follow(people.head, project)
    with commit():
        projects.set_trl(people.owner, Project.objects.get(pk=project.pk), 2)
    assert titles(people.head) == ["Untitled project (Batch 1, IV Year · CSE · Section II): TRL 1 → 2"]


def test_setting_the_same_trl_sends_nothing(people, project, commit, follow):
    follow(people.head, project)
    with commit():
        projects.set_trl(people.owner, project, 1)
    assert titles(people.head) == []


def test_error_while_telling_does_not_undo_the_approval(people, project, commit, follow, monkeypatch, caplog):
    follow(people.head, project)

    def broken(*args, **kwargs):
        raise RuntimeError("notices are down")

    monkeypatch.setattr(following, "notify", broken)
    with caplog.at_level(logging.ERROR), commit():
        approve(people, project)
    assert rows_of(project)[0].is_approved
    assert "Followers were not told" in caplog.text


def test_rolled_back_action_tells_nobody(people, project, commit, follow):
    follow(people.head, project)
    with commit(), pytest.raises(ZeroDivisionError), transaction.atomic():
        projects.set_trl(people.owner, project, 5)
        raise ZeroDivisionError
    assert titles(people.head) == []


def test_tell_uses_one_query_when_nobody_follows(project, commit):
    for many in ([project], [project] * 40):
        with CaptureQueriesContext(connection) as captured, commit():
            following.tell("trl", many, "x", "/")
        assert len([q for q in captured if q["sql"].startswith("SELECT")]) == 1


# ------------------------------------------------------------------ results


@pytest.fixture
def ready(review_world):
    from apps.evaluations import services as evaluations
    from apps.evaluations.models import Evaluation

    w = review_world
    mark_published(w["r1"])
    for batch, mentor in ((w["b1"], w["kumar"]), (w["b2"], w["menon"])):
        for kind, user in ((Evaluation.Kind.MENTOR, mentor), (Evaluation.Kind.REVIEWER, w["shah"].user)):
            evaluation = evaluations.get_or_start(user, w["r1"], batch, kind)
            evaluations.submit(user, evaluation, service_marks(evaluation), [])
    return w


def test_releasing_a_section_sends_one_notice_for_two_followed_projects(ready, commit, follow):
    head2 = ready["shah"].user  # the Reviewer of both Batches
    follow(head2, ready["b1"].project, "results")
    follow(head2, ready["b2"].project, "results")
    follow(ready["kumar"], ready["b1"].project, "results")
    with commit():
        results.release(ready["head"], ready["r1"], ready["o"])
    assert titles(head2) == [f"{ready['r1']} results released for 2 projects you follow"]
    assert titles(ready["kumar"]) == []  # already told as its Mentor


def test_releasing_many_sections_together_is_one_action(ready, commit, follow):
    follow(ready["shah"].user, ready["b1"].project, "results")
    with commit():
        results.release_ready(ready["head"], ready["r1"], [ready["o"]])
    assert titles(ready["shah"].user) == [
        f"{ready['r1']} results released for Untitled project (Batch 1, {ready['o']})"
    ]


# ------------------------------------------------------------------ challenge


def test_a_resolved_challenge_sends_one_notice(ready_challenge, commit, follow, head):
    challenge, resolve = ready_challenge
    follow(head, challenge.project)
    with commit():
        resolve()
    assert titles(head) == [f"{following.name(challenge.project)}: Milestone and TRL agreed after a challenge"]


@pytest.fixture
def ready_challenge(review_world):
    from apps.disputes.models import Challenge

    w = review_world
    project = w["b1"].project
    challenge = Challenge.objects.create(review=w["r1"], project=project, reviewer=w["shah"], original_trl=1)
    return challenge, lambda: disputes._resolve(w["kumar"], challenge, None, 5)


# ------------------------------------------------------------------ overdue


def test_overdue_is_sent_once_and_not_for_deadlines_before_the_follow(people, project, follow):
    follow(people.head, project, "overdue")
    late = Follow.objects.create(user=people.cse_hod, project=project, categories=["overdue"])
    first = rows_of(project)[0]
    now = first.effective_deadline + datetime.timedelta(hours=1)
    Follow.objects.filter(pk=late.pk).update(created_at=now)
    Follow.objects.filter(user=people.head).update(created_at=first.effective_deadline - datetime.timedelta(days=9))
    assert following.send_overdue(first.effective_deadline - datetime.timedelta(hours=1)) == 0
    assert following.send_overdue(now) == 1
    assert following.send_overdue(now) == 0
    assert titles(people.head) == [f"{NAME}: M1 is overdue"] and titles(people.cse_hod) == []


def test_extended_deadline_can_be_reported_overdue_again(people, project, follow):
    row = follow(people.head, project, "overdue")
    first = rows_of(project)[0]
    Follow.objects.filter(pk=row.pk).update(created_at=first.effective_deadline - datetime.timedelta(days=9))
    following.send_overdue(first.effective_deadline + datetime.timedelta(hours=1))
    later = first.effective_deadline + datetime.timedelta(days=7)
    MilestoneProgress.objects.filter(pk=first.pk).update(effective_deadline=later)
    assert following.send_overdue(later + datetime.timedelta(hours=1)) == 1


def test_a_submitted_milestone_is_not_overdue(people, project, follow, file_root):
    row = follow(people.head, project, "overdue")
    first = rows_of(project)[0]
    Follow.objects.filter(pk=row.pk).update(created_at=first.effective_deadline - datetime.timedelta(days=9))
    hand_in(project.batch.leader.user, first)
    assert deliverables.is_awaiting(first.submissions.get())
    assert following.send_overdue(first.effective_deadline + datetime.timedelta(hours=1)) == 0


def test_closed_semester_is_never_overdue(people, project, follow, close_semester):
    follow(people.head, project, "overdue")
    first = rows_of(project)[0]
    Follow.objects.update(created_at=first.effective_deadline - datetime.timedelta(days=9))
    close_semester()
    assert following.send_overdue(first.effective_deadline + datetime.timedelta(hours=1)) == 0


def test_overdue_job_runs_with_the_other_timed_jobs():
    from apps.core import scheduler

    assert scheduler.jobs["Overdue milestones told to followers"] is following.send_overdue


def test_overdue_follows_the_persons_own_defaults(people, project, follow):
    row = follow(people.head, project)
    first = rows_of(project)[0]
    Follow.objects.filter(pk=row.pk).update(created_at=first.effective_deadline - datetime.timedelta(days=9))
    now = first.effective_deadline + datetime.timedelta(hours=1)
    assert following.send_overdue(now) == 0
    services.save_defaults(people.head, ["overdue"])
    assert following.send_overdue(now) == 1
