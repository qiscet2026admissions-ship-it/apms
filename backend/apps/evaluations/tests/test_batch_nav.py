"""Prev / Next and the Batch dropdown on the evaluation screen."""

import re
from pathlib import Path

from django.conf import settings
from django.urls import reverse

from apps.batches.models import Batch, MentorAssignment, SectionOffering
from apps.evaluations import services
from apps.evaluations.models import Evaluation
from apps.reviews import scheduling
from apps.reviews.models import ReviewerAssignment, SectionPublication


def _url(w, batch, kind="reviewer"):
    return reverse("evaluations:form", args=[w["r1"].pk, batch.pk, kind])


def _page(client, user, w, batch, kind="reviewer"):
    client.force_login(user)
    return client.get(_url(w, batch, kind)).content.decode()


def test_prev_and_next_link_the_neighbours(client, review_world):
    w = review_world
    first = _page(client, w["shah"].user, w, w["b1"])
    assert f'href="{_url(w, w["b2"])}"' in first and 'aria-label="Next Batch: Batch 2"' in first
    assert 'aria-label="Prev Batch' not in first
    # The unavailable end is a real disabled button, so its role and state reach screen readers.
    assert (
        '<button type="button" class="btn" disabled aria-label="Prev: no earlier Batch">'
        '<i class="ti ti-chevron-left me-1" aria-hidden="true"></i><span class="eval-nav-word">Prev</span></button>'
    ) in first
    assert (
        '<span class="eval-nav-word">Next</span><i class="ti ti-chevron-right ms-1" aria-hidden="true"></i></a>'
        in first
    )
    second = _page(client, w["shah"].user, w, w["b2"])
    assert f'href="{_url(w, w["b1"])}"' in second and 'aria-label="Prev Batch: Batch 1"' in second
    assert 'aria-label="Next Batch' not in second and 'disabled aria-label="No next Batch"' in second
    assert 'aria-disabled="true"' not in second


def test_every_icon_on_the_form_is_hidden_from_screen_readers(client, review_world):
    # Tabler glyphs are private-use characters; unhidden, they reach the accessibility tree as text.
    w = review_world
    html = _page(client, w["shah"].user, w, w["b1"])
    icons = re.findall(r"<i class=\"ti [^>]*>", html)
    assert icons and all('aria-hidden="true"' in i for i in icons), [i for i in icons if "aria-hidden" not in i]


def test_narrow_header_keeps_icon_links_on_one_row():
    css = Path(settings.BASE_DIR, "static/css/app.css").read_text(encoding="utf-8")
    rule = css.split("@container header-bar (max-width: 16rem) {", 1)[1].split("\n", 1)[0]
    assert "header .navbar-nav .nav-link.px-2 { padding-inline: 4px !important; min-width: 44px;" in rule


