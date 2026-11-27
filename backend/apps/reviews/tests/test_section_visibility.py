"""Mentors and Reviewers see only the Sections they belong to on the Review and Sessions pages;
the Head and Admin see every Section."""

import pytest
from django.urls import reverse

from apps.batches.models import SectionOffering
from apps.core.permissions import can
from apps.core.roles import REVIEWER
from conftest import enrollment_ids

OWN = "IV Year · CSE · Section II"
OTHER = "IV Year · CSE · Section I"


@pytest.fixture
def other_section(review_world, master, make_student, make_faculty):
    """IV CSE I with one Batch, mentored by Iyer; nobody from IV CSE II mentors or reviews it."""
    from apps.batches import services as batches

    w = review_world
    for roll in ("22CS092", "22CS093"):
        make_student(roll, section="I")
    iyer = make_faculty("EMP1200")
    batches.assign_mentor(w["head"], w["semester"], master["years"][4], master["cse"], master["sections"]["I"], iyer)
    offering = SectionOffering.objects.get(section__code="I")
    batches.sync_enrollments(offering)
    ids = enrollment_ids(offering, "22CS091", "22CS092")
    batches.create_batch(iyer.user, offering, 1, ids, ids[0])
    return offering


def _review_page(client, user, review, query=""):
    client.force_login(user)
    return client.get(reverse("reviews:detail", args=[review.pk]) + query).content.decode()


def _sessions_page(client, user, review, query=""):
    client.force_login(user)
    return client.get(reverse("reviews:sessions") + f"?review={review.pk}{query}").content.decode()


def _listed(html, name):
    # Sessions page: the full name; Review page: "Section N" under its Year · Branch row, full name for screen readers.
    # Review page: a tile per Section, whose hidden link text starts with the full name.
    return any(
        marker in html
        for marker in (
            f'<div class="fw-medium">{name}</div>',
            f'<span class="visually-hidden">{name}</span>',
            f'<span class="visually-hidden">{name}:',
        )
    )


# ------------------------------------------------------------------- policy


def test_policy_lets_the_head_see_every_section(review_world, other_section):
    w = review_world
    assert can(w["head"], "review.view_section", (w["r1"], other_section))


def test_policy_lets_a_mentor_see_only_their_own_section(review_world, other_section):
    w = review_world
    assert can(w["kumar"], "review.view_section", (w["r1"], w["o"]))
    assert not can(w["kumar"], "review.view_section", (w["r1"], other_section))


def test_policy_lets_a_reviewer_see_sections_where_they_review_a_batch(review_world, other_section):
    w = review_world
    assert can(w["shah"].user, "review.view_section", (w["r1"], w["o"]))
    assert not can(w["shah"].user, "review.view_section", (w["r1"], other_section))


# ------------------------------------------------------------------- Review page


def test_review_page_lists_every_section_for_the_head(client, review_world, other_section):
    html = _review_page(client, review_world["head"], review_world["r1"], "?tab=sections&status=all")
    assert _listed(html, OWN) and _listed(html, OTHER)
    assert "All 2<" in html  # the status chips count every Section
    needs = _review_page(client, review_world["head"], review_world["r1"], "?tab=sections&status=needs")
    # The grid keeps every tile; the ones the filter leaves out are dimmed.
    assert f'is-dim" title="{OWN}:' in needs and f'is-dim" title="{OTHER}:' not in needs


def test_review_page_lists_only_the_mentors_sections(client, review_world, other_section):
    html = _review_page(client, review_world["kumar"], review_world["r1"])
    # A lone Section opens by itself: no tile grid, legend or Close link to choose with.
    assert f'<h3 class="h3 m-0">{OWN}</h3>' in html and f"{OTHER}</span>" not in html
    pane = html.split('id="tab-sections"', 1)[1].split("<script", 1)[0]
    assert "secgrid-tile" not in pane and "secgrid-legend" not in pane and 'ms-auto">Close<' not in pane
    assert 'Sections <span class="badge bg-secondary-lt ms-1">1</span>' in html  # counts cover their Sections only
    assert "blocked" not in html.lower().split('id="tab-sections"')[1]


