import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.academics.models import Student
from apps.achievements import services
from apps.achievements.models import Achievement

pytestmark = pytest.mark.django_db

DATA = {
    "kind": Achievement.Kind.OTHER,
    "title": "Hackathon",
    "achieved_on": datetime.date(2026, 9, 1),
    "proof_url": "https://x.org/p",
}


def _student(roll="22CS001"):
    return Student.objects.get(roll_number=roll)


def _make(section, batch, title, verified=True, **extra):
    s = _student()
    a = services.submit(s.user, dict(DATA, title=title, **extra), [s], project=batch.project)
    if verified:
        services.verify(section["kumar"], a)
    return a


def _dashboard(client, user):
    client.force_login(user)
    return client.get(reverse("dashboard:home"))


def test_mentor_dashboard_shows_queue_showcase_and_totals(client, section, batch):
    _make(section, batch, "Pending one", verified=False)
    _make(section, batch, "Smart India", kind="COMPETITION", result="WINNER", level="NATIONAL")
    _make(section, batch, "Poster")
    response = _dashboard(client, section["kumar"])
    data = response.context["achievements"]
    body = response.content.decode()
    assert data["to_verify_count"] == 1
    assert [a.title for a in data["to_verify"]] == ["Pending one"]
    assert {a.title for a in data["showcase"]} == {"Smart India", "Poster"}
    assert data["totals"] == {"papers": 0, "patents": 0, "wins": 1, "other": 1}
    assert "Smart India" in body and "Pending one" in body and "All achievements" in body


def test_mentor_dashboard_hides_empty_achievements(client, section, batch):
    body = _dashboard(client, section["kumar"]).content.decode()
    assert '<h2 class="card-title">Achievements</h2>' not in body and "Nothing verified yet." not in body


def test_no_active_year_gives_empty_showcase(section, batch):
    from apps.years.models import AcademicYear

    _make(section, batch, "Poster")
    AcademicYear.objects.update(status=AcademicYear.Status.ARCHIVED)
    qs = Achievement.objects.filter(status=Achievement.Status.VERIFIED)
    assert services.showcase(qs) == []
    assert services.totals(qs) == {"papers": 0, "patents": 0, "wins": 0, "other": 0}


def test_head_dashboard_has_no_achievements_block(client, section, batch, head):
    _make(section, batch, "Poster")
    response = _dashboard(client, head)
    assert "achievements" not in response.context  # the Head neither mentors nor reviews


def test_student_dashboard_lists_own_achievements(client, section, batch):
    _make(section, batch, "Poster")
    other = _student("22CS002")
    theirs = services.submit(other.user, dict(DATA, title="Not mine"), [other], project=batch.project)
    services.verify(section["kumar"], theirs)
    response = _dashboard(client, _student().user)
    body = response.content.decode()
    assert [a.title for a in response.context["achievements"]["showcase"]] == ["Poster"]
    assert "Poster" in body and "Not mine" not in body


def test_dashboard_query_count_does_not_grow_with_achievements(client, section, batch):
    def count():
        client.force_login(section["kumar"])
        with CaptureQueriesContext(connection) as q:
            client.get(reverse("dashboard:home"))
        return len(q)

    for n in range(10):
        _make(section, batch, f"Item {n}")
    count()  # warm caches
    small = count()
    for n in range(20):
        _make(section, batch, f"More {n}")
    assert count() == small


def test_row_keeps_icon_and_title_on_one_line(client, section, batch):
    _make(section, batch, "A very long title " * 10)
    body = _dashboard(client, section["kumar"]).content.decode()
    # The row never wraps: the icon keeps its size and the title block (title, details, phone badges) takes the rest.
    row = body[body.rindex("<a ", 0, body.index("achievement-title")) : body.index("achievement-title")]
    assert "flex-wrap" not in row.split(">")[0] and "flex-shrink-0" in row
    assert 'class="achievement-title flex-fill min-w-0"' in body and "-webkit-line-clamp:2" in body


def test_achievements_follow_the_work_lists_and_the_batch_list(client, section, batch):
    _make(section, batch, "Poster")
    body = _dashboard(client, section["kumar"]).content.decode()
    card = body.index('card-title">Achievements')
    formation = body.index('<h2 class="card-title">Form batches</h2>')
    project = body.index(f'href="/projects/{batch.project.pk}/"')
    assert formation < project < card


def test_verify_from_dashboard_returns_to_dashboard(client, section, batch):
    a = _make(section, batch, "Pending", verified=False)
    html = _dashboard(client, section["kumar"]).content.decode()
    assert ">To verify</div>" in html and "Nothing verified yet." not in html
    url = reverse("achievements:detail", args=[a.pk])
    response = client.post(url, {"action": "verify", "next": "/"})
    assert response.status_code == 302 and response.url == "/"
    a.refresh_from_db()
    assert a.status == Achievement.Status.VERIFIED


def test_unsafe_next_is_ignored(client, section, batch):
    a = _make(section, batch, "Pending", verified=False)
    client.force_login(section["kumar"])
    url = reverse("achievements:detail", args=[a.pk])
    response = client.post(url, {"action": "verify", "next": "https://evil.example/"})
    assert response.url == url


def test_reject_form_carries_next(client, section, batch):
    a = _make(section, batch, "Pending", verified=False)
    client.force_login(section["kumar"])
    body = client.get(reverse("achievements:detail", args=[a.pk]), {"next": "/"}).content.decode()
    assert 'name="next" value="/"' in body
    dash = _dashboard(client, section["kumar"]).content.decode()
    assert "?next=%2F" in dash