def test_dropdown_lists_my_batches_with_status(client, review_world):
    w = review_world
    services.get_or_start(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    html = _page(client, w["shah"].user, w, w["b1"])
    assert "data-batch-jump" in html and 'aria-label="Batch"' in html
    assert "<optgroup" not in html
    assert f'<option value="{_url(w, w["b1"])}" selected>' in html
    assert f'<option value="{_url(w, w["b2"])}">' in html
    assert "· Draft</option>" not in html and "· Not started</option>" not in html  # the status is in the title


def test_reviewer_sees_only_assigned_batches(client, review_world, make_faculty):
    w = review_world
    other = make_faculty("EMP1103")
    scheduling.assign_reviewer(w["head"], w["r1"], w["b1"], other)
    html = _page(client, other.user, w, w["b1"])
    assert "data-batch-jump" not in html and _url(w, w["b2"]) not in html


def test_head_gets_the_sections_batches(client, review_world):
    w = review_world
    services.get_or_start(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    html = _page(client, w["head"], w, w["b1"])
    assert f'<option value="{_url(w, w["b1"])}" selected>' in html
    assert f'<option value="{_url(w, w["b2"])}">' in html


def test_navigation_queries_do_not_grow_with_batches(review_world, django_assert_max_num_queries):
    w = review_world
    with django_assert_max_num_queries(6):
        nav = services.batch_navigation(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    assert nav["prev"] is None and nav["next"]["batch"] == w["b2"]
    assert [i["status"] for _, items in nav["groups"] for i in items] == ["Not started", "Not started"]


def test_phone_css():
    css = Path(settings.BASE_DIR, "static/css/app.css").read_text(encoding="utf-8")
    assert "@media (pointer: coarse) {\n  .eval-nav .btn, .eval-nav .form-select { min-height: 2.75rem; }" in css
    assert "@media (max-width: 767.98px) {\n  .eval-nav { flex: 0 0 100%;" in css
    assert Path(settings.BASE_DIR, "static/js/batch-jump.js").exists()


def test_tablet_puts_nav_on_its_own_row_under_the_title():
    css = Path(settings.BASE_DIR, "static/css/app.css").read_text(encoding="utf-8")
    rule = css.split("@media (min-width: 768px) and (max-width: 1439.98px) {", 1)[1].split("\n}", 1)[0]
    assert ".page-actions-wide { flex: 0 0 100%; width: 100%; margin-left: 0 !important; }" in rule
    form = Path(settings.BASE_DIR, "templates/evaluations/form.html").read_text(encoding="utf-8")
    assert "{% if nav.prev or nav.next %} page-actions-wide{% endif %}" in form  # no :has(), for older browsers


def test_large_text_on_phones_keeps_only_the_chevrons():
    css = Path(settings.BASE_DIR, "static/css/app.css").read_text(encoding="utf-8")
    rule = css.split("@container (max-width: 20em) {", 1)[1].split("\n}", 1)[0]
    assert ".eval-nav .eval-nav-word { position: absolute; width: 1px;" in rule
    assert "display: none" not in rule
    assert "  .eval-nav { container-type: inline-size; }" in css


def test_mentor_viewing_a_submitted_reviewer_evaluation_gets_no_navigation(client, review_world):
    w = review_world
    services.get_or_start(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    Evaluation.objects.filter(batch=w["b1"], kind="REVIEWER").update(status="SUBMITTED")
    html = _page(client, w["kumar"], w, w["b1"])
    assert "Reviewer Evaluation" in html
    assert "data-batch-jump" not in html and _url(w, w["b2"]) not in html


def test_groups_span_sections_in_order(client, review_world):
    w = review_world
    other = SectionOffering.objects.create(
        semester=w["o"].semester,
        year=w["o"].year,
        branch=w["o"].branch,
        section=type(w["o"].section).objects.get(code="I"),
    )
    assignment = MentorAssignment.objects.create(offering=other, faculty=w["menon"].faculty, assigned_by=w["head"])
    b5 = Batch.objects.create(offering=other, mentor_assignment=assignment, number=5)
    SectionPublication.objects.create(review=w["r1"], offering=other)
    ReviewerAssignment.objects.create(review=w["r1"], batch=b5, reviewer=w["shah"], assigned_by=w["head"])
    nav = services.batch_navigation(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    assert [(o.section.code, [i["batch"].number for i in items]) for o, items in nav["groups"]] == [
        ("I", [5]),
        ("II", [1, 2]),
    ]
    assert nav["prev"]["batch"] == b5 and nav["next"]["batch"] == w["b2"]
    html = _page(client, w["shah"].user, w, w["b1"])
    assert html.count("<optgroup") == 2 and html.index(f'label="{b5.offering}"') < html.index(f'label="{w["o"]}"')


def test_a_pick_from_the_open_batch_list_goes_there():
    # The open list's Enter never reaches the select, so the key that opened it must not hold the change back.
    js = Path(settings.BASE_DIR, "static/js/batch-jump.js").read_text(encoding="utf-8")
    assert "e.key === ' ' || e.key === 'F4' || (e.altKey && (e.key === 'ArrowDown' || e.key === 'ArrowUp'))" in js
    assert "else if (opens(e)) keyed = false;" in js
    assert "s.addEventListener('change', function () { if (!keyed) go(); });" in js
