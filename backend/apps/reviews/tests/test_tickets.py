"""Expected behaviour for open tickets T-01, T-13, T-15, T-18 (see ../TICKETS.md and ../TICKETS-PLAN.md)."""

import datetime
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.permissions import ActionNotAllowed
from apps.evaluations import services as evaluations
from apps.evaluations.models import Evaluation
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as reviews
from conftest import full_marks, service_marks


def _move_session(w, days):
    """Reschedule the Section's Review 1 session to today + days, 10:00."""
    scheduling.save_session(
        w["head"],
        w["r1"],
        w["o"],
        date=timezone.localdate() + datetime.timedelta(days=days),
        start_time=datetime.time(10, 0),
        venue=w["venue"],
        batches=[w["b1"], w["b2"]],
        session=w["session"],
    )


def _submit(user, review, batch, kind):
    ev = evaluations.get_or_start(user, review, batch, kind)
    evaluations.submit(user, ev, service_marks(ev), [])
    return ev


# ------------------------------------------------- T-01 marks wait for the session


def test_t01_marks_wait_until_the_batch_session_starts(review_world):
    w = review_world
    _move_session(w, 7)
    with pytest.raises(ActionNotAllowed, match="session"):
        _submit(w["kumar"], w["r1"], w["b1"], "MENTOR")


def test_t01_marks_allowed_once_the_session_has_started(review_world):
    """Guard for the T-01 fix: a session that started yesterday leaves marking open."""
    w = review_world
    assert _submit(w["kumar"], w["r1"], w["b1"], "MENTOR").status == "SUBMITTED"


def test_t01_release_waits_for_every_batch_session(review_world):
    w = review_world
    for batch, mentor in ((w["b1"], w["kumar"]), (w["b2"], w["menon"])):
        _submit(mentor, w["r1"], batch, "MENTOR")
        _submit(w["shah"].user, w["r1"], batch, "REVIEWER")
    _move_session(w, 7)  # rescheduled after marking
    problems = results.readiness(w["r1"])[0]["problems"]
    assert any("session" in p for p in problems)


def test_t01_evaluation_form_says_when_marking_opens(client, review_world):
    w = review_world
    _move_session(w, 7)
    client.force_login(w["kumar"])
    url = reverse("evaluations:form", args=[w["r1"].pk, w["b1"].pk, "mentor"])
    client.get(url)
    ev = Evaluation.objects.filter(review=w["r1"], batch=w["b1"], kind="MENTOR").first()
    page = client.post(url, {"action": "submit", **(full_marks(ev) if ev else {})}, follow=True).content.decode()
    assert "session starts" in page
    assert not Evaluation.objects.filter(review=w["r1"], status="SUBMITTED").exists()


# ------------------------------------------ T-13 copy the document checklist


def test_t13_copy_documents_service(review_world):
    w = review_world
    r2 = w["semester"].reviews.get(number=2)
    reviews.copy_documents(w["head"], r2, w["r1"])
    assert list(r2.documents.values_list("name", "required")) == [("Slides", True), ("Demo video", False)]


def test_t13_copy_documents_from_the_review_page(client, review_world):
    w = review_world
    r2 = w["semester"].reviews.get(number=2)
    client.force_login(w["head"])
    page = client.get(reverse("reviews:detail", args=[r2.pk])).content.decode()
    assert "Copy from Review 1" in page
    response = client.post(
        reverse("reviews:detail", args=[r2.pk]), {"action": "copy_documents", "source": w["r1"].pk}, follow=True
    )
    assert "Document checklist copied from Review 1." in response.content.decode()
    assert r2.documents.count() == 2


# ------------------------------------------------ T-15 "Rubric: 2 to fix"


def test_t15_set_up_problems_are_not_labelled_rubric(client, review_world):
    w = review_world
    client.force_login(w["head"])
    html = client.get(reverse("reviews:list") + f"?semester={w['semester'].pk}").content.decode()
    head = html[html.index("<thead>") : html.index("</thead>")]
    assert re.search(r"<th[^>]*>\s*Status\s*</th>", head)  # set-up problems now sit under the status
    assert not re.search(r"<th[^>]*>\s*(Rubric|Set-up)\s*</th>", head)
    body = html[html.index("<tbody>") : html.index("</tbody>")]
    assert '?tab=setup#blockers' in body and 'to fix</a>' in body and "Rubric:" not in body


# --------------------------------------- T-18 session form labels and inputs


def test_t18_session_form_labels_point_at_their_inputs(client, review_world):
    w = review_world
    r2 = w["semester"].reviews.get(number=2)
    client.force_login(w["head"])
    html = client.get(reverse("reviews:sessions") + f"?review={r2.pk}").content.decode()
    form = html[html.index('value="session"') :]
    form = form[: form.index("</form>")]
    for name in ("date", "start_time", "minutes", "venue"):
        field = re.search(rf'<(?:input|select)[^>]*name="{name}"[^>]*>', form).group(0)
        field_id = re.search(r'id="([^"]+)"', field).group(1)
        assert re.search(rf'<label[^>]*for="{field_id}"', form), f"no label for {name}"
        assert html.count(f'id="{field_id}"') == 1, f"id {field_id} is not unique on the page"
