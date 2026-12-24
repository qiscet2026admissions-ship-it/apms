"""The Mentor's Pending approvals screens: the list, the review checklist and the session summary."""

import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.projects import deliverables, links, services
from apps.projects.deliverable_models import WorkspacePlace
from apps.years.models import DeliverableRequirement

pytestmark = pytest.mark.usefixtures("file_root")


def _submit(batch, student):
    """M1 with a diagram (a file) and a repository (a link), both submitted."""
    progress = services.milestone_rows(batch.project)[0]
    diagram = DeliverableRequirement.objects.create(
        definition=progress.definition, sequence_no=1, name="Design diagram", kind="FILE", required=True
    )
    repository = DeliverableRequirement.objects.create(
        definition=progress.definition, sequence_no=2, name="Repository", kind="URL", required=True
    )
    upload = SimpleUploadedFile("diagram.pdf", b"%PDF diagram", content_type="application/pdf")
    deliverables.save_item(student, progress, diagram.pk, upload=upload, note="Fans are on relay 2.")
    deliverables.save_item(student, progress, repository.pk, url="https://example.org/repo")
    return progress, diagram, repository, deliverables.submit_version(student, progress)


def test_the_review_lists_each_item_once_beside_one_document(client, batch, section):
    _, diagram, repository, submission = _submit(batch, section["students"][0].user)
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:review", args=[submission.pk])).content.decode()
    assert 'role="tab"' not in html
    for item in submission.items.all():
        assert html.count(f'data-decide-for="{item.pk}"') == 1
        assert html.count(f'data-doc-panel="{item.pk}"') == 1
    first = submission.items.get(requirement=diagram)
    other = submission.items.get(requirement=repository)
    assert re.search(rf'data-doc-panel="{first.pk}"(?! hidden)>', html)
    assert f'data-doc-panel="{other.pk}" hidden>' in html
    assert "Batch note:</span> Fans are on relay 2." in html
    # The exception's fields sit in the checklist but post with their own form.
    assert 'name="reason" form="rv-exception"' in html and '<form method="post" id="rv-exception"' in html


def test_the_exception_posted_from_the_review_approves_the_milestone(client, batch, section):
    progress, _, _, submission = _submit(batch, section["students"][0].user)
    client.force_login(section["kumar"])
    response = client.post(
        reverse("projects:review", args=[submission.pk]),
        {"action": "exception", "reason": "Shown in the lab", "request_key": "exception-1"},
        follow=True,
    )
    assert "M1 approved with an exception." in response.content.decode()
    progress.refresh_from_db()
    assert progress.is_approved


def test_inbox_filters_show_only_when_they_narrow_the_list(client, batch, section):
    progress, _, _, _ = _submit(batch, section["students"][0].user)
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:inbox")).content.decode()
    assert f"Batch {batch.number}" in html
    assert 'id="ap-section"' not in html and 'id="ap-milestone"' not in html
    assert "Start with the oldest" not in html
    # A saved filter stays visible, so it can be cleared.
    WorkspacePlace.objects.filter(user=section["kumar"], kind=WorkspacePlace.Kind.INBOX).update(
        definition_filter=progress.definition_id
    )
    html = client.get(reverse("projects:inbox")).content.decode()
    assert 'id="ap-milestone"' in html


def test_the_session_summary_lists_each_decision(client, batch, section):
    _, diagram, repository, submission = _submit(batch, section["students"][0].user)
    client.force_login(section["kumar"])
    client.post(
        reverse("projects:review", args=[submission.pk]),
        {"action": "approve", f"outcome-{diagram.pk}": "ACCEPTED", f"outcome-{repository.pk}": "ACCEPTED"},
    )
    html = client.get(reverse("projects:session")).content.decode()
    assert "1 approved" in html
    assert f"Batch {batch.number}" in html and ">Approved</span>" in html
    assert reverse("projects:detail", args=[batch.project.pk]) + "?tab=milestones" in html


PLAYER = "https://www.youtube-nocookie.com/embed/"


