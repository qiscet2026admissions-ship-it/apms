"""Mentor and Head dashboard plan, phase 1: one shared task list, three rows, Show all."""

import datetime
import re

from django.urls import reverse
from django.utils import timezone

from apps.core import roles, updates
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)


def _task(title, link, **kw):
    return updates._item(title, link, detail=kw.pop("detail", "IV Year · CSE · Section II"), **kw)


def test_five_tasks_from_several_sources_count_once(client, run, monkeypatch):  # noqa: F811
    now = timezone.now()
    items = [
        _task("Review M2: Design", "/milestones/review/7/", key="milestone:1:2", since=now),
        _task("M2: Follow up Design", "/projects/1/?tab=milestones", key="milestone:1:2"),  # same decision
        _task("Final submission to review", "/projects/1/?tab=final"),
        _task("Problem definition to review", "/projects/1/?tab=problem"),  # a second decision for the Batch
        _task("Review 1: submit evaluation", "/evaluations/1/1/mentor/", deadline=now - datetime.timedelta(hours=1)),
        _task("Verify: Hackathon", "/achievements/3/"),
        _task("Verify: Hackathon", "/achievements/3/"),  # listed twice by its source
    ]
    monkeypatch.setattr(updates, "_attention", lambda *a: list(items))
    response = page(client, run["kumar"], roles.MENTOR)
    work = response.context["tasks"]
    assert work["count"] == 5 and len(work["first"]) == 3 and len(work["more"]) == 2
    assert work["first"][0]["text"] == "Review 1: submit evaluation"  # overdue first
    assert [r["text"] for r in work["rows"]].count("Verify: Hackathon") == 1
    html = response.content.decode()
    assert "Show all</summary>" in html and re.search(r'class="dash-task-count[^"]*">5<', html)  # the total shows once
    # Updates reads the same decisions before its own limit.
    feed = updates.feed(run["kumar"], roles.MENTOR)
    assert feed["groups"][0]["count"] == 5


def test_three_tasks_need_no_show_all(client, run, monkeypatch):  # noqa: F811
    items = [_task(f"Task {n}", f"/projects/{n}/") for n in range(3)]
    monkeypatch.setattr(updates, "_attention", lambda *a: list(items))
    html = page(client, run["kumar"], roles.MENTOR).content.decode()
    assert "Show all" not in html
    assert len(re.findall(r'class="[^"]*\btask-row\b[^"]*"', html)) == 3


def test_ranking_blockers_overdue_today_then_the_rest():
    now = timezone.now()
    later = _task("Later", "/a/", deadline=now + datetime.timedelta(days=5))
    blocker = _task("Assign a mentor", "/b/", level="danger")
    overdue = _task("Overdue", "/c/", deadline=now - datetime.timedelta(days=1))
    batch10 = _task("Waiting", "/d/", detail="IV Year · CSE · Section II · Batch 10")
    batch2 = _task("Waiting", "/e/", detail="IV Year · CSE · Section II · Batch 2")
    ranked = sorted(
        [later, batch10, overdue, batch2, blocker],
        key=lambda i: (
            updates.urgency(i, now),
            i["deadline"] or i["since"] or now.replace(year=now.year + 10),
            updates._natural(i["detail"]),
            i["title"],
        ),
    )
    assert [t["title"] for t in ranked][:2] == ["Assign a mentor", "Overdue"]
    assert ranked.index(batch2) < ranked.index(batch10)  # Batch 2 before Batch 10


def test_mentor_without_batches_still_reaches_formation(client, section, semester):
    html = page(client, section["kumar"], roles.MENTOR).content.decode()
    assert f'href="{reverse("batches:board", args=[section["offering"].pk])}"' in html
    assert "Start project hour" not in html  # nothing to record yet


def test_no_running_semester_shows_the_empty_state(client, make_faculty):
    mentor = make_faculty("EMP1300").user
    response = page(client, mentor, roles.MENTOR)
    assert response.context["semester"] is None
    html = response.content.decode()
    assert 'id="my-batches"' not in html and "Start project hour" not in html
    assert f'href="{reverse("projects:list")}"' in html  # the menu still lists the work pages


def test_mentor_header_offers_the_project_hour(client, run):  # noqa: F811
    html = page(client, run["kumar"], roles.MENTOR).content.decode()
    actions = html.split('class="col-12 col-md-auto ms-md-auto d-print-none page-actions', 1)[1].split("</div>", 1)[0]
    assert f'href="{reverse("projects:hours_start")}"' in actions  # in the page header, beside the title
