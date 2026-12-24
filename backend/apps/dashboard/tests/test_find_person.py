"""Find a person on the Admin dashboard: who they are, where they belong, and the pages that fix their record."""

import datetime
import re

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Section, Student
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.core import roles
from apps.dashboard import people
from apps.dashboard.tests.hod_fixtures import cse_hod  # noqa: F401
from conftest import enrollment_ids

URL = "/dashboard/find-person/"
NOON = timezone.make_aware(datetime.datetime(2026, 12, 23, 12, 0))


@pytest.fixture
def admin(client, make_user):
    client.force_login(make_user("EMP0001", roles=[roles.ADMIN], full_name="Admin Office"))
    return client


def _named(user, name, seen=None):
    user.full_name, user.last_login = name, seen
    user.save(update_fields=["full_name", "last_login"])
    return user


def _found(query, semester=None, **kwargs):
    return [row["login_id"] for row in people.find(query, semester, now=NOON, **kwargs)[0]]


def _one(query, semester=None):
    (row,) = people.find(query, semester, now=NOON)[0]
    return row


def test_found_by_name_roll_number_and_employee_id(section):
    _named(section["kumar"], "Dr. A. Kumar")
    assert _found("kumar") == ["EMP1088"] == _found("emp1088")
    assert _found("22CS003") == ["22CS003"]


def test_the_exact_id_comes_first_then_words_that_begin_with_the_search(db, make_user):
    make_user("22CS1", full_name="Meena R")
    make_user("22CS10", full_name="Anita R")
    make_user("U1", full_name="Ravi 22cs1x")
    assert _found("22cs1") == ["22CS1", "22CS10", "U1"]
    make_user("U2", full_name="Chatejan P")
    make_user("U3", full_name="Dr. Tejeswar Rao")
    make_user("U4", full_name="Tejas N")
    assert _found("tej") == ["U3", "U4", "U2"]


def test_five_at_most_and_a_link_to_the_rest(admin, make_user):
    for n in range(7):
        make_user(f"U9{n}", full_name=f"Ravi {n}")
    html = admin.get(URL, {"q": "ravi"}).content.decode()
    assert html.count("<li>") == 5 and 'data-status="7 people found"' in html
    link = re.search(r'href="([^"]+)">See all 7 in All Users', html).group(1).replace("&amp;", "&")
    assert admin.get(link).context["page"].paginator.count == 7


def test_only_the_people_shown_are_read(make_user):
    for n in range(7):
        make_user(f"U{n}", full_name=f"Ravi {n}")
    with CaptureQueriesContext(connection) as queries:
        people.find("ravi", None, now=NOON)
    assert "LIMIT 5" in next(q["sql"] for q in queries if "ORDER BY CASE" in q["sql"])


def test_five_people_are_all_shown_without_a_link(admin, make_user):
    for n in range(5):
        make_user(f"U9{n}", full_name=f"Ravi {n}")
    html = admin.get(URL, {"q": "ravi"}).content.decode()
    assert html.count("<li>") == 5 and "All Users" not in html


def test_a_student_shows_the_section_and_links_the_batch(admin, section, batch):
    row = _one("22CS002", section["offering"].semester)
    assert row["place"] == "IV Year · CSE · Section II" and row["batch"]["number"] == 1 and not row["no_batch"]
    page = admin.get(row["batch"]["url"])
    assert page.status_code == 200 and "22CS002" in page.content.decode()


def test_a_batch_left_behind_in_the_old_section_says_where_it_is(admin, master, section, batch, make_user):
    """Edit changes the Section; the Batch place stays in the old one until someone moves the student."""
    student = section["students"][1]
    for change in ({"current_section": master["sections"]["I"]}, {"current_year": master["years"][3]}):
        Student.objects.filter(pk=student.pk).update(**change)
        html = admin.get(URL, {"q": "22CS002"}).content.decode()
        assert ">Batch 1</a> of IV Year · CSE · Section II" in html
    assert " of IV Year" not in admin.get(URL, {"q": "22CS001"}).content.decode()


def test_a_prime_section_takes_students_of_every_branch(admin, master, section, head, make_student, make_faculty):
    prime = Section.objects.get(code="PI")
    students = [make_student(f"22EC00{n}", branch="ece") for n in range(2)]
    Student.objects.filter(pk__in=[s.pk for s in students]).update(current_section=prime)
    semester, mentor = section["offering"].semester, make_faculty("EMP1200")
    batches.assign_mentor(head, semester, master["years"][4], None, prime, mentor)
    offering = SectionOffering.objects.get(section=prime)
    batches.sync_enrollments(offering)
    ids = enrollment_ids(offering, "22EC000", "22EC001")
    batches.create_batch(mentor.user, offering, 1, ids, ids[0])
    html = admin.get(URL, {"q": "22EC000"}).content.decode()
    assert "IV Year · ECE · Section Prime I · " in html and ">Batch 1</a></small>" in html


def test_a_student_without_a_batch_says_so_only_where_one_is_needed(master, section, make_student):
    semester = section["offering"].semester
    assert _one("22CS005", semester)["no_batch"]
    assert not _one("22CS090", semester)["no_batch"]  # Detained: needs none
    assert not _one("22CS005", None)["no_batch"]  # between semesters nobody has one
    make_student("25CS001", year=1, semester=1)
    master["years"][1].project_required = False
    master["years"][1].save(update_fields=["project_required"])
    assert not _one("25CS001", semester)["no_batch"]