@pytest.mark.parametrize(
    ("url", "player"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", PLAYER + "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?t=1m30s", PLAYER + "dQw4w9WgXcQ?start=90"),
        ("https://m.youtube.com/watch?app=desktop&v=dQw4w9WgXcQ&t=42s", PLAYER + "dQw4w9WgXcQ?start=42"),
        ("http://youtube.com/watch?v=dQw4w9WgXcQ#t=1h", PLAYER + "dQw4w9WgXcQ?start=3600"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ/", PLAYER + "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ?start=5", PLAYER + "dQw4w9WgXcQ?start=5"),
        ("https://www.youtube.com/live/dQw4w9WgXcQ?si=share", PLAYER + "dQw4w9WgXcQ"),
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabc123", PLAYER + "dQw4w9WgXcQ"),
        ("https://www.youtube.com/playlist?list=PL0123456789abcdef", PLAYER + "videoseries?list=PL0123456789abcdef"),
        # Look-alike hosts, other sites and broken ids stay ordinary links.
        ("https://youtube.com.example.org/watch?v=dQw4w9WgXcQ", ""),
        ("https://example.org/watch?v=dQw4w9WgXcQ", ""),
        ("https://www.youtube.com/@campus-lab", ""),
        ("https://www.youtube.com/watch?v=dQw4w9WgXc%22onload", ""),
        ("https://www.youtube.com/playlist?list=PL%22x", ""),
        ("javascript:alert(1)", ""),
        ("", ""),
    ],
)
def test_youtube_links_become_a_player(url, player):
    assert links.youtube_player(url) == player


def test_a_link_reads_without_its_scheme():
    assert links.site("https://www.github.com/campus/air/") == "github.com"
    assert links.shown("https://www.github.com/campus/air/") == "github.com/campus/air"
    assert links.shown("not a link") == "not a link"


def test_a_youtube_link_plays_beside_the_checklist_and_other_links_get_a_card(client, batch, section):
    student = section["students"][0].user
    progress = services.milestone_rows(batch.project)[0]
    urls = {
        "Demo video": "https://youtu.be/dQw4w9WgXcQ?t=42",
        "Repository": "https://github.com/campus/air",
        "Walkthrough": "https://www.youtube.com/watch?v=aaaaaaaaaaa",
    }
    for number, (name, url) in enumerate(urls.items(), start=1):
        requirement = DeliverableRequirement.objects.create(
            definition=progress.definition, sequence_no=number, name=name, kind="URL", required=True
        )
        deliverables.save_item(student, progress, requirement.pk, url=url)
    submission = deliverables.submit_version(student, progress)
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:review", args=[submission.pk])).content.decode()
    # The shown item's video loads, sending the page's address that YouTube needs; a hidden one waits.
    shown = PLAYER + "dQw4w9WgXcQ?start=42"
    assert f'data-player="{shown}" src="{shown}"' in html
    assert f'data-player="{PLAYER}aaaaaaaaaaa" allow=' in html
    assert html.count('referrerpolicy="strict-origin-when-cross-origin"') == 2 and "allowfullscreen" in html
    assert html.count('aria-label="Open on YouTube"') == 2
    # Any other site gets a card with a button that opens it, never a frame.
    assert '<p class="rv-site-name">github.com</p>' in html
    assert 'href="https://github.com/campus/air" target="_blank" rel="noopener">Open link</a>' in html
    assert html.count("<iframe") == 2


def test_the_review_shows_what_was_asked_and_opens_pdfs_at_page_width(client, batch, section):
    progress, diagram, repository, _ = _submit(batch, section["students"][0].user)
    client.force_login(section["kumar"])
    submission = progress.submissions.get()
    # The item keeps the instructions the Batch saw when it submitted, not a later clarification.
    submission.items.filter(requirement=diagram).update(instructions="Every room, with the relay wiring.")
    DeliverableRequirement.objects.filter(pk=diagram.pk).update(instructions="Clarified later")
    html = client.get(reverse("projects:review", args=[submission.pk])).content.decode()
    asked = '<span class="rv-label">Asked:</span> Every room, with the relay wiring.'
    assert html.count(asked) == 2  # above the document, and in the row on phones
    assert "Clarified later" not in html
    diagram_file = submission.items.get(requirement=diagram).file_id
    view = reverse("files:view", args=[diagram_file])
    assert f'src="{view}#toolbar=0&amp;navpanes=0&amp;view=FitH"' in html
    # Edge's viewer fits "page width" to the window, so the script sets a zoom that fits the frame.
    edge = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0 Edg/159.0"
    edge_html = client.get(reverse("projects:review", args=[submission.pk]), HTTP_USER_AGENT=edge).content.decode()
    assert f'data-pdf-fit="{view}"' in edge_html and "view=FitH" not in edge_html
    # A first version: no "New submission", no waiting time, no file size; the project opens beside the review.
    assert "New submission" not in html and "Waiting" not in html and " bytes<" not in html
    assert 'href="' + reverse("projects:detail", args=[batch.project.pk]) + '?tab=milestones" target="_blank"' in html
    assert ">V1 file<" not in html


def test_a_resubmission_links_each_replaced_file_to_its_earlier_version(client, batch, section):
    student = section["students"][0].user
    progress, diagram, repository, first = _submit(batch, student)
    deliverables.decide(
        section["kumar"],
        first,
        "return",
        outcomes={
            diagram.pk: {"outcome": "CORRECTION", "feedback": "Label the fans."},
            repository.pk: {"outcome": "ACCEPTED", "feedback": ""},
        },
    )
    upload = SimpleUploadedFile("diagram-v2.pdf", b"%PDF labelled", content_type="application/pdf")
    deliverables.save_item(student, progress, diagram.pk, upload=upload)
    second = deliverables.submit_version(student, progress)
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:review", args=[second.pk])).content.decode()
    old = first.items.get(requirement=diagram).file_id
    link = f'<a href="{reverse("files:view", args=[old])}" target="_blank" rel="noopener"'
    # Above the document and in the row on phones; the unchanged repository has nothing to compare.
    assert html.count(link) == 2 and html.count(">V1 file</a>") == 2 and ">V1 link</a>" not in html
    assert "V2</span>" in html and "1 file revised" in html
    assert "You asked in V1:</span> Label the fans." in html
    assert client.get(reverse("files:view", args=[old])).status_code == 200


def test_several_reports_are_named_above_the_document_with_their_marks(client, batch, section):
    student = section["students"][0].user
    progress, diagram, repository, first = _submit(batch, student)
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:review", args=[first.pk])).content.decode()
    shown, other = (first.items.get(requirement=r).pk for r in (diagram, repository))
    assert (
        '<nav class="rv-reports" aria-label="Reports in this milestone" title="J / K: next or previous report">' in html
    )
    assert re.search(rf'data-doc-pick="{shown}" aria-controls="doc-{shown}" aria-current="true">Design diagram<', html)
    assert re.search(rf'data-doc-pick="{other}" aria-controls="doc-{other}">Repository<', html)
    assert 'role="tab"' not in html
    # A resubmission: the repository accepted in V1 carries its mark; the revised diagram waits for one.
    deliverables.decide(
        section["kumar"],
        first,
        "return",
        outcomes={
            diagram.pk: {"outcome": "CORRECTION", "feedback": "Label the fans."},
            repository.pk: {"outcome": "ACCEPTED", "feedback": ""},
        },
    )
    upload = SimpleUploadedFile("diagram-v2.pdf", b"%PDF labelled", content_type="application/pdf")
    deliverables.save_item(student, progress, diagram.pk, upload=upload)
    second = deliverables.submit_version(student, progress)
    html = client.get(reverse("projects:review", args=[second.pk])).content.decode()
    kept = second.items.get(requirement=repository).pk
    assert re.search(rf'data-doc-pick="{kept}" aria-controls="doc-{kept}" data-mark="ACCEPTED">Repository<', html)
    # One report name carries a mark (the item accepted earlier, whose row shows its ring filled too).
    assert len(re.findall(r'data-doc-pick="\d+"[^>]*data-mark=', html)) == 1


def test_a_single_report_needs_no_row_of_names(client, batch, section):
    progress = services.milestone_rows(batch.project)[0]
    report = DeliverableRequirement.objects.create(
        definition=progress.definition, sequence_no=1, name="Report", kind="FILE", required=True
    )
    student = section["students"][0].user
    upload = SimpleUploadedFile("report.pdf", b"%PDF report", content_type="application/pdf")
    deliverables.save_item(student, progress, report.pk, upload=upload)
    submission = deliverables.submit_version(student, progress)
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:review", args=[submission.pk])).content.decode()
    assert "rv-reports" not in html and "data-doc-pick" not in html


def test_the_review_is_a_focused_page_led_by_the_milestone(client, batch, section):
    student = section["students"][0].user
    progress, diagram, repository, first = _submit(batch, student)
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:review", args=[first.pk])).content.decode()
    # No left menu here; the milestone is the title, the Batch and project the line under it.
    assert '<div class="page has-menu rv-focus">' in html
    # Menu brings the app's menu and top bar back, remembered before the page paints.
    assert 'data-menu-toggle aria-expanded="false" aria-label="Menu" title="Menu">' in html
    assert '<i class="ti ti-menu-2" aria-hidden="true"></i></button>' in html
    assert 'if (localStorage.getItem(key) === "open") root.classList.add("rv-menu-open")' in html
    assert re.search(r'<h1 class="page-title">\s*M1 Problem Selection\s*</h1>', html)
    assert f"<span>Batch {batch.number} · " in html and "‹ Pending approvals</a> · 1 of 1" in html
    assert str(batch.offering) not in re.search(r'<div class="page-meta">(.*?)</div>', html, re.S).group(1)
    # A small two-part switch per item, and one finish button that counts what is left.
    assert html.count('title="Accept (A)">Accept</label>') == 2
    assert html.count('title="Correction (C)">Correction</label>') == 2
    finish = re.search(r"<button [^>]*data-finish[^>]*>([^<]*)</button>", html)
    assert finish.group(1) == "2 left" and " disabled" in finish.group(0) and 'title="Ctrl+Enter"' in finish.group(0)
    assert 'data-approve-label="Approve &amp; Next"' in html and 'value="skip">Skip<' in html
    assert "rv-objective" not in html
    # Both accepted: the button approves.
    for requirement in (diagram, repository):
        deliverables.save_private(
            section["kumar"], first, requirement.pk, "ACCEPTED", "", request_key=f"k{requirement.pk}"
        )
    html = client.get(reverse("projects:review", args=[first.pk])).content.decode()
    finish = re.search(r"<button [^>]*data-finish[^>]*>([^<]*)</button>", html)
    assert (
        finish.group(1) == "Approve &amp; Next"
        and " disabled" not in finish.group(0)
        and "btn-success" in finish.group(0)
    )


def test_items_accepted_earlier_fold_into_one_line(client, batch, section):
    student = section["students"][0].user
    progress, diagram, repository, first = _submit(batch, student)
    deliverables.decide(
        section["kumar"],
        first,
        "return",
        outcomes={
            diagram.pk: {"outcome": "CORRECTION", "feedback": "Label the fans."},
            repository.pk: {"outcome": "ACCEPTED", "feedback": ""},
        },
    )
    upload = SimpleUploadedFile("diagram-v2.pdf", b"%PDF labelled", content_type="application/pdf")
    deliverables.save_item(student, progress, diagram.pk, upload=upload)
    second = deliverables.submit_version(student, progress)
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:review", args=[second.pk])).content.decode()
    assert "1 accepted earlier</summary>" in html and "Accepted earlier" not in html
    finish = re.search(r"<button [^>]*data-finish[^>]*>([^<]*)</button>", html)
    assert finish.group(1) == "1 left"
