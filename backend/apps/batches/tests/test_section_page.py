"""The one Section page: Batches under their Mentor on the left, the open Batch on the right, and Requests."""

import datetime
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.batches import services
from apps.core import roles
from apps.dashboard.tests.test_dashboards import run  # noqa: F401  (fixture)
from apps.dashboard.tests.test_remind import _waiting
from apps.projects.models import MilestoneProgress
from apps.projects.tests.test_deliverable_review_fixes import _progress, _requirement
from conftest import enrollment_ids


@pytest.fixture
def page(client, section):
    o = section["offering"]
    ids = enrollment_ids(o, "22CS001", "22CS002", "22CS003", "22CS004")
    services.create_batch(section["kumar"], o, 1, ids[:2], ids[0])
    services.create_batch(section["menon"], o, 2, ids[2:], ids[2])
    url = reverse("batches:board", args=[o.pk])

    def get(user, **params):
        client.force_login(user)
        return client.get(url, params)

    get.section, get.offering, get.url = section, o, url
    return get


def _nav(html):
    return html[html.index('class="batch-nav"') : html.index('class="batch-panes"')]


def _open(html):
    return [p for p, rest in re.findall(r'data-pane-id="([^"]+)"([^>]*)>', html) if "hidden" not in rest]


def _tiles(html):
    """The panels whose tile the list shows."""
    return re.findall(r'<li><a class="batch-nav-link[^>]*data-pane="([^"]+)"', _nav(html))


def test_only_batches_and_requests_are_tabs(page):
    html = page(page.section["kumar"]).content.decode()
    tabs = re.search(r'aria-label="Section views">(.*?)</ul>', html, re.S)[1]
    assert re.findall(r"view=(\w+)", tabs) == ["batches", "requests"]


def test_batches_sit_under_their_mentor_with_the_viewers_own_first(page, head):
    kumar, menon = page.section["kumar"], page.section["menon"]
    project = page.offering.batches.get(number=2).project
    project.title = "Campus helpdesk"
    project.save(update_fields=["title"])
    html = page(menon).content.decode()
    nav = _nav(html)
    assert "Batches <strong>2</strong>" in nav and "Strength <strong>7</strong>" in nav
    assert project.title not in nav and project.title in html
    assert nav.index(menon.full_name) < nav.index("Batch 2</span>") < nav.index(kumar.full_name)
    assert re.findall(r"Serial number </span>(\d+)\.", nav) == ["1", "2"]
    assert nav.index("Serial number </span>1.") < nav.index("Batch 2</span>") < nav.index("Serial number </span>2.")
    nav = _nav(page(head).content.decode())
    assert nav.index(kumar.full_name) < nav.index("Batch 1</span>") < nav.index(menon.full_name)


def test_a_mentor_without_batches_is_listed(page, client):
    services.delete_batch(page.section["menon"], page.offering.batches.get(number=2))
    nav = _nav(page(page.section["kumar"]).content.decode())
    assert page.section["menon"].full_name in nav and nav.count("None assigned") == 1


def test_the_head_reminds_one_mentor_and_sees_who_confirmed(page, client, head):
    o, kumar, menon = page.offering, page.section["kumar"], page.section["menon"]
    services.create_batch(kumar, o, 3, enrollment_ids(o, "22CS005", "22CS006"), enrollment_ids(o, "22CS005")[0])
    services.confirm_formation(kumar, o)
    nav = _nav(page(head).content.decode())
    assert "Confirmed" in nav and "Pending" in nav
    assert f"Remind {menon.full_name}" in nav and f"Remind {kumar.full_name}" not in nav
    assert "Remind" not in _nav(page(kumar).content.decode())
    done = client.post(page.url, {"action": "remind_user", "user": menon.pk}, follow=True)
    client.force_login(head)
    done = client.post(page.url, {"action": "remind_user", "user": menon.pk}, follow=True)
    assert "Reminded 1 Mentor." in done.content.decode()


def test_search_narrows_the_list_and_opens_the_student(page):
    kumar, o = page.section["kumar"], page.offering
    second = o.batches.get(number=2)
    html = page(kumar, student="22cs003").content.decode()
    assert _tiles(html) == [f"batch-{second.pk}"] and _open(html) == [f"batch-{second.pk}"]
    assert html.count("is-found") == 1 and "batch-split is-open" in html
    assert _open(page(kumar, student="22CS005").content.decode()) == ["assign-students"]
    none = page(kumar, student="nobody").content.decode()
    assert _tiles(none) == [] and re.search(r"<p[^>]*data-no-match>No matches", none)
    assert "is-found" not in page(kumar).content.decode()


