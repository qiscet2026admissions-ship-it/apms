"""Overview tab: the one next step each person sees, and the Mentor's decision beside each document."""

import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.core import roles
from apps.projects import overview_documents, overview_next, services
from apps.projects.deliverable_models import (
    DeliverableItemOutcome,
    DeliverableSubmission,
    DeliverableSubmissionItem,
    MilestoneDecision,
)
from apps.projects.models import MilestoneProgress, Project
from apps.projects.problem_models import ProblemDraft, ProblemSubmission
from apps.years.models import DeliverableRequirement

WHOLE = {"title": "Air alert", "description": "Words", "objectives": "1. Measure", "scope": "One lab", "abstract": "A"}


@pytest.fixture
def project(batch):
    return batch.project


@pytest.fixture
def student(section):
    return section["students"][0].user  # the Batch Leader


def _define(project):
    Project.objects.filter(pk=project.pk).update(**WHOLE)
    return Project.objects.get(pk=project.pk)


def _send(project, user, days=0, **values):
    at = timezone.now() - datetime.timedelta(days=days)
    return ProblemSubmission.objects.create(
        project=project, number=1, text=WHOLE, submitted_by=user, submitted_at=at, **values
    )


def _submit(project, user, days=0, names=("Survey",), number=0):
    progress = services.milestone_rows(project)[number]
    progress = MilestoneProgress.objects.get(pk=progress.pk)
    submission = DeliverableSubmission.objects.create(
        progress=progress,
        version_no=progress.submissions.count() + 1,
        submitted_by=user,
        submitted_at=timezone.now() - datetime.timedelta(days=days),
        effective_deadline=timezone.now(),
        on_time=True,
        configuration_revision=1,
    )
    for order, name in enumerate(names, 1):
        requirement, _ = DeliverableRequirement.objects.get_or_create(
            definition=progress.definition, sequence_no=order, defaults={"name": name}
        )
        DeliverableSubmissionItem.objects.create(
            submission=submission,
            requirement=requirement,
            name=name,
            kind="EITHER",
            sequence_no=order,
            url=f"https://example.test/{name}",
        )
    return submission


def _decide(submission, actor, kind, reason=""):
    return MilestoneDecision.objects.create(
        progress=submission.progress, submission=submission, kind=kind, actor=actor, reason=reason
    )


def _title(user, project):
    found = overview_next.step(user, project)
    return found and found["title"]


def test_a_new_project_asks_its_students_to_write_and_nobody_else(project, section, student, head, make_user):
    found = overview_next.step(student, project)
    assert found["title"] == "Write the problem definition" and found["button"] == "Start writing"
    assert found["detail"].startswith("Still needed: ")
    assert found["url"] == services.url(project, "problem")
    others = [section["students"][5].user, section["kumar"], section["menon"], head, make_user(roles=[roles.ADMIN])]
    assert [overview_next.step(user, project) for user in others] == [None] * 5


def test_a_started_draft_is_continued_and_a_whole_one_is_sent_by_the_leader(project, section, student):
    draft = ProblemDraft.objects.create(project=project)
    draft.sections.create(key="description", text="Some words")
    assert _title(student, project) == "Finish the problem definition"
    draft.sections.all().delete()
    for key, text in WHOLE.items():
        draft.sections.create(key=key, text=text)
    assert overview_next.step(student, project)["button"] == "Send"
    other = overview_next.step(section["students"][1].user, project)
    assert other["title"] == "Problem definition is ready to send"
    assert other["detail"] == f"{student.full_name}, your Batch Leader, sends it"


def test_a_waiting_definition_goes_to_the_mentor_and_admin(project, section, student, head, make_user):
    _send(project, student, days=6)
    found = overview_next.step(section["kumar"], project)
    assert found["title"] == "Problem definition is waiting for your review" and found["tone"] == "wait"
    assert found["detail"].endswith(", 6 days ago")
    assert overview_next.step(make_user(roles=[roles.ADMIN]), project)["url"] == found["url"]
    assert [_title(user, project) for user in (student, head, section["menon"])] == [None] * 3


