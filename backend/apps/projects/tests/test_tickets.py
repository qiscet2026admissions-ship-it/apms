"""Expected behaviour for open tickets T-07, T-12, T-19 (see ../TICKETS.md and ../TICKETS-PLAN.md)."""

import pytest
from django.urls import reverse

from apps.notifications.models import Notification
from apps.projects import problem, services
from conftest import enrollment_ids

PROBLEM = {
    "title": "Smart Street Light Controller",
    "description": "Dims street lights when nobody is around.",
    "objectives": "1. Sensors\n2. Controller\n3. Field test",
    "scope": "Main road of the campus.",
}


@pytest.fixture
def two_batches(section, batch):
    """Kumar mentors Batch 1 (22CS001–003) and Batch 2 (22CS004–006)."""
    from apps.batches import services as batches

    o = section["offering"]
    second = batches.create_batch(
        section["kumar"], o, 2, enrollment_ids(o, "22CS004", "22CS005", "22CS006"), enrollment_ids(o, "22CS004")[0]
    )
    return {**section, "b1": batch, "b2": second}


# -------------------------------------------------- T-07 approve up to a milestone


def test_t07_approve_milestones_up_to(two_batches):
    project = two_batches["b1"].project
    rows = services.milestone_rows(project)  # M1, M2, M3 (final)
    assert services.approve_milestones_up_to(two_batches["kumar"], project, rows[1]) == 2
    assert [r.is_approved for r in services.milestone_rows(project)] == [True, True, False]


def test_t07_approve_up_to_from_the_milestones_tab(client, two_batches):
    project = two_batches["b1"].project
    target = services.milestone_rows(project)[1]
    client.force_login(two_batches["kumar"])
    page = client.post(
        reverse("projects:detail", args=[project.pk]) + "?tab=milestones",
        {"action": "approve_up_to", "progress": target.pk},
        follow=True,
    ).content.decode()
    assert "M1–M2 approved." in page


def test_t07_project_page_links_to_the_mentors_next_batch(client, two_batches):
    client.force_login(two_batches["kumar"])
    html = client.get(reverse("projects:detail", args=[two_batches["b1"].project.pk])).content.decode()
    assert f'href="{reverse("projects:detail", args=[two_batches["b2"].project.pk])}' in html
    assert "Next Batch" in html


# --------------------------------------------- T-12 propose the whole problem


def test_t12_students_propose_the_whole_problem_at_once(two_batches):
    project = two_batches["b1"].project
    leader = two_batches["students"][0].user
    problem.save_draft(two_batches["students"][1].user, project, {"title": PROBLEM["title"]})
    problem.save_draft(leader, project, PROBLEM)
    submission = problem.submit(leader, project)
    assert project.problem_submissions.count() == 1 and submission.text["scope"] == PROBLEM["scope"]
    assert Notification.objects.filter(user=two_batches["kumar"], notification_type="project.proposal").count() == 1
    problem.decide(two_batches["kumar"], project, submission.pk, "approve")
    project.refresh_from_db()
    assert (project.title, project.scope) == (PROBLEM["title"], PROBLEM["scope"])


def test_t12_problem_tab_offers_the_full_form_and_one_decision(client, two_batches):
    project = two_batches["b1"].project
    url = reverse("projects:detail", args=[project.pk]) + "?tab=problem"
    client.force_login(two_batches["students"][0].user)
    html = client.get(url).content.decode()
    for field in PROBLEM:
        assert f'name="{field}"' in html
    page = client.post(url, {"action": "submit_problem", **PROBLEM}, follow=True).content.decode()
    assert "V1 sent to your Mentor." in page
    client.force_login(two_batches["kumar"])
    submission = problem.awaiting(project)
    page = client.post(url, {"action": "approve_problem", "submission": submission.pk}, follow=True).content.decode()
    assert "V1 approved." in page
    project.refresh_from_db()
    assert project.title == PROBLEM["title"]


# ------------------------------------------------- T-19 whole row opens a project


def test_t19_project_rows_are_links(client, two_batches):
    client.force_login(two_batches["kumar"])
    html = client.get(reverse("projects:list")).content.decode()
    for batch in (two_batches["b1"], two_batches["b2"]):
        url = reverse("projects:detail", args=[batch.project.pk])
        assert f'<a href="{url}" data-project-link>Batch {batch.number}</a>' in html


def test_t07_next_batch_link_stays_after_the_project_is_completed(client, two_batches):
    from apps.projects.models import Project

    Project.objects.filter(pk=two_batches["b1"].project.pk).update(status=Project.Status.COMPLETED)
    client.force_login(two_batches["kumar"])
    html = client.get(reverse("projects:detail", args=[two_batches["b1"].project.pk])).content.decode()
    assert "Next Batch" in html
