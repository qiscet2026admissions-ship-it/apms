"""Expected behaviour for open ticket T-03 (see ../TICKETS.md and ../TICKETS-PLAN.md)."""

import re

from django.urls import reverse

from apps.submissions import services as submissions
from conftest import submit_final


def test_t03_approval_problems_list_the_pending_milestones(review_world):
    w = review_world
    submit_final(w, w["b1"])  # nothing approved yet: M1 and M2 pending, M3 is the final milestone
    assert submissions.approval_problems(w["b1"].project) == ["Approve M1–M2 first."]


def test_t03_nothing_blocks_once_milestones_are_approved(review_world):
    """Guard for the T-03 fix: approving still works when nothing is pending."""
    from apps.projects import services as projects

    w = review_world
    submit_final(w, w["b1"])
    for row in projects.milestone_rows(w["b1"].project)[:-1]:
        projects.approve_milestone(w["kumar"], row)
    submissions.approve(w["kumar"], w["b1"].project)
    w["b1"].project.refresh_from_db()
    assert w["b1"].project.is_completed


def test_t03_final_tab_shows_the_blocker_before_the_click(client, review_world):
    w = review_world
    submit_final(w, w["b1"])
    client.force_login(w["kumar"])
    html = client.get(reverse("projects:detail", args=[w["b1"].project.pk]) + "?tab=final").content.decode()
    assert "Approve M1–M2 first" in html
    assert "?tab=milestones" in html
    approve = re.search(r'value="approve"><button[^>]*>', html).group(0)
    assert "disabled" in approve
