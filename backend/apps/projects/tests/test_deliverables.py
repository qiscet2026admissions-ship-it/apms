"""Shared milestone deliverables: drafts, versions, review, access and the report."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.batches.services import replace_mentor
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.files.models import FileRecord
from apps.notifications.models import Notification
from apps.projects import deliverables
from apps.projects.deliverable_models import DeliverableConflict, MentorReviewDraft
from apps.years.models import DeliverableRequirement, MilestoneDefinition
from apps.years.services import end_of_day

pytestmark = pytest.mark.usefixtures("file_root")


def _file(name="diagram.pdf"):
    return SimpleUploadedFile(name, b"%PDF diagram", content_type="application/pdf")


def _requirement(definition, name="Design diagram", sequence_no=1, **kwargs):
    return DeliverableRequirement.objects.create(
        definition=definition,
        sequence_no=sequence_no,
        name=name,
        kind=kwargs.pop("kind", "FILE"),
        required=kwargs.pop("required", True),
        **kwargs,
    )


def _progress(batch):
    from apps.projects import services

    return services.milestone_rows(batch.project)[0]


def test_two_members_keep_both_edits_of_one_item_and_save_another(batch, section):
    progress = _progress(batch)
    diagram = _requirement(progress.definition)
    notes = _requirement(progress.definition, "Notes", sequence_no=2, required=False, kind="URL")
    first, second = section["students"][0].user, section["students"][1].user
    deliverables.save_item(first, progress, diagram.pk, upload=_file("one.pdf"), revision=0)
    conflict = deliverables.save_item(second, progress, diagram.pk, upload=_file("two.pdf"), revision=0)
    assert conflict["conflict"]
    assert progress.draft.items.get(requirement=diagram).file.original_file_name == "one.pdf"
    assert DeliverableConflict.objects.filter(item__requirement=diagram).count() == 1
    deliverables.save_item(second, progress, notes.pk, url="https://example.test/notes", revision=0)
    assert progress.draft.items.get(requirement=notes).url == "https://example.test/notes"


def test_a_repeated_submit_stores_one_version_and_one_notification(batch, section):
    progress = _progress(batch)
    requirement = _requirement(progress.definition)
    student = section["students"][0].user
    deliverables.save_item(student, progress, requirement.pk, upload=_file(), revision=0)
    first = deliverables.submit_version(student, progress, request_key="same-key")
    second = deliverables.submit_version(student, progress, request_key="same-key")
    assert first.pk == second.pk
    assert progress.submissions.count() == 1
    assert Notification.objects.filter(notification_type="deliverable.submitted").count() == 1
    progress.definition.refresh_from_db()
    assert progress.definition.requirements_locked_at is not None


def test_a_locked_checklist_keeps_instructions_editable_and_a_copy_starts_open(batch, section, head, semester):
    progress = _progress(batch)
    requirement = _requirement(progress.definition, instructions="First wording")
    student = section["students"][0].user
    deliverables.save_item(student, progress, requirement.pk, upload=_file(), revision=0)
    deliverables.submit_version(student, progress, request_key="lock")
    with pytest.raises(ActionNotAllowed, match="locked"):
        deliverables.save_requirements(
            head,
            progress.definition,
            [
                {
                    "id": requirement.pk,
                    "name": "Renamed",
                    "kind": "FILE",
                    "formats": "",
                    "required": True,
                    "instructions": "x",
                }
            ],
            max_bytes=1024,
            warn_bytes=None,
        )
    deliverables.save_requirements(
        semester.academic_year.created_by,
        progress.definition,
        [
            {
                "id": requirement.pk,
                "name": requirement.name,
                "kind": "FILE",
                "formats": "",
                "max_bytes": None,
                "required": True,
                "instructions": "Clearer wording",
            }
        ],
        max_bytes=semester.deliverable_max_bytes,
        warn_bytes=None,
    )
    requirement.refresh_from_db()
    assert requirement.instructions == "Clearer wording"
    target = MilestoneDefinition.objects.create(
        semester=semester,
        sequence_no=99,
        name="Copied",
        default_deadline=end_of_day(timezone.localdate()),
    )
    deliverables.copy_requirements(progress.definition, target)
    assert target.requirements_locked_at is None
    copied = target.requirements.get()
    assert copied.name == requirement.name and copied.pk != requirement.pk


def test_private_feedback_stays_with_the_mentor_who_wrote_it(batch, section, head, make_faculty):
    progress = _progress(batch)
    requirement = _requirement(progress.definition)
    student = section["students"][0].user
    deliverables.save_item(student, progress, requirement.pk, upload=_file(), revision=0)
    submission = deliverables.submit_version(student, progress)
    deliverables.save_private(section["kumar"], submission, requirement.pk, "CORRECTION", "Make the lines darker")
    replacement = make_faculty("EMP1770", roles=[roles.MENTOR])
    replace_mentor(head, batch.mentor_assignment, replacement)
    panel = deliverables.review_panel(replacement.user, submission, [])
    assert panel["items"][0]["feedback"] == ""
    assert MentorReviewDraft.objects.filter(mentor=section["kumar"], submission=submission).exists()
    assert not MentorReviewDraft.objects.filter(mentor=replacement.user).exists()


def test_students_lose_file_access_when_the_semester_closes(batch, section):
    progress = _progress(batch)
    requirement = _requirement(progress.definition)
    student = section["students"][0].user
    deliverables.save_item(student, progress, requirement.pk, upload=_file(), revision=0)
    submission = deliverables.submit_version(student, progress)
    record = submission.items.get().file
    assert record.area == "milestone-files"
    assert deliverables.may_open_deliverable(student, record)
    assert not deliverables.may_open_deliverable(section["menon"], record)
    semester = batch.project.semester
    semester.status = "COMPLETED"
    semester.save(update_fields=["status"])
    assert not deliverables.may_open_deliverable(student, record)
    assert deliverables.may_open_deliverable(section["kumar"], record)
    assert FileRecord.objects.filter(pk=record.pk).exists()


def test_report_counts_a_submitted_milestone_once(batch, section, monkeypatch):
    from apps.projects.models import Project

    progress = _progress(batch)
    monkeypatch.setattr(timezone, "now", lambda: progress.effective_deadline)
    requirement = _requirement(progress.definition, "Literature survey")
    student = section["students"][0].user
    deliverables.save_item(student, progress, requirement.pk, upload=_file("survey.pdf"), revision=0)
    submission = deliverables.submit_version(student, progress)
    assert submission.is_first_complete and submission.on_time
    summary, detail = deliverables.report_rows(Project.objects.filter(pk=batch.project.pk))
    assert summary["submitted"] == 1
    assert summary["denominator"] == 1
    assert summary["on_time"] == 1
    assert summary["resubmissions"] == 0
    assert detail[0]["milestone"].startswith("M1")


def test_student_and_assigned_mentor_use_the_deliverable_screens(client, batch, section):
    project = batch.project
    progress = _progress(batch)
    requirement = _requirement(progress.definition, "Design diagram")
    student = section["students"][0].user
    client.force_login(student)
    tab_url = reverse("projects:detail", args=[project.pk]) + "?tab=milestones"
    opened = client.get(tab_url).content.decode()
    # The strip, then the open milestone, then its checklist.
    assert opened.index('class="ms-strip"') < opened.index('id="milestone-title"') < opened.index("Design diagram")
    assert "0 of 1 required item ready" in opened
    # "+ Upload" is the file picker itself; Submit for Approval waits until the required items are in.
    assert f'id="file-{requirement.pk}"' in opened and f'for="file-{requirement.pk}"' in opened
    assert "data-submit-form hidden" in opened

    saved = client.post(
        reverse("projects:deliverable_save", args=[project.pk]),
        {"progress": progress.pk, "requirement": requirement.pk, "revision": "0", "file": _file()},
        follow=True,
    ).content.decode()
    assert "Submit for Approval" in saved and "data-submit-form hidden" not in saved
    assert "1 of 1 required item ready" in saved and ">Replace<" in saved

    submitted = client.post(
        reverse("projects:deliverable_submit", args=[project.pk]),
        {"progress": progress.pk},
        follow=True,
    ).content.decode()
    assert "Awaiting Mentor" in submitted and "data-submit-form" not in submitted
    assert f'id="file-{requirement.pk}"' not in submitted  # nothing to edit while the Mentor decides

    submission = progress.submissions.get()
    review_url = reverse("projects:review", args=[submission.pk])
    client.force_login(section["menon"])
    denied = client.get(review_url, follow=True)
    assert denied.redirect_chain[-1][0].endswith("/milestones/approvals/")
    assert "Only the Batch" in denied.content.decode()

    client.force_login(section["kumar"])
    tab = client.get(tab_url).content.decode()
    assert "Review Submission" in tab and f'href="{review_url}"' in tab
    assert "Submitted" in tab.split("data-status-line")[1].split("</p>")[0]
    inbox = client.get(reverse("projects:inbox")).content.decode()
    assert f"Batch {project.batch.number}" in inbox and "Design diagram" not in inbox
    assert f"M{progress.definition.sequence_no}" in inbox
    review = client.get(review_url).content.decode()
    assert "Approve &amp; Next" in review and "Design diagram" in review
    assert f"Batch {project.batch.number}" in review
    decided = client.post(
        review_url,
        {"action": "approve", f"outcome-{requirement.pk}": "ACCEPTED", f"feedback-{requirement.pk}": ""},
        follow=True,
    ).content.decode()
    assert "M1 approved." in decided
    progress.refresh_from_db()
    assert progress.is_approved