@pytest.mark.parametrize("view", ["mentors", "students", "nonsense"])
def test_old_views_open_the_merged_page(page, view):
    response = page(page.section["kumar"], view=view, student="22CS001")
    assert response.context["section_view"] == "batches"
    assert _open(response.content.decode()) == [f"batch-{page.offering.batches.get(number=1).pk}"]


def test_each_tab_builds_only_its_own_content(page):
    requests = page(page.section["kumar"], view="requests")
    html = requests.content.decode()
    assert "22CS001" not in html and "batch-split" not in html and "add-dialog" not in html
    batches = page(page.section["kumar"])
    assert "request_page" not in batches.context and 'id="request-view-title"' not in batches.content.decode()


def test_admin_moves_a_student_from_their_row(page, make_user):
    admin = make_user(roles=[roles.ADMIN])
    batch = page.offering.batches.get(number=1)
    html = page(admin).content.decode()
    student = batch.members.first().enrollment.student
    assert f'{reverse("batches:admin_move", args=[batch.pk])}?view=batches&amp;student={student.pk}"' in html
    assert "/correct/move/" not in page(page.section["kumar"]).content.decode()


def test_students_who_cannot_join_a_batch_have_their_own_tile(page):
    student = page.offering.enrollments.get(student__roll_number="22CS006").student
    student.status = "DETAINED"
    student.save()
    html = page(page.section["kumar"]).content.decode()
    assert "not-eligible" in _tiles(html)
    pane = html[html.index('data-pane-id="not-eligible"') :]
    assert "22CS006" in pane[: pane.index("</ul>")]


def test_malformed_students_on_edit_batch_are_refused_not_a_server_error(page, client):
    batch = page.offering.batches.get(number=1)
    client.force_login(page.section["kumar"])
    response = client.post(reverse("batches:edit", args=[batch.pk]), {"number": 1, "members": ["x", ""]}, follow=True)
    assert response.status_code == 200 and "needs at least 2 students" in response.content.decode()


# ------------------------------------------------- the button in the status band


def _action(client, user, batch):
    client.force_login(user)
    html = client.get(reverse("batches:board", args=[batch.offering_id])).content.decode()
    card = html[html.index(f'id="batch-{batch.pk}"') :].split("</article>")[0]
    found = re.search(r'<a class="btn btn-sm batch-state-act" href="([^"]+)"[^>]*>\s*(\w+)', card)
    return (found[2], found[1].replace("&amp;", "&")) if found else None


@pytest.mark.usefixtures("file_root")
def test_waiting_work_gives_the_mentor_review_and_the_head_remind(client, run):  # noqa: F811
    _, submission = _waiting(run)
    batch = run["b1"]
    assert _action(client, run["kumar"], batch) == ("Review", reverse("projects:review", args=[submission.pk]))
    assert _action(client, run["menon"], batch) is None
    label, url = _action(client, run["head"], batch)
    assert label == "Remind" and f"mentor={batch.mentor_assignment.faculty_id}" in url
    preview = client.get(url).content.decode()
    assert run["kumar"].full_name in preview and f"batch={batch.pk}" in preview  # Back returns to this Batch
    assert f">Batch {batch.number}</a>" in preview


@pytest.mark.usefixtures("file_root")
def test_a_mentor_reminds_students_of_overdue_work(client, run, settings):  # noqa: F811
    batch = run["b1"]
    progress = _progress(batch)
    if not progress.definition.requirements.exists():
        _requirement(progress.definition)
    late = timezone.now() - datetime.timedelta(days=1)
    MilestoneProgress.objects.filter(pk=progress.pk).update(effective_deadline=late)
    label, url = _action(client, run["kumar"], batch)
    assert label == "Remind" and f"batch={batch.project.pk}" in url
    assert "Remind Batches" in client.get(url).content.decode()
    assert _action(client, run["head"], batch) is None  # the students' work, so their Mentor reminds them
    settings.APMS_TARGETED_REMINDERS = False
    assert _action(client, run["kumar"], batch) is None
