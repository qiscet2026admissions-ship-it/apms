"""Overview tab: the approved brief, the profile and every submitted document."""

import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core import roles
from apps.core.permissions import can
from apps.evaluations.models import ReviewSubmission, SubmissionVersion
from apps.files import services as files
from apps.projects import deliverables, overview_documents, services
from apps.projects.deliverable_models import (
    DeliverableItemOutcome,
    DeliverableSubmission,
    DeliverableSubmissionItem,
    MilestoneDecision,
)
from apps.projects.models import Project
from apps.projects.problem_models import ProblemDraft
from apps.reviews.models import ReviewDocument, ReviewerAssignment, SectionPublication
from apps.submissions.models import FinalFile, FinalSubmission
from apps.years.models import DeliverableRequirement

pytestmark = pytest.mark.usefixtures("file_root")
START = timezone.make_aware(datetime.datetime(2026, 12, 1, 10))


def _store(user, name, area="milestone-files", data=b"%PDF-1.4 text"):
    return files.store(SimpleUploadedFile(name, data), user, area)


def _requirement(definition, number, name):
    return DeliverableRequirement.objects.create(definition=definition, sequence_no=number, name=name)


def _submit(progress, user, version, items):
    """items: [(requirement, FileRecord or address)]"""
    submission = DeliverableSubmission.objects.create(
        progress=progress,
        version_no=version,
        submitted_by=user,
        submitted_at=START + datetime.timedelta(days=version),
        effective_deadline=START,
        on_time=True,
        configuration_revision=1,
    )
    for requirement, held in items:
        DeliverableSubmissionItem.objects.create(
            submission=submission,
            requirement=requirement,
            name=requirement.name,
            kind="EITHER",
            sequence_no=requirement.sequence_no,
            **({"url": held} if isinstance(held, str) else {"file": held}),
        )


def _final(project, user, status):
    submission = FinalSubmission.objects.create(project=project, status=status, submitted_at=START)
    item = project.semester.checklist_items.first()
    FinalFile.objects.create(submission=submission, item=item, file=_store(user, "report.pdf", "final-submissions"))
    return submission


@pytest.fixture
def history(batch, section):
    """M1 submitted three times, two versions of a review document, and a final submission."""
    project, user = batch.project, section["students"][0].user
    first = services.milestone_rows(project)[0]
    survey, link, plan = (
        _requirement(first.definition, n, name) for n, name in enumerate(("Survey", "Link", "Plan"), 1)
    )
    one, two = _store(user, "survey-1.docx"), _store(user, "survey-2.docx")
    old_plan = _store(user, "plan.pdf")
    _submit(first, user, 1, [(survey, one), (link, "https://example.test/a"), (plan, old_plan)])
    _submit(first, user, 2, [(survey, two), (link, "https://example.test/a"), (plan, old_plan)])
    _submit(first, user, 3, [(survey, two), (link, "https://example.test/a")])
    review = project.semester.reviews.get(number=1)
    document = ReviewDocument.objects.create(review=review, order=90, name="Slides")
    slides = ReviewSubmission.objects.create(review=review, batch=batch, document=document)
    for _ in range(2):
        files.add_version(SubmissionVersion, "submission", slides, _store(user, "slides.pptx", "review-files"), user)
    _final(project, user, "SUBMITTED")
    return project


def _shape(rows):
    return [(row["name"], row["version"]) for row in rows]


def test_documents_are_grouped_with_their_own_versions(history, section):
    milestone, review, final = overview_documents.groups(section["students"][0].user, history)
    assert milestone["title"] == "Milestone 1 · Problem Selection"
    assert _shape(milestone["rows"]) == [("Survey", 2), ("Link", 1)]  # unchanged since V2 and V1
    assert _shape(milestone["earlier"]) == [("Survey", 1), ("Plan", 1)]  # the plan was left out of V3
    assert milestone["rows"][0]["at"] == START + datetime.timedelta(days=2)
    assert _shape(review["rows"]) == [("Slides", 2)] and _shape(review["earlier"]) == [("Slides", 1)]
    assert final["title"] == "Final submission" and final["earlier"] == []
    assert _shape(final["rows"]) == [("Report", None)]


