"""The blocks below the task lists on Admin's dashboard: each figure true to the records and to the list it opens."""
# ruff: noqa: F811 (fixtures shared through admin_fixtures.py)

import datetime
import re

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Student
from apps.accounts.models import User
from apps.batches import services, workspace
from apps.dashboard import admin_home, college, overview, stuck, viz
from apps.dashboard.services import active_semester
from apps.dashboard.tests.admin_fixtures import (  # noqa: F401
    admin,
    backup,
    deadline,
    full,
    make_batch,
    send_title,
    signed_in,
)
from apps.dashboard.tests.hod_fixtures import appoint, remove_branches
from apps.files.models import FileRecord


@pytest.fixture
def ctx(client, admin):
    """ctx() opens the dashboard as Admin and returns what the page was given."""
    client.force_login(admin)
    return lambda: client.get("/").context


def _offerings(admin):
    return workspace.offerings_for(admin)[0]


# ------------------------------------------------------------------ who holds each post


def _posts(admin, now=None):
    return {row["post"]: row for row in college.offices(_offerings(admin), now or timezone.now())}


def _people(row):
    return [(p["name"], p["note"], p["phone"], p["seen"]) for p in row["people"]]


def test_an_hod_is_shown_once_with_branches_phone_and_last_sign_in(admin, master, make_user, make_faculty):
    hod = appoint(make_user, make_faculty, [master["ece"], master["cse"]], "HOD_1", "EMP6001", "Dr. Two Branches")
    User.objects.filter(pk=hod.hod_appointment.faculty.user_id).update(phone="98480 12345", last_login=timezone.now())
    row = _posts(admin)["HoD"]
    # The phone is the person's own; the sign-in is that of the HoD login, not of the teaching account.
    assert _people(row) == [("Dr. Two Branches", "CSE, ECE", "98480 12345", "Never signed in")]
    assert row["people"][0]["url"] == reverse("accounts:hod_edit", args=[hod.hod_appointment.pk])
    assert row["vacant"] == []
    signed_in(hod)
    assert _posts(admin)["HoD"]["people"][0]["seen"] == "Signed in today"


def test_a_branch_without_an_hod_opens_the_appointment_for_it(client, admin, master, make_user, make_faculty):
    hod = appoint(make_user, make_faculty, [master["cse"]], "HOD_1", "EMP6001", "Dr. CSE")
    (branch,) = _posts(admin)["HoD"]["vacant"]
    assert (branch["code"], branch["url"]) == ("ECE", f"{reverse('accounts:hod_appoint')}?branch={master['ece'].pk}")
    client.force_login(admin)
    assert client.get(branch["url"]).context["form"].initial["branches"] == [master["ece"].pk]
    remove_branches(hod)  # an HoD who has handed over every branch holds the post no longer
    row = _posts(admin)["HoD"]
    assert row["people"] == [] and [b["code"] for b in row["vacant"]] == ["CSE", "ECE"]


def test_the_head_and_the_coordinators(admin, section, head):
    User.objects.filter(pk=head.pk).update(phone="9000000001", last_login=timezone.now() - datetime.timedelta(days=400))
    services.assign_coordinator(head, section["kumar"].faculty, section["offering"].year)
    services.assign_coordinator(head, section["menon"].faculty, section["offering"].year)
    posts = _posts(admin)
    assert list(posts) == ["Head of Projects", "HoD", "IV Year coordinator"]
    ((name, note, phone, seen),) = _people(posts["Head of Projects"])
    assert (name, note, phone) == (head.full_name, "", "9000000001") and seen.startswith("Signed in ")
    years = posts["IV Year coordinator"]
    assert [p["name"] for p in years["people"]] == [section["kumar"].full_name, section["menon"].full_name]
    assert years["url"] == f"{reverse('batches:coordinators')}#year-{section['offering'].year_id}"


def test_a_coordinator_who_has_left_is_not_shown_and_the_year_waits_for_another(admin, section, head, make_faculty):
    gone = make_faculty("EMP1200")
    services.assign_coordinator(head, gone, section["offering"].year)

    def waiting():
        rows = admin_home.attention(admin, section["offering"].semester, _offerings(admin))
        return [row["key"] for row in rows]

    assert "coordinator" not in waiting()
    type(gone).objects.filter(pk=gone.pk).update(status="INACTIVE")
    assert _posts(admin)["IV Year coordinator"]["people"] == []
    assert "coordinator" in waiting()


# ------------------------------------------------------------------ missing from records


