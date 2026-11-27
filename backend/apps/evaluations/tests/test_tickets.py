"""Expected behaviour for open tickets T-04, T-08, T-17 (see ../TICKETS.md and ../TICKETS-PLAN.md)."""

import re

from django.urls import reverse

from apps.evaluations import services as evaluations
from apps.evaluations.models import Evaluation
from conftest import full_marks


def _url(w, batch, kind):
    return reverse("evaluations:form", args=[w["r1"].pk, batch.pk, kind])


def _submit(client, w, batch, kind):
    url = _url(w, batch, kind)
    client.get(url)
    user = batch.mentor_assignment.faculty.user if kind == "mentor" else w["shah"].user
    ev = evaluations.find_or_new(user, w["r1"], batch, kind.upper())
    return client.post(url, {"action": "submit", **full_marks(ev)})


# ------------------------------------------------ T-04 viewing is not starting


def test_t04_opening_the_form_creates_nothing(client, review_world):
    w = review_world
    client.force_login(w["shah"].user)
    assert client.get(_url(w, w["b1"], "reviewer")).status_code == 200
    assert not Evaluation.objects.filter(review=w["r1"], batch=w["b1"]).exists()
    row = re.search(r"<tr>.*?Batch 1.*?</tr>", client.get(reverse("evaluations:list")).content.decode(), re.S).group(0)
    assert "Not started" in row and "Draft" not in row


def test_t04_saving_a_draft_starts_the_evaluation(client, review_world):
    """Guard for the T-04 fix: the first save still creates a Draft."""
    w = review_world
    client.force_login(w["shah"].user)
    url = _url(w, w["b1"], "reviewer")
    client.get(url)
    client.post(url, {"action": "save"})
    assert Evaluation.objects.get(review=w["r1"], batch=w["b1"], kind="REVIEWER").status == "DRAFT"


# ------------------------------------------------ T-08 next Batch after submit


def test_t08_submit_moves_to_the_next_pending_evaluation(client, review_world):
    w = review_world
    client.force_login(w["shah"].user)  # Reviewer of Batch 1 and Batch 2
    response = _submit(client, w, w["b1"], "reviewer")
    assert response.status_code == 302 and response.url == _url(w, w["b2"], "reviewer")
    last = _submit(client, w, w["b2"], "reviewer")
    assert last.url == reverse("evaluations:list")


# ------------------------------------------- T-17 wording on the evaluation form


def test_t17_locked_evaluation_does_not_invite_evaluating(client, review_world):
    w = review_world
    client.force_login(w["kumar"])
    _submit(client, w, w["b1"], "mentor")
    page = client.get(_url(w, w["b1"], "mentor")).content.decode()
    assert "Missing: Slides</span>" in page  # the warning stays, once, in the Files heading
    assert "never stops marking" not in page


def test_t17_missing_optional_document_is_not_a_warning(client, review_world):
    w = review_world
    client.force_login(w["kumar"])
    page = client.get(_url(w, w["b1"], "mentor")).content.decode()
    assert re.search(r'Slides · <span class="text-warning">missing</span>', page)  # required: warning
    assert re.search(r'Demo video · <span class="text-secondary">optional · not uploaded</span>', page)
    assert 'Demo video · <span class="text-secondary">missing' not in page  # words, not only colour, tell them apart