def test_a_mentor_shows_how_many_sections(master, section, make_faculty, make_user, head):
    semester = section["offering"].semester
    other = (semester, master["years"][4], master["cse"], master["sections"]["I"])
    batches.assign_mentor(head, *other, section["kumar"].faculty)
    make_faculty("EMP1200")
    make_faculty("EMP1300", roles=[roles.REVIEWER])
    make_faculty("EMP1400", roles=[])
    place = lambda login, when=semester: _one(login, when)["place"]  # noqa: E731
    assert place("EMP1088") == "Mentor in 2 Sections" and place("EMP1090") == "Mentor in 1 Section"
    assert place("EMP1200") == "Mentor, no Section" and place("EMP1088", None) == "Mentor"
    assert place("EMP1300") == "Reviewer" and place("EMP1400") == "No role"
    assert place(head.login_id) == "Head of Projects"


def test_the_status_shows_only_when_it_is_not_active(section, make_faculty, make_user):
    make_faculty("EMP1200", status="INACTIVE")
    make_user("STAFF1", is_active=False)
    assert _one("22CS001")["status"] == "" and _one("22CS090")["status"] == "Detained"
    assert _one("EMP1200")["status"] == "Inactive" and _one("STAFF1")["status"] == "Inactive"


@pytest.mark.parametrize(
    ("seen", "text"),
    [
        (None, "Never signed in"),
        (datetime.datetime(2026, 12, 23, 0, 5), "Signed in today"),
        (datetime.datetime(2026, 12, 21, 23, 0), "Signed in 21 Dec"),
        (datetime.datetime(2025, 12, 23, 9, 0), "Signed in 23 Dec 2025"),
    ],
)
def test_when_they_last_signed_in(make_user, seen, text):
    _named(make_user("U7"), "Ravi", seen and timezone.make_aware(seen))
    assert _one("ravi")["signed_in"] == text


def test_each_fix_opens_for_that_person_and_returns_here(admin, section):
    student, faculty = section["students"][0], section["kumar"].faculty
    labels = ["Reset password", "Edit", "Change status", "Correct record"]
    pages = ("edit", "status", "correct")
    for query, record, kind in (("22CS001", student, "student"), ("EMP1088", faculty, "faculty")):
        actions = _one(query)["actions"]
        assert [a["label"] for a in actions] == labels
        assert [a["url"] for a in actions] == [
            reverse("accounts:reset_password", args=[record.user_id]) + "?next=%2F",
            *(reverse(f"academics:{kind}_{page}", args=[record.pk]) + "?next=%2F" for page in pages),
        ]
        assert all(admin.get(a["url"]).status_code == 200 for a in actions)


def test_an_account_without_a_record_offers_only_a_new_password(cse_hod):  # noqa: F811
    row = people.find("HOD_CSE", None)[0][0]  # ahead of ADM_HOD_CSE, which also contains it
    assert row["login_id"] == "HOD_CSE"
    assert row["place"] == "Head of Department" and not row["batch"] and not row["no_batch"]
    assert [a["label"] for a in row["actions"]] == ["Reset password"]


@pytest.mark.parametrize("query", ["R&D 100%", "<b>x</b>", 'a"b'])
def test_what_is_typed_stays_text(admin, make_user, query):
    for n in range(6):
        make_user(f"U9{n}", full_name=f"{query} {n}")
    html = admin.get(URL, {"q": query}).content.decode()
    assert "<b>x</b>" not in html
    link = re.search(r'href="([^"]+)">See all 6', html).group(1).replace("&amp;", "&")
    page = admin.get(link)
    assert page.context["query"] == query and page.context["page"].paginator.count == 6


def test_a_percent_sign_is_not_a_wildcard(make_user):
    make_user("U1", full_name="Ravi")
    assert people.find("%%", None) == ([], 0)


@pytest.mark.parametrize("query", ["", " ", "r", " r "])
def test_fewer_than_two_characters_finds_nobody(make_user, query):
    make_user("U1", full_name="Ravi r")
    assert people.find(query, None) == ([], 0)


def test_no_one_found(admin):
    html = admin.get(URL, {"q": "zzz"}).content.decode()
    assert 'data-status="No one found."' in html and "<li>" not in html


@pytest.mark.parametrize("role", [roles.HEAD, roles.MENTOR, roles.STUDENT])
def test_only_admin_may_search(client, make_user, role):
    client.force_login(make_user(roles=[role]))
    assert client.get(URL, {"q": "ravi"}).status_code == 403


def test_five_people_cost_no_more_queries_than_one(section, batch, head):
    semester = section["offering"].semester
    for n, user in enumerate([*(s.user for s in section["students"][:3]), section["kumar"], section["menon"]]):
        _named(user, f"Ravi {n}")

    def cost(query):
        with CaptureQueriesContext(connection) as queries:
            rows, _ = people.find(query, semester)
        return len(rows), len(queries)

    (one, few), (five, many) = cost("ravi 0"), cost("ravi")
    assert (one, five) == (1, 5) and many <= few + 1  # the Mentors' Sections, asked for once
