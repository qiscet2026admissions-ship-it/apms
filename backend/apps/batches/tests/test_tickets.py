"""Expected behaviour for open tickets T-05, T-06, T-11 (see ../TICKETS.md and ../TICKETS-PLAN.md)."""

import re

import pytest
from django.urls import reverse

from apps.batches import services
from apps.batches.models import Batch, MentorAssignment
from apps.core.permissions import ActionNotAllowed
from conftest import enrollment_ids


@pytest.fixture
def mentors_page(client, section, head, semester, master, make_student, make_faculty):
    """IV CSE II (Mentors Kumar, Menon), IV CSE I (no Mentor), IV ECE I (no Mentor); Head signed in."""
    make_student("22EC001", branch="ece", section="I")
    das = make_faculty("EMP3001")
    client.force_login(head)
    return {**section, "semester": semester, "master": master, "das": das, "url": reverse("batches:mentor_assignment")}


def _rows(html):
    body = html[html.index("<tbody>") : html.index("</tbody>")]
    # Section rows only (they carry their anchor id), not the Branch group-header rows.
    return [re.sub(r"<[^>]+>", " ", r) for r in re.findall(r'<tr id="row-[^>]*>.*?</tr>', body, re.S)]


# ---------------------------------------------------- T-05 Mentors page filters


def test_t05_filter_by_branch(client, mentors_page):
    p = mentors_page
    rows = _rows(client.get(p["url"] + f"?branch={p['master']['ece'].pk}").content.decode())
    assert len(rows) == 1 and "ECE" in rows[0]


def test_t05_only_sections_without_a_mentor(client, mentors_page):
    p = mentors_page
    rows = _rows(client.get(p["url"] + "?without=1").content.decode())
    assert len(rows) == 2 and all("No Mentor" in r for r in rows)


def test_t05_add_keeps_the_filter_and_names_the_section(client, mentors_page):
    p = mentors_page
    m = p["master"]
    query = f"?semester={p['semester'].pk}&branch={m['cse'].pk}"
    data = {
        "action": "assign",
        "faculty": p["das"].pk,
        "year": m["years"][4].pk,
        "branch": m["cse"].pk,
        "section": m["sections"]["I"].pk,
    }
    response = client.post(p["url"] + query, data)
    assert f"branch={m['cse'].pk}" in response.url and "#" in response.url
    page = client.get(response.url).content.decode()
    assert "assigned to IV Year · CSE · Section I" in page


# --------------------------------------------------- T-06 person dropdowns


def test_t06_mentor_dropdown_starts_empty_shows_ids_and_groups(client, mentors_page):
    html = client.get(mentors_page["url"]).content.decode()
    select = re.search(r'<select name="faculty".*?</select>', html, re.S).group(0)
    assert re.search(r'<select name="faculty"[^>]*>\s*<option value="">', select)
    assert "EMP3001" in select
    assert '<optgroup label="CSE"' in select


def test_t06_add_without_choosing_asks_for_a_mentor(client, mentors_page):
    p = mentors_page
    m = p["master"]
    data = {"action": "assign", "faculty": "", "year": m["years"][4].pk, "branch": m["cse"].pk}
    data["section"] = m["sections"]["I"].pk
    response = client.post(p["url"], data, follow=True)
    assert response.status_code == 200 and "Choose a Mentor." in response.content.decode()
    assert not MentorAssignment.objects.filter(offering__section__code="I").exists()


def test_t06_reviewer_dropdown_starts_empty(client, review_world):
    client.force_login(review_world["head"])
    html = client.get(reverse("reviews:reviewer_assignment")).content.decode()
    assert re.search(r'<select name="mentor-reviewer-\d+"[^>]*>\s*<option value="">', html)  # the per-Mentor pick starts on "Choose…"


# ---------------------------------------------------- T-11 Form Batches


def test_t11_leader_outside_the_ticked_students_is_explained(section):
    o = section["offering"]
    with pytest.raises(ActionNotAllowed, match="The Leader must be one of the ticked students."):
        services.create_batch(
            section["kumar"], o, 1, enrollment_ids(o, "22CS001", "22CS002"), enrollment_ids(o, "22CS003")[0]
        )


def test_t11_an_error_keeps_the_ticked_students(client, section):
    o = section["offering"]
    client.force_login(section["kumar"])
    picked = enrollment_ids(o, "22CS001", "22CS002")
    response = client.post(
        reverse("batches:board", args=[o.pk]),
        {"action": "create", "number": 1, "members": picked, "leader": enrollment_ids(o, "22CS003")[0]},
    )
    assert response.status_code == 200  # shown again, not redirected
    html = response.content.decode()
    for pk in picked:
        assert re.search(rf'name="members" value="{pk}"[^>]*checked', html)
    assert not Batch.objects.exists()


def test_t11_students_can_be_filtered(client, section):
    client.force_login(section["kumar"])
    html = client.get(reverse("batches:board", args=[section["offering"].pk])).content.decode()
    assert "data-filter-students" in html


def test_t05_section_just_given_a_mentor_stays_in_view(client, mentors_page):
    p = mentors_page
    m = p["master"]
    data = {
        "action": "assign",
        "faculty": p["das"].pk,
        "year": m["years"][4].pk,
        "branch": m["cse"].pk,
        "section": m["sections"]["I"].pk,
    }
    response = client.post(p["url"] + f"?semester={p['semester'].pk}&without=1", data)
    rows = _rows(client.get(response.url).content.decode())
    assert any("User EMP3001" in r for r in rows)  # kept although it now has a Mentor
    assert all("CSE" not in r or "No Mentor" in r or "EMP3001" in r for r in rows)
