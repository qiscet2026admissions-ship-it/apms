"""The project Reviews tab: one row per document, each with its own upload control."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.evaluations import services
from apps.evaluations.tests.test_evaluations import published  # noqa: F401  (fixture)


def _tab(client, user, p):
    client.force_login(user)
    html = client.get(reverse("projects:detail", args=[p["b1"].project.pk]) + "?tab=reviews").content.decode()
    return html.split("data-review-docs", 1)[1]  # the documents part of the tab


def test_each_document_is_a_row_with_its_own_upload_control(client, published):  # noqa: F811
    docs = _tab(client, published["students"][0], published)
    assert "<table" not in docs.split("</ul>")[0]
    assert docs.count('name="file"') == 2 and docs.count(">Upload</button>") == 2


def test_missing_documents_read_not_uploaded_and_optional_ones_optional(client, published):  # noqa: F811
    docs = _tab(client, published["students"][0], published)
    slides, video = docs.split("Demo video", 1)
    assert "missing" not in slides  # the note above the rows says it once
    assert "Optional" in video
    assert ">Pending<" not in docs


def test_an_uploaded_document_shows_its_version_and_offers_replace(client, published):  # noqa: F811
    student = published["students"][0]
    document = published["r1"].documents.get(name="Slides")
    services.upload(student, published["r1"], published["b1"], document, SimpleUploadedFile("deck.pdf", b"%PDF-1"))
    docs = _tab(client, student, published)
    assert "v1 · deck.pdf" in docs and ">Replace</button>" in docs


def test_the_mentor_sees_documents_but_no_upload_controls(client, published):  # noqa: F811
    docs = _tab(client, published["kumar"], published)
    assert "Slides" in docs and 'name="file"' not in docs


def test_missing_documents_note_drops_once_the_review_is_released():
    from types import SimpleNamespace

    from django.template.loader import render_to_string

    review = SimpleNamespace(name="Review 1", get_status_display="Open")
    item = {"review": review, "session": None, "reviewer": None, "missing": ["Slides"], "docs": []}
    open_html = render_to_string("evaluations/project_tab_reviews.html", {"reviews": [{**item, "released": False}]})
    released_html = render_to_string("evaluations/project_tab_reviews.html", {"reviews": [{**item, "released": True}]})
    assert "1 required file missing" in open_html and "1 required file missing" not in released_html
