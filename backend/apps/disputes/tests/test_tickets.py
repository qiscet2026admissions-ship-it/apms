"""Expected behaviour for open tickets T-10 and T-17 (see ../TICKETS.md and ../TICKETS-PLAN.md)."""

import datetime
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.disputes import services
from apps.projects.models import Project


@pytest.fixture
def challenge(review_world):
    w = review_world
    first = w["semester"].milestones.order_by("sequence_no").first()
    return services.raise_challenge(w["shah"].user, w["r1"], w["b1"].project, first, 3)


# ---------------------------------------------------- T-10 finding "raise an issue"


def test_t10_project_page_offers_the_reviewer_a_challenge(client, review_world):
    """Already in place: a note with a link to raise the challenge."""
    w = review_world
    client.force_login(w["shah"].user)
    html = client.get(reverse("projects:detail", args=[w["b1"].project.pk])).content.decode()
    assert reverse("disputes:raise", args=[w["b1"].project.pk]) in html


def test_t10_challenge_button_says_what_it_does(client, review_world):
    w = review_world
    client.force_login(w["shah"].user)
    html = client.get(reverse("projects:detail", args=[w["b1"].project.pk])).content.decode()
    link = re.search(rf'<a href="{reverse("disputes:raise", args=[w["b1"].project.pk])}"[^>]*>(.*?)</a>', html).group(1)
    assert "Challenge Milestone / TRL" in link


def test_t10_empty_issues_page_says_where_to_raise(client, review_world):
    client.force_login(review_world["shah"].user)
    html = client.get(reverse("disputes:list")).content.decode()
    assert "Challenge Milestone / TRL" in html


# --------------------------------------------------------- T-17 wording


def test_t17_issue_page_says_resolve_by(client, review_world, challenge):
    client.force_login(review_world["head"])
    url = reverse("disputes:detail", args=[challenge.pk])
    html = client.get(url).content.decode()
    assert "Resolve by" in html and "Resolution deadline" not in html
    date = (timezone.localdate() + datetime.timedelta(days=3)).isoformat()
    page = client.post(url, {"action": "deadline", "date": date}, follow=True).content.decode()
    assert "Resolve-by date saved." in page


def test_t17_no_issue_note_on_a_completed_project(review_world, challenge):
    w = review_world
    services.accept(w["kumar"], challenge)
    Project.objects.filter(pk=w["b1"].project.pk).update(status=Project.Status.COMPLETED)
    project = Project.objects.get(pk=w["b1"].project.pk)
    assert services.project_note(w["kumar"], project) is None