def test_what_records_lack_and_the_lists_that_show_them(client, admin, make_student, make_faculty):
    done, bare = make_student("22CS001"), make_student("22CS002")
    make_student("22CS003", status="DETAINED")
    photo = FileRecord.objects.create(
        area="profile-photos",
        original_file_name="a.jpg",
        stored_file_name="a",
        file_size_bytes=1,
        uploaded_by=done.user,
    )
    Student.objects.filter(pk=done.pk).update(photo=photo)
    Student.objects.filter(pk=bare.pk).update(current_section=None)
    make_faculty("EMP1001", phone="9000000001")
    User.objects.filter(pk=done.user_id).update(phone="9000000002")
    rows = college.missing()
    assert [(row["what"], *(cell and cell["n"] for cell in row["cells"])) for row in rows] == [
        ("Phone number", 1, 0),
        ("Email address", 2, 1),
        ("Photo", 1, None),
        ("Year or Section", 1, None),
    ]
    client.force_login(admin)
    for row in rows:
        for cell in row["cells"]:
            if cell and cell["n"]:
                assert client.get(cell["url"]).context["page"].paginator.count == cell["n"], row["what"]
            elif cell:
                assert cell["url"] == ""


def test_what_no_record_lacks_is_left_out(admin, make_faculty):
    assert college.missing() == []
    make_faculty("EMP1001", phone="9000000001")
    assert [row["what"] for row in college.missing()] == ["Email address"]


# ------------------------------------------------------------------ Mentors


def _mentors(admin, now=None):
    now, semester = now or timezone.now(), active_semester()
    states = overview.batch_states(semester, now)
    return college.mentors(semester, _offerings(admin), states, stuck.on_mentors(semester, states, now), now)


def test_a_mentor_s_numbers_open_the_same_numbers(client, admin, full):
    send_title(full["offering"].batches.get(number=1), days=3)
    kumar = _mentors(admin)[0]
    assert (kumar["name"], kumar["sections"], kumar["batches"]["n"]) == (full["kumar"].full_name, 1, 1)
    assert [(w["n"], w["text"]) for w in kumar["waiting"]] == [(1, "decision"), (1, "title")]
    client.force_login(admin)
    for cell in (kumar["batches"], *kumar["waiting"]):
        listed = client.get(cell["url"]).context
        assert listed["count"] == cell["n"] and listed["mentor"] == full["kumar"].faculty.pk
    assert client.get(kumar["replace"]).context["shown"] == kumar["sections"]


def test_who_never_signed_in_comes_first_then_who_keeps_others_waiting_longest(
    admin, master, head, section, make_student, make_faculty
):
    """Four Mentors of one Section, each with a Batch, and one without any work."""
    offering, day = section["offering"], datetime.timedelta(days=1)
    where = (offering.semester, offering.year, offering.branch, offering.section)
    for n in range(7, 11):
        make_student(f"22CS0{n:02d}")
    services.sync_enrollments(offering)
    late, idle = (make_faculty(f"EMP12{n}", full_name=name) for n, name in enumerate(("Late", "Idle")))
    never = make_faculty("EMP1209", full_name="Never")
    for person in (late, idle, never):
        services.assign_mentor(head, *where, person)
    ids = list(offering.enrollments.order_by("student__roll_number").values_list("pk", flat=True))
    kumar, menon = section["kumar"], section["menon"]
    for number, (user, waited) in enumerate(((kumar, 2), (menon, 2), (late.user, 9), (never.user, 1)), 1):
        pair = ids[2 * number - 2 : 2 * number]
        deadline(services.create_batch(user, offering, number, pair, pair[0]), days=waited)
    send_title(offering.batches.get(number=2), days=1)  # Menon also has a title to decide
    signed_in(kumar, menon, late.user, idle.user)
    rows = _mentors(admin, timezone.now())
    assert [row["name"] for row in rows] == ["Never", "Late", menon.full_name, kumar.full_name, "Idle"]
    assert [row["never"] for row in rows] == [True, False, False, False, False]
    assert rows[1]["since"] == f"since {viz.day(timezone.now() - 9 * day)}"
    assert rows[4]["waiting"] == [] and rows[4]["since"] == ""
    assert [bool(row["remind"]) for row in rows] == [False, True, True, True, False]  # "Never" would not see it


def test_a_mentor_can_be_reminded_alone_from_the_page(client, admin, full):
    client.force_login(admin)
    signed_in(full["kumar"], full["menon"])
    row = _mentors(admin)[0]
    assert row["remind"]["due"] == 1 and row["pk"] == full["kumar"].faculty.pk
    client.post(row["remind"]["url"], {"mentor": row["pk"], "next": "/"})
    told, other = _mentors(admin)
    assert (told["name"], told["remind"].get("due")) == (full["kumar"].full_name, None)
    assert told["remind"]["when"].startswith("today at ")
    assert other["remind"]["due"] == 1