def test_a_returned_definition_shows_the_reason_to_students_only(project, section, student):
    _send(project, student, state="RETURNED", closed_by=section["kumar"], feedback="Say who will use it.")
    found = overview_next.step(student, project)
    assert (found["tone"], found["detail"], found["button"]) == ("bad", "Say who will use it.", "Correct")
    assert overview_next.step(section["kumar"], project) is None


def test_a_waiting_milestone_opens_its_review_for_the_mentor_alone(project, section, student, head, make_user):
    project = _define(project)
    submission = _submit(project, student, days=1)
    found = overview_next.step(section["kumar"], project)
    assert found["title"] == "M1 Problem Selection is waiting for your approval"
    assert found["detail"] == "Submitted yesterday"
    assert found["url"] == reverse("projects:review", args=[submission.pk])
    others = [student, head, section["menon"], make_user(roles=[roles.ADMIN])]
    assert [_title(user, project) for user in others] == [None] * 4


def test_the_mentor_sees_whatever_has_waited_longest(project, section, student):
    _send(project, student, days=2)
    _submit(project, student, days=5)
    assert _title(section["kumar"], project).startswith("M1 ")
    ProblemSubmission.objects.update(submitted_at=timezone.now() - datetime.timedelta(days=9))
    assert _title(section["kumar"], project).startswith("Problem definition")


@pytest.mark.parametrize("kind", ["RETURN", "REVOKE"])
def test_a_returned_milestone_shows_the_reason_before_new_work(project, section, student, kind):
    submission = _submit(project, student)
    _decide(submission, section["kumar"], kind, "Add the test results.")
    found = overview_next.step(student, project)  # its definition is still unwritten too
    assert found["title"] == "M1 Problem Selection needs changes" and found["detail"] == "Add the test results."
    assert found["url"].endswith(f"?tab=milestones&milestone={submission.progress_id}")
    assert overview_next.step(section["kumar"], project) is None


def test_finished_or_locked_work_asks_for_nothing(project, section, student):
    project = _define(project)
    submission = _submit(project, student)
    MilestoneProgress.objects.filter(pk=submission.progress_id).update(status="APPROVED")
    assert _title(student, project) is None and _title(section["kumar"], project) is None
    _submit(project, student, number=1)
    type(project.semester).objects.filter(pk=project.semester.pk).update(status="CLOSED")
    project = Project.objects.get(pk=project.pk)
    assert _title(section["kumar"], project) is None


def _states(user, project):
    group = overview_documents.groups(user, project)[0]
    return {row["name"]: row["status"] and row["status"][0] for row in group["rows"]}


def test_each_document_carries_the_mentors_decision(project, section, student):
    first = _submit(project, student, names=("Survey", "Plan"))
    assert _states(student, project) == {"Survey": "Awaiting approval", "Plan": "Awaiting approval"}
    for item, outcome in zip(first.items.order_by("sequence_no"), ("ACCEPTED", "CORRECTION"), strict=True):
        DeliverableItemOutcome.objects.create(item=item, outcome=outcome, actor=section["kumar"])
    _decide(first, section["kumar"], "RETURN", "Redo the plan.")
    assert _states(student, project) == {"Survey": "Accepted", "Plan": "Changes requested"}
    _submit(project, student, names=("Survey", "Plan"))  # unchanged links keep V1, with the new version's state
    assert _states(student, project) == {"Survey": "Awaiting approval", "Plan": "Awaiting approval"}
    MilestoneProgress.objects.filter(pk=first.progress_id).update(status="APPROVED")
    assert _states(student, project) == {"Survey": "Approved", "Plan": "Approved"}


@pytest.mark.usefixtures("file_root")
def test_a_ready_draft_is_ready_to_submit(project, student):
    from apps.projects import deliverables

    project = _define(project)
    progress = services.milestone_rows(project)[0]
    requirement = DeliverableRequirement.objects.create(definition=progress.definition, sequence_no=1, name="Survey")
    upload = SimpleUploadedFile("a.pdf", b"%PDF-")
    deliverables.save_item(student, progress, requirement.pk, upload=upload, revision=0)
    found = overview_next.step(student, project)
    assert found["title"] == "M1 Problem Selection is ready to submit" and found["button"] == "Submit"
