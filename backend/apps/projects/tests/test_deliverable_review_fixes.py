"""Regressions for the milestone-deliverable review: one test for each reproduced failure."""

import datetime
import shutil
import subprocess
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty
from apps.core.permissions import ActionNotAllowed
from apps.disputes.models import Challenge
from apps.files import services as file_services
from apps.files.models import FileRecord
from apps.notifications.models import Notification
from apps.projects import deliverables, services
from apps.projects.deliverable_models import WorkspacePlace
from apps.projects.deliverable_views import _queue
from apps.projects.models import Project
from apps.results.models import ResultRelease
from apps.submissions.models import FinalFile, PreviousFinalFile
from apps.submissions.services import keep_final_file
from conftest import enrollment_ids

pytestmark = pytest.mark.usefixtures("file_root")


def _file(name="diagram.pdf", body=b"%PDF diagram"):
    return SimpleUploadedFile(name, body, content_type="application/pdf")


def _requirement(definition, name="Design diagram", sequence_no=1, **kwargs):
    from apps.years.models import DeliverableRequirement

    return DeliverableRequirement.objects.create(
        definition=definition,
        sequence_no=sequence_no,
        name=name,
        kind=kwargs.pop("kind", "FILE"),
        required=kwargs.pop("required", True),
        **kwargs,
    )


def _progress(batch, index=0):
    return services.milestone_rows(batch.project)[index]


def _submit(batch, student, name="diagram.pdf"):
    progress = _progress(batch)
    requirement = progress.definition.requirements.order_by("sequence_no").first()
    if requirement is None:
        requirement = _requirement(progress.definition, name="Design diagram")
    deliverables.save_item(student, progress, requirement.pk, upload=_file(name), revision=0)
    return progress, requirement, deliverables.submit_version(student, progress)


def _accept(actor, submission, requirement):
    deliverables.decide(
        actor,
        submission,
        "approve",
        outcomes={requirement.pk: {"outcome": "ACCEPTED", "feedback": ""}},
    )


def test_replaced_template_bytes_survive_a_rolled_back_delete(batch, head, semester):
    progress = _progress(batch)
    requirement = _requirement(progress.definition, name="Guide")
    deliverables.save_requirements(
        head,
        progress.definition,
        [
            {
                "id": requirement.pk,
                "name": requirement.name,
                "kind": "FILE",
                "formats": "",
                "max_bytes": None,
                "required": True,
                "instructions": "",
                "template": _file("guide.pdf"),
            }
        ],
        max_bytes=semester.deliverable_max_bytes,
        warn_bytes=None,
    )
    requirement.refresh_from_db()
    record = requirement.template
    pk = record.pk
    path = Path(settings.PROTECTED_FILE_ROOT) / record.storage_path
    assert path.is_file()
    with pytest.raises(RuntimeError, match="rollback"):
        with transaction.atomic():
            requirement.template = None
            requirement.save(update_fields=["template"])
            deliverables._drop(record)
            raise RuntimeError("rollback")
    requirement.refresh_from_db()
    assert requirement.template_id == pk
    assert FileRecord.objects.filter(pk=pk).exists()
    assert path.is_file()
    requirement.template = None
    requirement.save(update_fields=["template"])
    deliverables._drop(FileRecord.objects.get(pk=pk))
    assert not FileRecord.objects.filter(pk=pk).exists()
    assert path.is_file()


def test_a_page_view_keeps_a_draft_when_the_checklist_changes(client, batch, section):
    progress = _progress(batch)
    requirement = _requirement(progress.definition, name="Repository", kind="URL")
    student = section["students"][0].user
    deliverables.save_item(student, progress, requirement.pk, url="https://example.test/repo", revision=0)
    requirement.kind = "FILE"
    requirement.save(update_fields=["kind"])
    progress.definition.configuration_revision += 1
    progress.definition.save(update_fields=["configuration_revision"])
    client.force_login(student)
    html = client.get(reverse("projects:detail", args=[batch.project.pk]) + "?tab=milestones").content.decode()
    assert "https://example.test/repo" in html
    assert "The checklist changed" in html
    assert progress.draft.items.get().url == "https://example.test/repo"


def test_the_assigned_mentor_does_not_see_an_unsubmitted_draft(client, batch, section):
    progress = _progress(batch)
    requirement = _requirement(progress.definition, name="Repository", kind="URL")
    student = section["students"][0].user
    deliverables.save_item(
        student, progress, requirement.pk, url="https://secret.example/draft", note="private draft note", revision=0
    )
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:detail", args=[batch.project.pk]) + "?tab=milestones").content.decode()
    assert "https://secret.example/draft" not in html
    assert "private draft note" not in html
    assert "Approve with an exception" in html
    assert progress.draft.items.get().url == "https://secret.example/draft"
    client.force_login(student)
    student_page = client.get(reverse("projects:detail", args=[batch.project.pk]) + "?tab=milestones").content.decode()
    assert "Approve with an exception" not in student_page
    assert "data-submit-form" in student_page and 'data-action="submit"' in student_page