def test_after_reminding_a_mentor_the_page_returns_to_that_row(client, admin, full):
    """From the top of this long page, the next Mentor would have to be found again."""
    client.force_login(admin)
    signed_in(full["kumar"], full["menon"])
    pk, html = full["menon"].faculty.pk, client.get("/").content.decode()
    form = html[html.index(f'name="mentor" value="{pk}"') :]
    back = re.search(r'name="next" value="([^"]+)"', form)[1]
    response = client.post(reverse("dashboard:remind_mentors"), {"mentor": pk, "next": back})
    assert response.url == f"/#mentor-{pk}" and html.count(f'id="mentor-{pk}"') == 1


def test_a_mentor_is_replaced_from_a_list_of_their_sections(
    client, admin, full, master, head, make_student, make_faculty
):
    """Kumar mentors two Sections. The one just handed over stays in view with its new Mentor."""
    offering, kumar, new = full["offering"], full["kumar"], make_faculty("EMP1300", full_name="Dr. New")
    make_student("22EC001", branch="ece")
    services.assign_mentor(head, offering.semester, offering.year, master["ece"], offering.section, kumar.faculty)
    row = next(row for row in _mentors(admin) if row["pk"] == kumar.faculty.pk)
    client.force_login(admin)
    page = client.get(row["replace"])
    both = ["IV Year · CSE · Section II", "IV Year · ECE · Section II"]
    assert [r["name"] for r in page.context["rows"]] == both and row["sections"] == 2
    assert f'<option value="{row["pk"]}" selected>{kumar.full_name}</option>' in page.content.decode()
    duty = kumar.faculty.mentor_assignments.get(offering__branch=master["ece"])
    replace = re.escape(reverse("batches:replace_mentor", args=[duty.pk]))
    link = re.search(rf'href="({replace}[^"]+)"', page.content.decode()).group(1).replace("&amp;", "&")
    after = client.post(link, {"faculty": new.pk}, follow=True).context
    assert [r["name"] for r in after["rows"]] == both
    assert [a.faculty_id for a in after["rows"][1]["mentors"]] == [new.pk]
    assert [r["name"] for r in client.get(row["replace"]).context["rows"]] == both[:1]
    # Without any Section left, a Mentor is no choice in that filter and the list opens without it.
    kumar.faculty.mentor_assignments.update(active=False)
    assert client.get(row["replace"]).context["filters"]["mentor"] == ""


def test_eight_mentors_are_shown_and_the_rest_one_click_away(client, admin, section, head, make_faculty):
    offering = section["offering"]
    for n in range(9):
        services.assign_mentor(
            head, offering.semester, offering.year, offering.branch, offering.section, make_faculty(f"EMP14{n:02d}")
        )
    client.force_login(admin)
    html = " ".join(client.get("/").content.decode().split())
    box = html[html.index('id="mentors-title"') :]
    shown, rest = box.split("<details", 1)
    assert shown.count('<li class="adm-mentor') == 8 and "3 more Mentors" in rest
    assert rest[: rest.index("</details>")].count('<li class="adm-mentor') == 3


def test_more_mentors_cost_no_more_queries(admin, full, head, make_faculty):
    def cost():
        semester, offerings, now = active_semester(), _offerings(admin), timezone.now()
        states = overview.batch_states(semester)
        with CaptureQueriesContext(connection) as queries:
            college.mentors(semester, offerings, states, stuck.on_mentors(semester, states, now), now)
        return len(queries)

    signed_in(full["kumar"], full["menon"])
    few, offering = cost(), full["offering"]
    for n in range(3):
        services.assign_mentor(
            head, offering.semester, offering.year, offering.branch, offering.section, make_faculty(f"EMP15{n}")
        )
    assert cost() == few


def test_between_semesters_there_are_no_mentors(client, admin, ctx):
    assert ctx()["mentors"] == []


# ------------------------------------------------------------------ the page


def test_the_page_shows_both_blocks(client, admin, section, ctx):
    ctx()
    html = " ".join(client.get("/").content.decode().split())
    assert '<h2 id="offices-title">HoDs and coordinators</h2>' in html
    assert '<h2 id="missing-title">Missing from records</h2>' in html
    assert f'href="{reverse("academics:photos")}"' in html
