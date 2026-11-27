"""Assign Mentors: one year at a time by default, Mentor workload in the options, safe Replace/Remove, phone cards."""

import re

import pytest
from django.contrib.staticfiles import finders

from apps.batches.tests.test_tickets import _rows, mentors_page  # noqa: F401  (fixture)


@pytest.fixture
def two_years(client, mentors_page, make_student):  # noqa: F811
    """Adds a II Year CSE I cohort without a Mentor, next to the IV Year Sections of mentors_page."""
    make_student("24CS001", year=2, semester=3, section="I")
    return mentors_page


def _page(client, url):
    return client.get(url).content.decode()


# ------------------------------------------------------------------ optimize


def test_opens_on_the_first_year_with_a_section_without_a_mentor(client, two_years):
    p = two_years
    html = _page(client, p["url"])
    rows = _rows(html)
    assert len(rows) == 1 and "II Year" in rows[0]
    assert f'<option value="{p["master"]["years"][2].pk}" selected>' in html


def test_all_years_is_still_one_choice_away(client, two_years):
    rows = _rows(_page(client, two_years["url"] + "?year=all"))
    assert len(rows) == 4


def test_year_choices_are_plain_year_names(client, two_years):
    html = _page(client, two_years["url"])
    assert ">II Year</option>" in html and ">IV Year</option>" in html and "without a Mentor<" not in html


def test_forms_post_back_to_the_year_on_screen(client, two_years):
    p = two_years
    html = _page(client, p["url"])
    assert f'action="?semester={p["semester"].pk}&amp;year={p["master"]["years"][2].pk}"' in html


# ------------------------------------------------------------------ clarify


def test_mentor_options_show_how_many_sections_each_mentor_has(client, two_years):
    p = two_years
    select = re.search(r'<select name="faculty".*?</select>', _page(client, p["url"]), re.S).group(0)
    assert "EMP1088 · 1 Section<" in select and "EMP3001 · 0 Sections<" in select


def test_no_footer_repeating_the_rules(client, mentors_page):  # noqa: F811
    assert "Only Active faculty with the Mentor role are listed" not in _page(client, mentors_page["url"])


# ------------------------------------------------------------------ harden


def test_current_semester_tab_is_marked(client, mentors_page):  # noqa: F811
    p = mentors_page
    html = _page(client, p["url"])
    assert f'href="?semester={p["semester"].pk}" class="btn btn-primary" aria-current="page"' in html


def test_replace_and_remove_are_named_buttons_and_remove_asks_first(client, mentors_page):  # noqa: F811
    html = _page(client, mentors_page["url"])
    name = mentors_page["kumar"].full_name
    assert f'aria-label="Replace {name}"' in html
    assert f'aria-label="Remove {name}"' in html
    assert f'data-confirm="Remove {name} from IV Year · CSE · Section II?"' in html


def test_a_mentor_with_batches_offers_replace_only(client, mentors_page):  # noqa: F811
    from apps.batches.models import Batch, MentorAssignment

    p = mentors_page
    a = MentorAssignment.objects.get(faculty__user=p["kumar"], active=True)
    Batch.objects.create(offering=a.offering, mentor_assignment=a, number=1)
    html = _page(client, p["url"])
    name = p["kumar"].full_name
    assert f'aria-label="Replace {name}"' in html and f'aria-label="Remove {name}"' not in html


# ------------------------------------------------------------------ adapt


def test_phone_shows_sections_as_cards_with_44px_controls():
    css = open(finders.find("css/app.css")).read()
    assert ".mentor-table tbody tr { display: flex;" in css
    assert ".mentor-table .btn, .mentor-table .form-select, .mentor-filters .btn, .mentor-filters .form-select" in css