def test_each_document_carries_what_the_mentor_asked_for_and_the_batchs_note(batch, section):
    user, progress = section["students"][0].user, services.milestone_rows(batch.project)[0]
    survey, plan = (_requirement(progress.definition, n, name) for n, name in enumerate(("Survey", "Plan"), 1))
    both = [(survey, _store(user, "survey.pdf")), (plan, _store(user, "plan.pdf"))]
    _submit(progress, user, 1, both)

    def asked():
        (group,) = overview_documents.groups(user, batch.project)
        return [(row["name"], row["status"][0], row["feedback"], row["note"]) for row in group["rows"]]

    waiting = "Awaiting approval"
    progress.submissions.get().items.filter(name="Plan").update(note="Scale 1:50")
    assert asked() == [("Survey", waiting, "", ""), ("Plan", waiting, "", "Scale 1:50")]
    sent = progress.submissions.get()
    MilestoneDecision.objects.create(progress=progress, submission=sent, kind="RETURN", actor=user)
    for item, outcome, words in zip(
        sent.items.all(), ("CORRECTION", "ACCEPTED"), ("Name the farm", "Good"), strict=True
    ):
        DeliverableItemOutcome.objects.create(item=item, outcome=outcome, feedback=words, actor=user)
    asked_for = ("Survey", "Changes requested", "Name the farm", "")
    assert asked() == [asked_for, ("Plan", "Accepted", "Good", "Scale 1:50")]
    _submit(progress, user, 2, [(survey, _store(user, "new.pdf")), both[1]])  # what was asked stays with the old file
    assert asked() == [("Survey", waiting, "", ""), ("Plan", waiting, "", "")]
    (group,) = overview_documents.groups(user, batch.project)
    assert [(row["name"], row["feedback"]) for row in group["earlier"]] == [("Survey", "Name the farm")]


def test_two_review_documents_with_one_name_stay_apart(history, batch, section):
    review, user = history.semester.reviews.get(number=1), section["students"][0].user
    twin = ReviewDocument.objects.create(review=review, order=91, name="Slides")
    held = ReviewSubmission.objects.create(review=review, batch=batch, document=twin)
    files.add_version(SubmissionVersion, "submission", held, _store(user, "b.pptx", "review-files"), user)
    assert _shape(overview_documents.groups(user, history)[1]["rows"]) == [("Slides", 2), ("Slides", 1)]


@pytest.mark.parametrize(
    ("status", "shown"),
    [("DRAFT", False), ("SUBMITTED", True), ("RETURNED", False), ("RESUBMITTED", True), ("APPROVED", True)],
)
def test_final_files_show_only_while_they_stand_submitted(batch, section, status, shown):
    user = section["students"][0].user
    _final(batch.project, user, status)
    assert bool(overview_documents.groups(user, batch.project)) is shown


def test_an_unsent_draft_is_not_listed(batch, section):
    user, progress = section["students"][0].user, services.milestone_rows(batch.project)[0]
    requirement = _requirement(progress.definition, 1, "Survey")
    deliverables.save_item(user, progress, requirement.pk, upload=SimpleUploadedFile("a.pdf", b"%PDF-"), revision=0)
    assert overview_documents.groups(user, batch.project) == []


