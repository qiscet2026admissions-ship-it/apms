"""The All sections register shows section progress and filters for long lists."""

import re

import pytest
from django.urls import reverse

from apps.batches import services
from conftest import enrollment_ids

URL = reverse("batches:formation") + "?view=formation"


def _text(response):
    return response.content.decode()


@pytest.fixture
def many(head, semester, master, make_student, make_faculty, section):
    """Head's view: IV CSE II (6 students, 2 Mentors) plus IV CSE I and IV ECE I, each with a Mentor."""
    make_student("22EC001", branch="ece", section="I")
    make_student("22EC002", branch="ece", section="I")
    iyer = make_faculty("EMP3001")
    for branch, code in (("cse", "I"), ("ece", "I")):
        services.assign_mentor(head, semester, master["years"][4], master[branch], master["sections"][code], iyer)
    o = section["offering"]
    ids = enrollment_ids(o, "22CS001", "22CS002", "22CS003")
    services.create_batch(section["kumar"], o, 1, ids, ids[0])
    return {**section, "iyer": iyer, "master": master, "semester": semester}


def _row_html(html, name):
    m = re.search(
        rf'<tr [^>]*id="section-[^"]+"[^>]*>(?:(?!</tr>).)*{re.escape(name)}(?:(?!</tr>).)*</tr>',
        html, re.S,
    )
    return m.group(0) if m else ""


def _row(html, name):
    raw = _row_html(html, name)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)) if raw else ""


def _cell(html, name, col):
    raw = _row_html(html, name)
    m = re.search(rf'data-col="{col}"[^>]*>(.*?)</t[dh]>', raw, re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1))).strip() if m else ""


def test_each_section_shows_its_progress(client, head, many):
    client.force_login(head)
    html = _text(client.get(URL))
    name = "IV Year · CSE · Section II"
    assert _cell(html, name, "students") == "6"
    assert _cell(html, name, "assigned") == "3"
    assert _cell(html, name, "unassigned") == "3"
    assert _cell(html, name, "batches") == "1"
    assert "confirmed" not in _row(html, name)
    ece = "IV Year · ECE · Section I"
    assert _cell(html, ece, "students") == "2"
    assert _cell(html, ece, "assigned") == "0"
    assert _cell(html, ece, "unassigned") == "2"
    assert 'data-auto="false" data-compact="true"' in html


def test_sections_are_grouped_under_their_semester(client, head, many):
    client.force_login(head)
    html = _text(client.get(URL))
    assert "2026–27 · Semester I</h2>" not in html  # one semester: the page header already names it
    assert 'class="small text-secondary">2026–27 · Semester I</div>' not in html  # no longer repeated per row


def test_filters_show_only_for_long_lists(client, head, many, make_faculty):
    client.force_login(head)
    assert 'name="branch"' not in _text(client.get(URL))  # 3 Sections: no filters
    m = many["master"]
    for code in ("III",):
        services.assign_mentor(head, many["semester"], m["years"][4], m["ece"], m["sections"][code], many["iyer"])
    from apps.batches import views

    views.LIST_FILTERS_FROM = 3
    try:
        response = client.get(URL)
        html = _text(response)
        assert 'name="branch"' in html and 'name="year"' in html and 'name="sec"' in html
        assert response.context["branches"] == [m["cse"], m["ece"]]
    finally:
        views.LIST_FILTERS_FROM = 9


def test_filters_narrow_the_list(client, head, many):
    from apps.batches import views

    views.LIST_FILTERS_FROM = 1
    try:
        client.force_login(head)
        html = _text(client.get(URL + f"&branch={many['master']['ece'].pk}"))
        assert "IV Year · ECE · Section I" in html and "IV Year · CSE" not in html
        # Finalise CSE II to check "Needs work only".
        o = many["offering"]
        ids = enrollment_ids(o, "22CS004", "22CS005", "22CS006")
        services.create_batch(many["menon"], o, 2, ids, ids[0])
        services.confirm_formation(many["kumar"], o)
        services.confirm_formation(many["menon"], o)
        html = _text(client.get(URL + "&todo=1"))
        assert "IV Year · CSE · Section II" not in html and "IV Year · CSE · Section I" in html
    finally:
        views.LIST_FILTERS_FROM = 9


def test_a_filter_that_leaves_one_section_does_not_jump_to_it(client, head, many):
    from apps.batches import views

    views.LIST_FILTERS_FROM = 1
    try:
        client.force_login(head)
        response = client.get(URL + f"&branch={many['master']['ece'].pk}")
        assert response.status_code == 200  # stays on the list so the filter can be changed
    finally:
        views.LIST_FILTERS_FROM = 9


def test_list_query_count_does_not_grow_with_sections(client, head, many, django_assert_max_num_queries):
    client.force_login(head)
    with django_assert_max_num_queries(25):
        client.get(URL)


def test_mentor_sees_only_own_sections_with_full_mentor_counts(client, many, head):
    m = many["master"]
    services.assign_mentor(head, many["semester"], m["years"][4], m["cse"], m["sections"]["II"], many["iyer"])
    o = many["offering"]
    ids = enrollment_ids(o, "22CS004", "22CS005", "22CS006")
    services.create_batch(many["menon"], o, 2, ids, ids[0])
    client.force_login(many["iyer"].user)
    html = _text(client.get(URL))
    name = "IV Year · CSE · Section II"
    assert _cell(html, name, "confirmed") == "0"
    assert _cell(html, name, "mentors") == "3"
    assert "IV Year · ECE · Section I" in html


def test_section_without_mentor_says_so(client, head, many):
    from apps.batches.models import MentorAssignment

    MentorAssignment.objects.filter(offering__branch=many["master"]["ece"]).update(active=False)
    client.force_login(head)
    name = "IV Year · ECE · Section I"
    html = _text(client.get(URL))
    assert _cell(html, name, "status") == "No mentor"
    assert "0 / 0" not in _row(html, name)