def test_section_filter_narrows_to_that_section_across_years_and_branches(client, two_years):
    p, m = two_years, two_years["master"]
    html = _page(client, p["url"] + f"?year=all&section={m['sections']['I'].pk}")
    rows = _rows(html)
    assert len(rows) == 3 and all(" I " in r for r in rows)
    assert 'name="section" class="form-select w-auto" aria-label="Section"' in html
    assert f'value="{m["sections"]["I"].pk}" selected' in html


def test_year_branch_and_section_pick_one_section(client, two_years):
    p, m = two_years, two_years["master"]
    q = f"?year={m['years'][4].pk}&branch={m['cse'].pk}&section={m['sections']['I'].pk}"
    rows = _rows(_page(client, p["url"] + q))
    assert len(rows) == 1 and "CSE" in rows[0]


# ------------------------------------------------------------------ Replace Mentor (code review)


def _replace(client, p, query=""):
    from django.urls import reverse

    from apps.batches.models import MentorAssignment

    a = MentorAssignment.objects.get(faculty__user=p["kumar"], active=True)
    client.force_login(p["head"] if "head" in p else p["master"]["head"])
    return a, reverse("batches:replace_mentor", args=[a.pk]) + query


def test_replace_starts_blank_and_leaves_out_co_mentors(client, mentors_page, head):  # noqa: F811
    p = {**mentors_page, "head": head}
    _, url = _replace(client, p)
    select = re.search(r'<select name="faculty".*?</select>', client.get(url).content.decode(), re.S).group(0)
    assert re.search(r'<select name="faculty"[^>]*required[^>]*>\s*<option value="">Choose a Mentor…', select)
    assert "EMP1090" not in select and "EMP3001 · 0 Sections" in select


def test_replace_returns_to_the_same_filters_and_row(client, mentors_page, head):  # noqa: F811
    p = {**mentors_page, "head": head}
    q = f"?semester={p['semester'].pk}&year=all&keep=row-x"
    _, url = _replace(client, p, q)
    assert 'href="/mentors/?semester=' in client.get(url).content.decode()
    response = client.post(url, {"faculty": p["das"].pk})
    assert response.url == f"/mentors/?semester={p['semester'].pk}&year=all&keep=row-x#row-x"


def test_a_batchs_reviewer_cannot_become_its_mentor(mentors_page, head):  # noqa: F811
    import pytest

    from apps.batches import services
    from apps.batches.models import Batch, MentorAssignment
    from apps.core.permissions import ActionNotAllowed
    from apps.reviews import scheduling

    p = mentors_page
    a = MentorAssignment.objects.get(faculty__user=p["kumar"], active=True)
    batch = Batch.objects.create(offering=a.offering, mentor_assignment=a, number=7)
    review = p["semester"].reviews.get(number=1)
    scheduling.assign_reviewer(head, review, batch, p["das"])
    with pytest.raises(ActionNotAllowed, match="reviews one of these Batches"):
        services.replace_mentor(head, a, p["das"])


def test_add_mentor_is_one_button_on_staffed_sections(client, two_years):
    p = two_years
    html = _page(client, p["url"] + "?year=all")
    # Every row offers Add; a Section that already has a Mentor keeps the choice behind a disclosure.
    assert html.count('<form method="post"') >= 1
    for chunk in html.split("<tr id=")[1:]:
        row = chunk.split("</tr>")[0]
        if 'name="action" value="assign"' in row and "mentor-chip" in row:
            # One Mentor: an Add Mentor button; two or more: a quiet "Add another" link (BR-54 sets no cap).
            assert (
                '<details class="mentor-add-more"><summary class="btn btn-sm">Add Mentor</summary>' in row
                or '<details class="mentor-add-more"><summary class="small text-primary">Add another</summary>' in row
            )
        elif 'name="action" value="assign"' in row:
            assert "<details" not in row


def test_empty_semester_note_wraps_and_names_the_semester_once():
    src = open("templates/batches/mentor_assignment.html").read()
    assert "No Active students are placed in {{ semester.label }} yet." in src
    assert "white-space:normal" in src.split("No Sections match these filters", 1)[0].rsplit("<td", 1)[1]