def test_private_review_is_refused_after_the_semester_closes(batch, section):
    progress, requirement, submission = _submit(batch, section["students"][0].user)
    semester = batch.project.semester
    semester.status = "COMPLETED"
    semester.save(update_fields=["status"])
    with pytest.raises(ActionNotAllowed, match="not active"):
        deliverables.save_private(section["kumar"], submission, requirement.pk, "CORRECTION", "Too faint")


def test_revoking_an_approval_lets_the_batch_replace_the_accepted_file(client, batch, section):
    progress, requirement, submission = _submit(batch, section["students"][0].user)
    _accept(section["kumar"], submission, requirement)
    services.revoke_milestone(section["kumar"], progress, "Replace the diagram")
    client.force_login(section["students"][0].user)
    html = client.get(reverse("projects:detail", args=[batch.project.pk]) + "?tab=milestones").content.decode()
    assert f'id="file-{requirement.pk}"' in html


def test_reapproving_the_earlier_milestone_leaves_the_one_after_next_paused(batch, section):
    project = batch.project
    rows = services.milestone_rows(project)
    for row in rows:
        services.approve_milestone(section["kumar"], row)
    services.revoke_milestone(section["kumar"], rows[2], "Redo the ending")
    services.revoke_milestone(section["kumar"], rows[1], "Redo the design")
    services.revoke_milestone(section["kumar"], rows[0], "Redo the start")
    services.approve_milestone(section["kumar"], rows[0])
    rows[1].refresh_from_db()
    rows[2].refresh_from_db()
    assert rows[1].submissions_suspended is False
    assert rows[2].submissions_suspended is True


def test_an_exception_approves_a_milestone_with_nothing_submitted(client, batch, section):
    progress = _progress(batch)
    _requirement(progress.definition)
    client.force_login(section["kumar"])
    url = reverse("projects:detail", args=[batch.project.pk]) + "?tab=milestones"
    response = client.post(
        url,
        {"action": "approve_milestone", "progress": progress.pk, "exception_reason": "Shown in the lab"},
        follow=True,
    )
    assert "M1 approved." in response.content.decode()
    progress.refresh_from_db()
    assert progress.is_approved
    decision = progress.milestone_decisions.get()
    assert decision.kind == "EXCEPTION" and decision.reason == "Shown in the lab"


def test_a_revoked_version_cannot_be_selected_again_after_reapproval(batch, section):
    progress, requirement, first = _submit(batch, section["students"][0].user, "old.pdf")
    _accept(section["kumar"], first, requirement)
    services.revoke_milestone(section["kumar"], progress, "Use the revised diagram")
    draft_item = progress.draft.items.get()
    student = section["students"][0].user
    deliverables.save_item(student, progress, requirement.pk, upload=_file("new.pdf"), revision=draft_item.revision)
    second = deliverables.submit_version(student, progress)
    _accept(section["kumar"], second, requirement)
    chosen = deliverables.reusable_files(batch.project)
    assert [item.file.original_file_name for item in chosen] == ["new.pdf"]
    with pytest.raises(ActionNotAllowed, match="current approved submission"):
        deliverables._reusable(first.items.get(), batch.project)


def test_submit_rejects_a_file_that_no_longer_matches_the_checklist(batch, section):
    progress = _progress(batch)
    requirement = _requirement(progress.definition, formats="pdf")
    student = section["students"][0].user
    deliverables.save_item(student, progress, requirement.pk, upload=_file("diagram.pdf"), revision=0)
    requirement.formats = "png"
    requirement.save(update_fields=["formats"])
    with pytest.raises(ActionNotAllowed, match="accepts png"):
        deliverables.submit_version(student, progress)


def test_approve_and_next_stays_inside_the_saved_filters(client, section, batch):
    from apps.batches import services as batches

    offering = section["offering"]
    second = batches.create_batch(
        section["kumar"],
        offering,
        2,
        enrollment_ids(offering, "22CS004", "22CS005", "22CS006"),
        enrollment_ids(offering, "22CS004")[0],
    )
    _, requirement, first = _submit(batch, section["students"][0].user)
    _, _, other = _submit(second, section["students"][3].user, "other.pdf")
    later = _progress(batch, 1).definition
    place, _ = WorkspacePlace.objects.update_or_create(
        user=section["kumar"],
        semester=batch.project.semester,
        kind=WorkspacePlace.Kind.INBOX,
        defaults={"project": None, "section_filter": None, "definition_filter": later.pk},
    )
    assert _queue(section["kumar"], first) == []
    client.force_login(section["kumar"])
    response = client.post(
        reverse("projects:review", args=[first.pk]),
        {"action": "approve", f"outcome-{requirement.pk}": "ACCEPTED"},
    )
    assert response.status_code == 302
    assert reverse("projects:review", args=[other.pk]) not in response.url
    assert response.url.endswith(reverse("projects:session"))
    place.definition_filter = first.progress.definition_id
    place.save(update_fields=["definition_filter"])
    assert {row["submission"].pk for row in _queue(section["kumar"], other)} == {other.pk}


