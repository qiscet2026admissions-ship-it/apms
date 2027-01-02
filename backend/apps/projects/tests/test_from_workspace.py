"""Files of the Workspace used again in Milestones and Reviews (BR-362)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from apps.batches import services as batches
from apps.evaluations.models import SubmissionVersion
from apps.files import services as files
from apps.files.models import FileRecord
from apps.projects import services, workspace
from apps.projects.models import WorkspaceFile, WorkspaceUpdate
from apps.years.models import DeliverableRequirement
from conftest import enrollment_ids

K = WorkspaceUpdate.Kind


@pytest.fixture
def team(section, batch, file_root):
    project = batch.project
    progress = services.milestone_rows(project)[0]
    report = DeliverableRequirement.objects.create(
        definition=progress.definition, sequence_no=1, name="Design", kind="FILE", formats="pdf"
    )
    return {"project": project, "student": section["students"][0].user, "progress": progress, "report": report}


def put(user, project, name="design.pdf", body=b"%PDF design"):
    entry = workspace.write(user, project, K.NOTE, {"text": name}, [SimpleUploadedFile(name, body)])
    return entry, entry.files.get()


def pick(client, team, file, **more):
    data = {"progress": team["progress"].pk, "requirement": team["report"].pk, "revision": "0"}
    data |= {"workspace_file": file.pk, **more}
    url = reverse("projects:deliverable_save", args=[team["project"].pk])
    return client.post(url, data, headers={"X-Autosave": "1"})


def offered(client, project):
    entries = client.get(services.url(project, "milestones")).context["work"]["items"]
    return [[row.file.original_file_name for row in entry["from_workspace"]] for entry in entries]


def test_a_milestone_takes_a_copy_that_outlives_the_note(client, team):
    project, student = team["project"], team["student"]
    entry, file = put(student, project)
    client.force_login(student)
    assertContains(client.get(services.url(project, "milestones")), "From Workspace")
    answer = pick(client, team, file).json()
    assert answer["ok"] and "design.pdf" in answer["row_html"]
    copy = team["progress"].draft.items.get().file
    assert copy.pk != file.pk and copy.original_file_name == "design.pdf" and copy.storage_path != file.storage_path
    workspace.remove(student, project, entry.pk)
    assert not FileRecord.objects.filter(pk=file.pk).exists()
    assert files.absolute(copy).read_bytes() == b"%PDF design"


def test_only_files_that_an_upload_would_accept_are_offered(client, team):
    project, student = team["project"], team["student"]
    client.force_login(student)
    assert offered(client, project) == [[]]
    _, plan = put(student, project, "plan.pdf", b"%PDF" + b"x" * 200)
    _, picture = put(student, project, "screen.png", b"\x89PNG")
    put(student, project, "design.pdf")
    assert offered(client, project) == [["design.pdf", "plan.pdf"]]  # the newest first
    refused = pick(client, team, picture)
    assert refused.status_code == 400 and "accepts pdf" in refused.json()["error"]
    DeliverableRequirement.objects.filter(pk=team["report"].pk).update(max_bytes=100)
    assert offered(client, project) == [["design.pdf"]]
    refused = pick(client, team, plan)
    assert refused.status_code == 400 and "or smaller" in refused.json()["error"]
    DeliverableRequirement.objects.filter(pk=team["report"].pk).update(kind="URL", max_bytes=None, formats="")
    assert offered(client, project) == [[]]  # a link is wanted


def test_a_file_of_another_batch_or_one_taken_out_is_refused(client, section, team):
    rolls = enrollment_ids(section["offering"], "22CS004", "22CS005", "22CS006")
    other = batches.create_batch(section["kumar"], section["offering"], 2, rolls, rolls[0]).project
    _, theirs = put(section["students"][3].user, other)
    entry, ours = put(team["student"], team["project"])
    client.force_login(team["student"])
    assert offered(client, team["project"]) == [["design.pdf"]]
    refused = pick(client, team, theirs)
    assert refused.status_code == 400 and refused.json()["error"] == "This file is no longer in the Workspace."
    WorkspaceFile.objects.filter(file=ours).update(removed_at=entry.created_at)
    assert offered(client, team["project"]) == [[]]
    assert pick(client, team, ours).status_code == 400
    assert pick(client, team, ours, workspace_file="x").status_code == 400
    assert not hasattr(team["progress"], "draft")


def test_the_mentor_is_not_offered_it(client, section, team):
    put(team["student"], team["project"])
    client.force_login(section["kumar"])
    assertNotContains(client.get(services.url(team["project"], "milestones")), "From Workspace")


def test_a_review_document_takes_a_copy_too(client, review_world):
    w, project = review_world, review_world["b1"].project
    student, slides = w["students"][0].user, w["r1"].documents.get(name="Slides")
    page = services.url(project, "reviews")
    client.force_login(student)
    assertNotContains(client.get(page), "From Workspace")
    _, file = put(student, project, "slides.pdf")
    assertContains(client.get(page), "From Workspace")
    data = {"action": "upload", "review": w["r1"].pk, "document": slides.pk}
    client.post(page, {**data, "workspace_file": file.pk})
    version = SubmissionVersion.objects.get(submission__document=slides)
    assert version.file.original_file_name == "slides.pdf" and version.file_id != file.pk
    assert version.uploaded_by == student
    _, theirs = put(w["students"][3].user, w["b2"].project)
    answer = client.post(page, {**data, "workspace_file": theirs.pk}, follow=True)
    assertContains(answer, "This file is no longer in the Workspace.")
    assert SubmissionVersion.objects.count() == 1
    client.force_login(w["kumar"])
    assertNotContains(client.get(page), "From Workspace")
