"""The Milestones tab: a visit opens the current milestone, the strip opens any other in one click, an upload saves
in place, and the More menu offers each role only what it may do."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.projects import deliverables, services
from apps.years.models import DeliverableRequirement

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


def _tab(client, user, project, query=""):
    client.force_login(user)
    return client.get(reverse("projects:detail", args=[project.pk]) + "?tab=milestones" + query).content.decode()


def _opened(html):
    """The milestone the strip marks as open."""
    strip = html.split('class="ms-strip"')[1].split("</nav>")[0]
    return int(strip.split('" aria-current="page"')[0].rsplit("milestone=", 1)[1])


def test_a_visit_opens_the_current_milestone_and_the_strip_opens_any_other(client, batch, section):
    project = batch.project
    rows = services.milestone_rows(project)
    student = section["students"][0].user
    assert _opened(_tab(client, student, project, f"&milestone={rows[2].pk}")) == rows[2].pk
    # Returning users land on the current milestone, wherever they were last.
    assert _opened(_tab(client, student, project)) == rows[0].pk
    # A Project Hour advice link opens the milestone it is about.
    assert _opened(_tab(client, student, project, f"&advice_for={rows[1].pk}")) == rows[1].pk
    # A milestone that is not this project's falls back to the current one.
    assert _opened(_tab(client, student, project, "&milestone=999999")) == rows[0].pk


def test_an_upload_saves_in_place_and_brings_submit_for_approval(client, batch, section):
    project = batch.project
    progress = services.milestone_rows(project)[0]
    diagram = _requirement(progress.definition)
    _requirement(progress.definition, "Demo video", sequence_no=2, kind="URL", required=False)
    client.force_login(section["students"][0].user)
    response = client.post(
        reverse("projects:deliverable_save", args=[project.pk]),
        {"progress": progress.pk, "requirement": diagram.pk, "revision": "0", "file": _file()},
        HTTP_X_AUTOSAVE="1",
    )
    body = response.json()
    assert body["ok"] and body["primary_action"] == "submit" and body["revision"]
    # The page swaps in the saved row and the new status line without a reload.
    row = body["row_html"]
    assert f'data-requirement="{diagram.pk}"' in row and 'data-status="saved"' in row
    assert "diagram.pdf" in row and ">Replace<" in row and 'data-slot="actions"' in row
    assert "1 of 1 required item ready" in body["status_html"] and "data-status-line" in body["status_html"]
    assert "data-step-open" in body["step_html"] and f"milestone={progress.pk}" in body["step_html"]

    submitted = client.post(
        reverse("projects:deliverable_submit", args=[project.pk]), {"progress": progress.pk}, follow=True
    ).content.decode()
    # Once submitted, the version history sits behind the More menu.
    assert 'data-bs-target="#ms-history"' in submitted and ">V1<" in submitted.split('id="ms-history"')[1]


def test_a_failed_autosave_says_why_and_saves_nothing(client, batch, section):
    project = batch.project
    progress = services.milestone_rows(project)[0]
    diagram = _requirement(progress.definition, formats="png")
    client.force_login(section["students"][0].user)
    response = client.post(
        reverse("projects:deliverable_save", args=[project.pk]),
        {"progress": progress.pk, "requirement": diagram.pk, "revision": "0", "file": _file()},
        HTTP_X_AUTOSAVE="1",
    )
    assert response.status_code == 400
    body = response.json()
    assert body["ok"] is False and body["error"]
    assert "row_html" not in body
    assert deliverables.primary_action(progress)[1] != "submit"


def test_the_more_menu_does_not_replace_the_main_menu(client, batch, section):
    html = _tab(client, section["students"][0].user, batch.project)
    nav = html.split('aria-label="Main"', 1)[1].split("</nav>", 1)[0]
    assert "My Project" in nav and ">soon<" not in nav
    assert 'data-bs-target="#ms-note"' in html


def test_the_more_menu_offers_each_role_only_its_own_actions(client, batch, section, head):
    project = batch.project
    rows = services.milestone_rows(project)
    _requirement(rows[0].definition)

    student = _tab(client, section["students"][0].user, project)
    assert 'data-bs-target="#ms-note"' in student and 'id="ms-note"' in student
    for target in ("#ms-guidance", "#ms-extend", "#ms-exception", "#ms-revoke", "#ms-history"):
        assert target not in student

    mentor = _tab(client, section["kumar"], project)
    assert 'data-bs-target="#ms-guidance"' in mentor and 'data-bs-target="#ms-exception"' in mentor
    assert "#ms-note" not in mentor and "#ms-extend" not in mentor and "#ms-revoke" not in mentor
    # Nothing is submitted, so there is no one-click approval; the exception route asks for a reason.
    assert ">Approve Milestone<" not in mentor
    dialog = mentor.split('id="ms-exception"')[1].split('class="modal fade')[0]
    assert 'name="exception_reason" required' in dialog and 'value="approve_milestone"' in dialog

    # Another Mentor of the Section sees where the Batch stands, not its files, and has no menu.
    other = _tab(client, section["menon"], project)
    assert 'class="ms-strip"' in other and 'class="ms-rows"' not in other and "ms-more" not in other

    # The Head extends the deadline; the checklist stays with the Batch and its Mentor.
    head_page = _tab(client, head, project)
    assert 'data-bs-target="#ms-extend"' in head_page and 'name="new_deadline"' in head_page
    assert 'class="ms-rows"' not in head_page and "#ms-exception" not in head_page


def test_an_extension_reopens_the_extended_milestone(client, batch, section, head):
    from datetime import timedelta

    project = batch.project
    rows = services.milestone_rows(project)
    later = rows[1]
    new_deadline = (later.effective_deadline + timedelta(days=7)).date()
    client.force_login(head)
    page = client.post(
        reverse("projects:detail", args=[project.pk]) + "?tab=milestones",
        {"action": "extend", "progress": later.pk, "new_deadline": new_deadline.isoformat()},
        follow=True,
    ).content.decode()
    assert f"M{later.definition.sequence_no} deadline extended for this Batch." in page
    assert _opened(page) == later.pk and "(extended)" in page


def test_guidance_and_notes_from_the_more_menu_reach_the_other_side(client, batch, section):
    project = batch.project
    current = services.milestone_rows(project)[0]
    mentor_page = _tab(client, section["kumar"], project)
    guidance = mentor_page.split('id="ms-guidance"')[1].split('class="modal fade')[0]
    assert f'action="{reverse("projects:deliverable_guidance", args=[project.pk])}"' in guidance
    assert 'name="guidance"' in guidance and f'name="progress" value="{current.pk}"' in guidance
    client.post(
        reverse("projects:deliverable_guidance", args=[project.pk]),
        {"progress": current.pk, "guidance": "Start with the data flow."},
    )

    student = section["students"][0].user
    student_page = _tab(client, student, project)
    assert "From your Mentor" in student_page and "Start with the data flow." in student_page
    note = student_page.split('id="ms-note"')[1].split('class="modal fade')[0]
    assert 'value="note"' in note and 'name="note"' in note and f'name="progress" value="{current.pk}"' in note
    client.post(
        reverse("projects:detail", args=[project.pk]) + "?tab=milestones",
        {"action": "note", "progress": current.pk, "note": "Our sensor kit arrives on Monday."},
    )
    assert "Note from the Batch" in _tab(client, section["kumar"], project)
    assert "Our sensor kit arrives on Monday." in _tab(client, section["kumar"], project)