@pytest.mark.parametrize("closed", [False, True])
def test_the_list_matches_what_each_person_may_open(history, batch, section, head, make_faculty, make_user, closed):
    reviewer = make_faculty("EMP1102", roles=[roles.REVIEWER])
    review = history.semester.reviews.get(number=1)
    ReviewerAssignment.objects.create(review=review, batch=batch, reviewer=reviewer, assigned_by=head)
    SectionPublication.objects.get_or_create(review=review, offering=batch.offering)
    if closed:
        type(history.semester).objects.filter(pk=history.semester.pk).update(status="CLOSED")
    project = Project.objects.get(pk=history.pk)
    everything = [
        row["file"] for group in overview_documents.groups(head, project) for row in group["rows"] + group["earlier"]
    ]
    records = {record.pk: record for record in everything if record}
    assert len(records) == 6
    people = {
        "student": section["students"][0].user,
        "outsider": section["students"][5].user,
        "mentor": section["kumar"],
        "other mentor": section["menon"],
        "reviewer": reviewer.user,
        "head": head,
        "admin": make_user(roles=[roles.ADMIN]),
    }
    for who, user in people.items():
        user = type(user).objects.get(pk=user.pk)
        groups = overview_documents.groups(user, project)
        listed = {row["file"].pk for g in groups for row in g["rows"] + g["earlier"] if row["file"]}
        assert listed == {pk for pk, record in records.items() if can(user, "file.download", record)}, who


def test_a_long_history_takes_no_more_queries(history, section):
    user = section["students"][0].user

    def count():
        project = Project.objects.select_related("batch__mentor_assignment__faculty").get(pk=history.pk)
        with CaptureQueriesContext(connection) as queries:
            overview_documents.groups(user, project)
        return len(queries)

    count()  # the first look also reads this person's roles
    before = count()
    progress = services.milestone_rows(history)[0]
    requirement = progress.definition.requirements.first()
    for version in range(4, 12):
        _submit(progress, user, version, [(requirement, _store(user, f"{version}.pdf"))])
    assert count() == before


def _page(client, user, project):
    client.force_login(user)
    return client.get(reverse("projects:detail", args=[project.pk])).content.decode()


def test_the_brief_shows_approved_text_only(client, batch, section):
    project = batch.project
    Project.objects.filter(pk=project.pk).update(
        description="Approved words", objectives="1. Measure air\n2. Warn people", abstract="Short abstract"
    )
    draft = ProblemDraft.objects.create(project=project)
    draft.sections.create(key="description", text="Unapproved words")
    html = _page(client, section["students"][0].user, project)
    assert "Approved words" in html and "Unapproved words" not in html
    assert "<li><p>Measure air</p></li>" in html
    assert ">Scope</h3>" not in html
    folded = html.split('<div class="ov-folds">')[1]
    assert "Short abstract" in folded.split("</details>")[0]


def test_an_empty_project_shows_the_next_step_or_one_line(client, batch, section):
    html = _page(client, section["students"][0].user, batch.project)
    assert "Write the problem definition" in html and "No approved problem definition yet." not in html
    html = _page(client, section["kumar"], batch.project)
    assert "No approved problem definition yet." in html
    for heading in ("Project brief", "Submitted documents", "Next review", "Profile</h2>"):
        assert heading not in html


def test_keywords_alone_do_not_open_the_profile(client, batch, section):
    Project.objects.filter(pk=batch.project.pk).update(keywords="air")
    assert "Profile</h2>" not in _page(client, section["kumar"], batch.project)
    Project.objects.filter(pk=batch.project.pk).update(technologies="Python, ,Django")
    html = _page(client, section["kumar"], batch.project)
    assert "<li>Python</li><li>Django</li>" in html


def test_a_document_opens_in_the_viewer_and_a_link_in_a_new_tab(client, history, section):
    html = _page(client, section["students"][0].user, history)
    record = DeliverableSubmissionItem.objects.get(submission__version_no=3, name="Survey").file
    assert f'data-file-view="{reverse("files:preview", args=[record.pk])}"' in html
    assert 'data-file-title="survey-2.docx" data-file-version="V2"' in html
    assert 'href="https://example.test/a" target="_blank" rel="noopener noreferrer">Link' in html
    assert "Earlier versions (2)" in html