def test_final_submission_keeps_the_milestone_in_the_inbox(batch, section):
    _, _, submission = _submit(batch, section["students"][0].user)
    project = batch.project
    project.status = Project.Status.FINAL_SUBMISSION
    project.save(update_fields=["status"])
    waiting = {row["submission"].pk for row in deliverables.queue_rows(section["kumar"], project.semester)}
    assert submission.pk in waiting
    project.status = Project.Status.COMPLETED
    project.save(update_fields=["status"])
    waiting = {row["submission"].pk for row in deliverables.queue_rows(section["kumar"], project.semester)}
    assert submission.pk not in waiting


def test_feedback_typed_before_an_outcome_is_still_there(client, batch, section):
    _, requirement, submission = _submit(batch, section["students"][0].user)
    deliverables.save_private(section["kumar"], submission, requirement.pk, "", "Keep this note")
    panel = deliverables.review_panel(section["kumar"], submission, [])
    assert panel["items"][0]["feedback"] == "Keep this note"
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:review", args=[submission.pk])).content.decode()
    assert "Keep this note" in html


def test_citing_refuses_a_closed_project_and_a_settled_challenge(review_world):
    world = review_world
    project = world["b1"].project
    _, _, submission = _submit(world["b1"], world["students"][0].user)
    source = submission.items.get()
    challenge = Challenge.objects.create(
        review=world["r1"], project=project, reviewer=world["shah"], original_trl=project.current_trl
    )
    deliverables.cite(world["shah"].user, challenge, source)
    project.status = Project.Status.COMPLETED
    project.save(update_fields=["status"])
    with pytest.raises(ActionNotAllowed, match="project is closed"):
        deliverables.cite(world["shah"].user, challenge, source)
    project.status = Project.Status.ACTIVE
    project.save(update_fields=["status"])
    challenge.status = Challenge.Status.RESOLVED
    challenge.save(update_fields=["status"])
    with pytest.raises(ActionNotAllowed, match="already settled"):
        deliverables.cite(world["shah"].user, challenge, source)


def test_paused_waiting_time_does_not_escalate(batch, section):
    _, _, submission = _submit(batch, section["students"][0].user)
    submission.submitted_at = timezone.now() - datetime.timedelta(days=8)
    submission.paused_seconds = 6 * 24 * 3600
    submission.save(update_fields=["submitted_at", "paused_seconds"])
    assert deliverables._wait_reminders(timezone.localtime()) == 0
    assert not Notification.objects.filter(notification_type="deliverable.escalated").exists()
    submission.paused_seconds = 0
    submission.save(update_fields=["paused_seconds"])
    assert deliverables._wait_reminders(timezone.localtime()) >= 1


def test_an_exception_with_a_submission_counts_in_both_totals(batch, section, monkeypatch):
    progress = _progress(batch)
    monkeypatch.setattr(timezone, "now", lambda: progress.effective_deadline)
    _, _, submission = _submit(batch, section["students"][0].user)
    assert submission.on_time
    services.approve_milestone(section["kumar"], progress, exception_reason="Accepted in the lab")
    summary, detail = deliverables.report_rows(Project.objects.filter(pk=batch.project.pk))
    assert summary["exceptions"] == 1
    assert summary["submitted"] == 1
    assert summary["denominator"] == 1
    assert detail[0]["exception"] == "Accepted in the lab"


def test_a_bare_exception_stays_out_of_the_submission_rate(batch, section):
    progress = _progress(batch)
    _requirement(progress.definition)
    services.approve_milestone(section["kumar"], progress, exception_reason="Live demo")
    summary, _detail = deliverables.report_rows(Project.objects.filter(pk=batch.project.pk))
    assert summary["exceptions"] == 1
    assert summary["submitted"] == 0
    assert summary["denominator"] == 0


def test_the_deliverables_report_opens_and_excel_is_for_head_and_admin(client, head, section, batch, semester):
    client.force_login(head)
    url = reverse("reports:deliverables") + f"?semester={semester.pk}"
    opened = client.get(url)
    assert opened.status_code == 200
    assert 'name="mentor"' in opened.content.decode() and 'name="milestone"' in opened.content.decode()
    exported = client.get(url + "&format=xlsx")
    assert exported.status_code == 200
    assert exported.content[:2] == b"PK"
    client.force_login(section["kumar"])
    mentor_page = client.get(url).content.decode()
    assert 'name="milestone"' in mentor_page and 'id="report-mentor"' not in mentor_page
    assert client.get(url + "&format=xlsx").status_code == 403


