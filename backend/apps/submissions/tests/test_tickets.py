from django.urls import reverse

from apps.disputes.models import Challenge
from conftest import submit_final


def test_partial_milestones_do_not_disable_approval(client, review_world):
    w = review_world
    submit_final(w, w["b1"])
    client.force_login(w["kumar"])
    page = client.get(reverse("projects:detail", args=[w["b1"].project.pk]) + "?tab=final")
    assert page.context["may_review"] and not page.context["closure_blocker"]


def test_final_tab_shows_open_dispute_and_disables_approval(client, review_world):
    w = review_world
    submit_final(w, w["b1"])
    Challenge.objects.create(review=w["r1"], project=w["b1"].project, reviewer=w["shah"], original_trl=1)
    client.force_login(w["kumar"])
    html = client.get(reverse("projects:detail", args=[w["b1"].project.pk]) + "?tab=final").content.decode()
    assert "Resolve the open Milestone/TRL challenge before closing this project." in html
    assert '<button class="btn btn-success" disabled>' in html