def test_review_page_lists_only_the_reviewers_sections(client, review_world, other_section):
    html = _review_page(client, review_world["shah"].user, review_world["r1"])
    assert f'<h3 class="h3 m-0">{OWN}</h3>' in html and f"{OTHER}</span>" not in html


def test_review_page_lists_nothing_for_faculty_with_no_sections(client, review_world, other_section, make_faculty):
    outsider = make_faculty("EMP1300", roles=[REVIEWER]).user
    html = _review_page(client, outsider, review_world["r1"])
    assert not _listed(html, OWN) and not _listed(html, OTHER)
    assert "You have no Sections in this review." in html


# ------------------------------------------------------------------- Sessions page


def test_sessions_page_offers_the_head_every_section(client, review_world, other_section):
    html = _sessions_page(client, review_world["head"], review_world["r1"], f"&section={other_section.pk}")
    picker = html.split('<select name="sec"', 1)[1].split("</select>", 1)[0]
    assert "Batches have a session" in html and f'value="{other_section.section_id}"' in picker


def test_sessions_page_keeps_a_mentor_to_their_own_section(client, review_world, other_section):
    w = review_world
    html = _sessions_page(client, w["kumar"], w["r1"], f"&section={other_section.pk}")
    picker = html.split('<select name="sec"', 1)[1].split("</select>", 1)[0]
    assert f'value="{other_section.section_id}"' not in picker  # the other Section is not offered
    assert f'value="{w["o"].section_id}" selected' in picker  # asking for it falls back to their own


# ------------------------------------------------------------------- Reviewers page


def _reviewers_page(client, user, review, query=""):
    client.force_login(user)
    return client.get(reverse("reviews:reviewer_assignment") + f"?review={review.pk}{query}").content.decode()


def test_reviewers_page_offers_the_head_every_section(client, review_world, other_section):
    w = review_world
    html = _reviewers_page(client, w["head"], w["r1"], f"&section={other_section.pk}")
    picker = html.split('<select name="sec"', 1)[1].split("</select>", 1)[0]
    assert f'value="{other_section.section_id}" selected' in picker and f'value="{w["o"].section_id}"' in picker


def test_reviewers_page_keeps_a_mentor_to_their_own_section(client, review_world, other_section):
    w = review_world
    html = _reviewers_page(client, w["kumar"], w["r1"], f"&section={other_section.pk}")
    picker = html.split('<select name="sec"', 1)[1].split("</select>", 1)[0]
    assert f'value="{other_section.section_id}"' not in picker
    assert f'value="{w["o"].section_id}" selected' in picker


def test_scheduled_count_in_the_header_is_the_viewers_own(client, review_world, other_section):
    head = _review_page(client, review_world["head"], review_world["r1"])
    assert "1 of 2 Sections scheduled" in head  # the college: one of two
    mentor = _review_page(client, review_world["kumar"], review_world["r1"])
    assert "Sections scheduled" not in mentor  # their one Section is scheduled: nothing left to count


def test_a_mentors_grid_has_one_grey_for_every_unscheduled_tile():
    from types import SimpleNamespace as NS

    from apps.reviews.sections_tab import _grid

    class Offering(NS):
        def __str__(self):
            return f"Section {self.pk}"

    year, branch = NS(), NS(code="CSE")
    rows = [
        {
            "offering": Offering(pk=i, year=year, branch=branch, section=NS(code=str(i))),
            "state": s,
            "batches": 2,
            "scheduled": 0,
            "assigned": 0,
            "problems": ["No Batch has a session yet."],
        }
        for i, s in enumerate(["ready", "setup", "blocked", "scheduled"], 1)
    ]
    tiles = _grid(rows, rows, None, may_act=False)[0]["branches"][0]["tiles"]
    assert [t["state"] for t in tiles] == ["waiting", "waiting", "waiting", "scheduled"]
    assert tiles[0]["label"] == "Section 1: not scheduled yet"
    assert not any("ready" in t["label"] or "blocked" in t["label"] for t in tiles)
    assert _grid(rows, rows, None, may_act=True)[0]["branches"][0]["tiles"][0]["state"] == "ready"
