"""The Batches behind a number on the dashboard: who may open them, what each row offers, filters and pages."""
# ruff: noqa: F811 (fixtures shared through admin_fixtures.py)

import re

import pytest
from django.urls import reverse

from apps.academics.models import Student
from apps.accounts.models import User
from apps.batches.models import Batch
from apps.core import roles
from apps.dashboard import stuck, views
from apps.dashboard.services import active_semester
from apps.dashboard.tests.admin_fixtures import (  # noqa: F401
    admin,
    backup,
    full,
    make_batch,
    send_title,
    signed_in,
)
from apps.projects.models import ProblemSubmission, Project

LISTS = "/dashboard/batches/"


@pytest.fixture
def browse(client, admin):
    """browse(state="leader", ...) opens the list as Admin; returns the response."""
    client.force_login(admin)

    def _open(**params):
        response = client.get(LISTS, params)
        assert response.status_code == 200
        return response

    return _open


def _numbers(response):
    return [row.batch.number for row in response.context["rows"]]


def _student(roll):
    return Student.objects.select_related("user").get(roll_number=roll)


@pytest.mark.parametrize(
    ("role", "status"),
    [(roles.ADMIN, 200), (roles.HEAD, 200), (roles.MENTOR, 404), (roles.REVIEWER, 404), (roles.STUDENT, 404)],
)
def test_admin_and_the_head_open_the_lists(client, make_user, semester, role, status):
    client.force_login(make_user("WHO1", roles=[role]))
    for state in ("all", "awaiting", "leader", "title", "unformed", "late_marks"):
        assert client.get(LISTS, {"state": state}).status_code == status


def test_a_batch_whose_leader_never_signed_in_cannot_send_its_title(browse, full):
    response = browse(state="leader")
    assert _numbers(response) == [1, 2] and response.context["count"] == 2
    assert response.context["title"] == "Batches that cannot send a project title"
    signed_in(_student("22CS001").user)
    assert _numbers(browse(state="leader")) == [2]


def test_who_is_not_on_the_list(full):
    first, second = Batch.objects.order_by("number")

    def listed():
        return [batch.number for batch in stuck.leader_blocked(active_semester())]

    Project.objects.filter(pk=first.project.pk).update(title="Smart parking")
    assert listed() == [2]
    waiting = send_title(second)  # sent before the Batch got a Leader who never signed in
    assert listed() == []
    waiting.state = "WITHDRAWN"
    waiting.save(update_fields=["state"])
    assert listed() == [2]
    Project.objects.filter(pk=second.project.pk).update(status="COMPLETED")
    assert listed() == []


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (lambda b: Student.objects.filter(pk=b.leader_id).update(status="DETAINED"), "is Detained"),
        (lambda b: User.objects.filter(student=b.leader_id).update(is_active=False), "account is switched off"),
        (lambda b: Batch.objects.filter(pk=b.pk).update(leader=None), "No Leader"),
    ],
)
def test_a_leader_who_can_no_longer_act_counts_too(browse, full, change, words):
    signed_in(*User.objects.filter(student__isnull=False))
    batch = Batch.objects.get(number=1)
    assert _numbers(browse(state="leader")) == []
    change(batch)
    response = browse(state="leader")
    assert _numbers(response) == [1] and words in response.content.decode()


def test_the_row_offers_every_way_out(browse, full):
    leader, other = _student("22CS004"), _student("22CS005")
    User.objects.filter(pk=leader.user_id).update(phone="90000 00004")
    signed_in(other.user)
    response = browse(state="leader")
    assert _numbers(response) == [2, 1]  # the Batch Admin can free at once comes first
    html = re.sub(r"\s+", " ", response.content.decode())
    row = html[html.index("22CS004") : html.index("22CS001")]
    assert f"22CS004 {leader.user.full_name}" in row and '<a href="tel:9000000004"' in row
    back = "next=/dashboard/batches/%3Fstate%3Dleader"
    assert f'{reverse("accounts:reset_password", args=[leader.user_id])}?{back}"' in row
    change = reverse("batches:admin_leader", args=[Batch.objects.get(number=2).pk])
    assert f'{change}?student={other.pk}&amp;{back}"' in row and f"Make {other.user.full_name} Leader" in row
    assert "Another member has signed in" in html and "Nobody in the Batch has signed in" in html


def test_the_head_is_not_offered_what_only_admin_may_do(client, head, full):
    client.force_login(head)
    signed_in(_student("22CS005").user)
    html = client.get(LISTS, {"state": "leader"}).content.decode()
    assert "22CS004" in html and "Reset password" not in html and "correct/leader" not in html


def test_changing_the_leader_returns_to_the_list(client, browse, full):
    batch, other = Batch.objects.get(number=2), _student("22CS005")
    signed_in(other.user)
    browse(state="leader")
    url = reverse("batches:admin_leader", args=[batch.pk]) + f"?student={other.pk}&next={LISTS}%3Fstate%3Dleader"
    page = client.get(url)
    assert f'href="{LISTS}?state=leader"' in page.content.decode()
    member = batch.members.get(enrollment__student=other)
    data = {"leader": member.enrollment_id, "reason": "The Leader never signed in"}
    token = client.post(url, data).context["preview"]["token"]
    response = client.post(url, {**data, "step": "apply", "token": token})
    batch.refresh_from_db()
    assert batch.leader == other and response.url == f"{LISTS}?state=leader"


def test_titles_waiting_for_a_mentor(browse, full):
    first, second = Batch.objects.order_by("number")
    send_title(first, days=2)
    send_title(second, days=8)
    response = browse(state="title")
    assert [(row.batch.number, row.wait_days) for row in response.context["rows"]] == [(2, 8), (1, 2)]
    assert response.context["count"] == 2 == len(stuck.titles_waiting(active_semester()))
    assert "8 days" in response.content.decode()
    ProblemSubmission.objects.filter(project=second.project).update(state="RETURNED")
    assert _numbers(browse(state="title")) == [1]


def test_year_branch_and_mentor_narrow_every_list(browse, full, master):
    year, cse, ece = master["years"][4], master["cse"], master["ece"]
    for state in ("leader", "all"):
        assert len(_numbers(browse(state=state, year=year.pk, branch=cse.pk))) == 2
        assert _numbers(browse(state=state, branch=ece.pk)) == []
        assert _numbers(browse(state=state, year=master["years"][3].pk)) == []
        assert _numbers(browse(state=state, mentor=full["menon"].faculty.pk)) == [2]
    html = browse(state="leader", branch=cse.pk).content.decode()
    assert f'<option value="{cse.pk}" selected>CSE</option>' in html


def test_a_prime_section_has_its_own_choice(browse, full, master):
    Batch.objects.get(number=1).offering.__class__.objects.update(branch=None)
    assert len(_numbers(browse(state="all", branch="0"))) == 2
    assert _numbers(browse(state="all", branch=master["cse"].pk)) == []


@pytest.mark.parametrize("state", ["leader", "all"])
def test_long_lists_have_pages_and_the_heading_counts_them_all(browse, full, monkeypatch, state):
    monkeypatch.setattr(views, "BATCHES_PER_PAGE", 1)
    response = browse(state=state)
    assert _numbers(response) == [1] and response.context["count"] == 2
    assert _numbers(browse(state=state, page=2)) == [2]
    assert f"?state={state}&page=2" in response.content.decode()
