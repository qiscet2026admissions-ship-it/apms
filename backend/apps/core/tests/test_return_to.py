"""A fix opened from the dashboard goes back there once saved; opened from elsewhere, it goes where it always did."""

import re

import pytest
from django.urls import reverse

from apps.core import roles
from apps.core.tests.test_backup import backup_dir  # noqa: F401

ELSEWHERE = "https://example.com/"


@pytest.fixture
def world(client, make_user, make_student, make_faculty, backup_dir, file_root):  # noqa: F811
    client.force_login(make_user("EMP0001", roles=[roles.ADMIN]))
    return {"student": make_student("22CS001"), "faculty": make_faculty("EMP1088")}


def _page(world, name):
    """(address, form data, where saving goes without `next`)"""
    student, faculty = world["student"], world["faculty"]
    placement = {"year": student.current_year_id, "semester_no": 1, "section": student.current_section_id}
    return {
        "student edit": (
            reverse("academics:student_edit", args=[student.pk]),
            {"full_name": "Tejas N", **placement},
            reverse("academics:student_list"),
        ),
        "student status": (
            reverse("academics:student_status", args=[student.pk]),
            {"status": "DETAINED"},
            reverse("academics:student_list"),
        ),
        "faculty edit": (
            reverse("academics:faculty_edit", args=[faculty.pk]),
            {"full_name": "Dr. A. Kumar", "department": faculty.department_id, "mentor": "on"},
            reverse("academics:faculty_list"),
        ),
        "faculty status": (
            reverse("academics:faculty_status", args=[faculty.pk]),
            {"status": "INACTIVE"},
            reverse("academics:faculty_list"),
        ),
        "password": (
            reverse("accounts:reset_password", args=[student.user_id]),
            {"new_password": "Fresh-Start-2026"},
            reverse("accounts:user_list"),
        ),
        "backup": (reverse("core:backups"), {}, reverse("core:backups")),
    }[name]


PAGES = ["student edit", "student status", "faculty edit", "faculty status", "password", "backup"]


@pytest.mark.parametrize("name", PAGES)
def test_saving_returns_to_next(client, world, name):
    url, data, _ = _page(world, name)
    assert client.post(url + "?next=/", data).url == "/"


@pytest.mark.parametrize("name", PAGES)
@pytest.mark.parametrize("query", ["", f"?next={ELSEWHERE}"])
def test_without_a_next_on_this_site_saving_goes_where_it_did(client, world, name, query):
    url, data, today = _page(world, name)
    assert client.post(url + query, data).url == today


def test_cancel_on_reset_password_goes_back_too(client, world):
    url = reverse("accounts:reset_password", args=[world["student"].user_id])
    assert '<a href="/" class="btn">Cancel</a>' in client.get(url + "?next=/").content.decode()
    assert f'<a href="{reverse("accounts:user_list")}" class="btn">Cancel</a>' in client.get(url).content.decode()


def _correct_roll(client, url):
    preview = client.post(url, {"roll_number": "22CS009", "reason": "Typed wrongly"}).content.decode()
    token = re.search(r'name="token" value="([0-9a-f]+)"', preview).group(1)
    return client.post(url, {"roll_number": "22CS009", "reason": "Typed wrongly", "token": token, "step": "apply"})


def test_a_correction_keeps_next_through_its_three_pages(client, world):
    index = reverse("academics:student_correct", args=[world["student"].pk])
    roll = reverse("academics:student_roll", args=[world["student"].pk])
    html = client.get(index + "?next=/").content.decode()
    assert f'href="{roll}?next=%2F"' in html and '<a href="/">Back</a>' in html
    form = client.get(roll + "?next=/").content.decode()
    assert f'<a href="{index}?next=%2F" class="btn btn-sm">Cancel</a>' in form
    assert _correct_roll(client, roll + "?next=/").url == "/"


@pytest.mark.parametrize("query", ["", f"?next={ELSEWHERE}"])
def test_a_correction_without_next_returns_to_the_person(client, world, query):
    index = reverse("academics:student_correct", args=[world["student"].pk])
    html = client.get(index + query).content.decode()
    assert f'<a href="{reverse("academics:student_list")}">Students</a>' in html and "example.com" not in html
    roll = reverse("academics:student_roll", args=[world["student"].pk])
    assert _correct_roll(client, roll + query).url == index


def test_reminding_mentors_returns_to_next(client, section, make_user):
    client.force_login(make_user("EMP0001", roles=[roles.ADMIN]))
    batches = reverse("batches:formation") + "?focus=pending&open=0"
    assert client.post(batches, {"action": "remind", "next": "/"}).url == "/"
    assert client.post(batches, {"action": "remind"}).url == batches
    assert client.post(batches, {"action": "remind", "next": ELSEWHERE}).url == batches