def test_the_report_filters_by_mentor_and_milestone(client, review_world):
    world = review_world
    progress = _progress(world["b1"])
    _requirement(progress.definition, "Problem diagram")
    faculty = Faculty.objects.get(user=world["kumar"])
    client.force_login(world["head"])
    base = reverse("reports:deliverables") + f"?semester={world['semester'].pk}"
    html = client.get(base + f"&mentor={faculty.pk}&milestone={progress.definition_id}").content.decode()
    body = html.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert body.count("Problem diagram") == 1
    assert ">2<" not in body
    assert f"mentor={faculty.pk}" in html and f"milestone={progress.definition_id}" in html
    assert "format=xlsx" in html
    later = world["semester"].milestones.get(sequence_no=2)
    other = client.get(base + f"&milestone={later.pk}").content.decode()
    tbody = other.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert "Problem diagram" not in tbody


def test_empty_checklist_confirmation_lives_in_the_service(client, head, batch, semester):
    progress = _progress(batch)
    requirement = _requirement(progress.definition, name="Notes")
    with pytest.raises(ActionNotAllowed, match="empty checklist"):
        deliverables.save_requirements(
            head, progress.definition, [], max_bytes=semester.deliverable_max_bytes, warn_bytes=None
        )
    assert progress.definition.requirements.filter(pk=requirement.pk).exists()
    url = reverse("years:deliverables", args=[semester.pk, progress.definition.pk])
    client.force_login(head)
    refused = client.post(url, {"rows": "1", "r0-id": requirement.pk, "r0-remove": "1", "max_mb": "20"})
    assert "empty checklist" in refused.content.decode()
    assert progress.definition.requirements.filter(pk=requirement.pk).exists()
    client.post(url, {"rows": "1", "r0-id": requirement.pk, "r0-remove": "1", "max_mb": "20", "confirm_empty": "1"})
    assert not progress.definition.requirements.exists()


def test_uploading_again_and_reusing_evidence_keep_the_previous_file(batch, section, head):
    project = batch.project
    last = project.semester.reviews.order_by("-number").first()
    ResultRelease.objects.create(review=last, offering=project.batch.offering, released_by=head)
    item = project.semester.checklist_items.get()
    student = section["students"][0].user
    from apps.submissions.services import upload

    first = upload(student, project, item, _file("first.pdf"))
    second = upload(student, project, item, _file("second.pdf"))
    current = FinalFile.objects.get(submission__project=project, item=item)
    assert current.file_id == second.pk
    assert PreviousFinalFile.objects.filter(item_file=current, file_id=first.pk).exists()
    _progress_row, requirement, submission = _submit(batch, student, "evidence.pdf")
    _accept(section["kumar"], submission, requirement)
    reused = deliverables.use_in_final(student, project, item, submission.items.get())
    assert reused.file_id == submission.items.get().file_id
    assert PreviousFinalFile.objects.filter(item_file=reused, file_id=second.pk).exists()
    stored = file_services.store(_file("direct.pdf"), student, "final-submissions")
    kept = keep_final_file(current.submission, item, stored)
    assert kept.file_id == stored.pk


def test_the_reviewer_form_shows_submitted_evidence_and_hides_drafts(client, review_world):
    world = review_world
    progress = _progress(world["b1"])
    requirement = _requirement(progress.definition, "Design diagram")
    student = world["students"][0].user
    optional = _requirement(progress.definition, "Scratch link", sequence_no=2, required=False, kind="URL")
    deliverables.save_item(student, progress, requirement.pk, upload=_file("diagram.pdf"), revision=0)
    submission = deliverables.submit_version(student, progress)
    deliverables.decide(
        world["kumar"],
        submission,
        "return",
        outcomes={requirement.pk: {"outcome": "CORRECTION", "feedback": "Sharper lines"}},
        reason="Sharper lines",
    )
    deliverables.save_item(student, progress, optional.pk, url="https://secret.example/scratch", revision=0)
    client.force_login(world["shah"].user)
    html = client.get(reverse("evaluations:form", args=[world["r1"].pk, world["b1"].pk, "reviewer"])).content.decode()
    assert "diagram.pdf" in html
    assert reverse("files:download", args=[submission.items.get().file_id]) in html
    assert "https://secret.example/scratch" not in html


def test_autosave_submits_the_form_and_a_failed_save_does_not():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    harness = Path(__file__).with_name("deliverable_autosave_harness.mjs")
    completed = subprocess.run([node, str(harness)], check=False, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout.strip() == "ok"
