"""Students and Faculty can be narrowed to people who have never signed in; Faculty shows phone numbers."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import roles

STUDENTS, FACULTY = "academics:student_list", "academics:faculty_list"


@pytest.fixture
def admin(client, make_user):
    client.force_login(make_user("EMP0001", roles=[roles.ADMIN]))
    return client


def _seen(user):
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])


def test_students_who_never_signed_in(admin, master, make_student):
    _seen(make_student("22CS001").user)
    make_student("22CS002")
    make_student("22CS003", status="DETAINED")
    make_student("23CS001", year=3, semester=5)
    url = reverse(STUDENTS) + f"?year={master['years'][4].pk}&status=ACTIVE&signin=never"
    response = admin.get(url)
    assert [s.roll_number for s in response.context["page"]] == ["22CS002"]
    html = response.content.decode()
    assert '<option value="never" selected>Never signed in</option>' in html
    assert "signin=never" in response.context["querystring"]  # kept by the page links


def test_faculty_who_never_signed_in_with_their_phones(admin, make_faculty):
    _seen(make_faculty("EMP1001", phone="9000000001").user)
    make_faculty("EMP1002", phone="9000000002")
    make_faculty("EMP1003", status="INACTIVE")
    response = admin.get(reverse(FACULTY) + "?status=ACTIVE&signin=never")
    assert [f.employee_id for f in response.context["page"]] == ["EMP1002"]
    html = response.content.decode()
    assert '<option value="never" selected>Never signed in</option>' in html
    assert '<a href="tel:9000000002">9000000002</a>' in html
    assert "signin=never" in response.context["querystring"]


def test_a_person_without_a_phone_gets_no_phone_link(admin, make_faculty):
    make_faculty("EMP1002")
    assert "tel:" not in admin.get(reverse(FACULTY)).content.decode()


@pytest.mark.parametrize("value", ["", "always"])
def test_any_other_value_lists_everyone(admin, make_student, make_faculty, value):
    _seen(make_student("22CS001").user)
    make_student("22CS002")
    _seen(make_faculty("EMP1001").user)
    make_faculty("EMP1002")
    students = admin.get(reverse(STUDENTS) + f"?year=&signin={value}").context["page"]
    faculty = admin.get(reverse(FACULTY) + f"?signin={value}").context["page"]
    assert (len(students), len(faculty)) == (2, 2)
