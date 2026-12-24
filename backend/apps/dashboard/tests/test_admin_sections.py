"""Every Section as a tile, who has signed in, and the reminder: each true to what it opens or sends."""
# ruff: noqa: F811 (fixtures shared through admin_fixtures.py)

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Section
from apps.accounts.models import User
from apps.batches import services, workspace
from apps.batches.models import SectionOffering
from apps.dashboard import admin_home, college, overview, stuck
from apps.dashboard.services import active_semester
from apps.dashboard.tests.admin_fixtures import admin, backup, deadline, full, make_batch, signed_in  # noqa: F401
from apps.projects.models import Project
from apps.projects.tests.test_deliverable_review_fixes import _requirement
from apps.reviews import scheduling


def _offerings(admin):
    return workspace.offerings_for(admin)[0]


def _sections(admin):
    semester = active_semester()
    return college.sections(_offerings(admin), overview.batch_states(semester) if semester else [], timezone.now())


def _branches(admin):
    """{(Year, branch): its row}"""
    return {(year["year"], branch["code"]): branch for year in _sections(admin)["years"] for branch in year["branches"]}


def _cells(admin):
    """{(Year, branch, label): cell}"""
    return {(*place, cell["label"]): cell for place, branch in _branches(admin).items() for cell in branch["cells"]}


def _legend(admin):
    return {(e["n"], e["text"]): e for e in _sections(admin)["legend"]}


def test_a_tile_says_what_its_section_waits_for(client, admin, section):
    one, two = (_cells(admin)["IV Year", "CSE", label] for label in ("I", "II"))
    assert (one["tone"], one["tip"]) == ("bad", ["no mentor"])
    assert (two["tone"], two["tip"]) == ("bad", ["6 students without a Batch"])
    assert two["name"] == "IV Year · CSE · Section II"
    client.force_login(admin)
    assert client.get(one["url"]).status_code == 200  # a Section without a Batch page opens its set-up
    assert client.get(two["url"]).context["offering"] == section["offering"]


def test_a_tile_turns_green_once_every_mentor_confirms(admin, full):
    cell = lambda: _cells(admin)["IV Year", "CSE", "II"]  # noqa: E731
    assert (cell()["tone"], cell()["tip"][0]) == ("wait", "waiting for 2 Mentors")
    services.confirm_formation(full["kumar"], full["offering"])
    assert (cell()["tone"], cell()["tip"][0]) == ("wait", "waiting for 1 Mentor")
    services.confirm_formation(full["menon"], full["offering"])
    assert (cell()["tone"], cell()["tip"][0]) == ("good", "finalised")


def test_a_tile_also_tells_titles_milestones_and_the_next_review(admin, review_world, head):
    """The Section's two Batches: one title, one Batch on its second milestone, and a session of Review 2 ahead."""
    offering, (one, two) = review_world["o"], (review_world["b1"], review_world["b2"])
    Project.objects.filter(batch=one).update(title="Smart irrigation")
    deadline(one, days=-3)
    deadline(two, days=2)
    tip = lambda: _cells(admin)["IV Year", "CSE", "II"]["tip"]  # noqa: E731
    assert tip() == ["finalised", "1 of 2 Batches titled", "M1: 1 awaiting Mentor, 1 on track"]
    day = timezone.localdate() + datetime.timedelta(days=4)
    review = active_semester().reviews.get(number=2)
    for later in (0, 3):  # the first of the two is the next
        scheduling.save_session(
            head,
            review,
            offering,
            date=day + datetime.timedelta(days=later),
            start_time=datetime.time(10, 0),
            venue=review_world["venue"],
            batches=[one if later else two],
        )
    assert tip()[-1] == f"Review 2 on {day.day} {day:%b}"


def test_a_branch_row_tells_its_titles_and_where_its_batches_stand(client, admin, full):
    one, two = full["offering"].batches.order_by("number")
    Project.objects.filter(batch=one).update(title="Smart irrigation")
    row = _branches(admin)["IV Year", "CSE"]
    assert (row["titles"], row["batches"]) == (1, 2)
    assert row["milestones"] == "M1: 2 awaiting Mentor"
    assert row["parts"] == [{"tone": "wait", "n": 2}]
    client.force_login(admin)
    listed = client.get(row["url"]).context
    assert listed["count"] == 2 and listed["state"] == "all"
    _requirement(active_semester().milestones.get(sequence_no=1))  # now the students have to send something
    deadline(one, days=1), deadline(two, days=-9)
    row = _branches(admin)["IV Year", "CSE"]
    assert row["milestones"] == "M1: 1 overdue, 1 on track"
    assert row["parts"] == [{"tone": "good", "n": 1}, {"tone": "bad", "n": 1}]
    Project.objects.filter(batch=two).update(status="COMPLETED")  # done: it stands on no milestone any more
    row = _branches(admin)["IV Year", "CSE"]
    assert (row["batches"], row["parts"]) == (2, [{"tone": "bad", "n": 1}])


def test_a_branch_without_batches_has_no_titles_and_no_bar(admin, section):
    row = _branches(admin)["IV Year", "CSE"]
    assert (row["batches"], row["titles"], row["parts"], row["milestones"]) == (0, 0, [], "")


def test_a_branch_row_tells_who_has_signed_in(client, admin, section):
    signed_in(section["students"][0].user, section["students"][1].user)
    row = _branches(admin)["IV Year", "CSE"]["signed"]
    assert (row["n"], row["total"], row["share"]) == (2, 7, 29)
    client.force_login(admin)
    assert client.get(row["url"]).context["page"].paginator.count == 5


def test_prime_sections_stand_apart_and_their_students_count_in_their_own_branch(client, admin, semester, make_student):
    prime = Section.objects.get(code="PI")
    for roll, branch in (("22EC001", "ece"), ("22CS001", "cse")):
        student = make_student(roll, branch=branch)
        student.current_section = prime
        student.save()
    make_student("22CS002")
    rows = _branches(admin)
    assert list(rows) == [("IV Year", "CSE"), ("IV Year", "Prime")]
    assert rows["IV Year", "Prime"]["signed"] is None
    assert rows["IV Year", "CSE"]["signed"]["total"] == 2
    client.force_login(admin)
    assert client.get(rows["IV Year", "Prime"]["url"]).context["branch"] == 0


def test_tiles_follow_year_branch_and_section(admin, master, semester, make_student):
    prime = Section.objects.get(code="PI")
    make_student("23EC001", year=3, semester=5, branch="ece", section="II")
    make_student("23CS001", year=3, semester=5, section="II")
    make_student("23CS002", year=3, semester=5, section="I")
    mixed = make_student("22EC001", branch="ece")
    mixed.current_section = prime
    mixed.save()
    make_student("22CS001")
    assert list(_cells(admin)) == [
        ("III Year", "CSE", "I"),
        ("III Year", "CSE", "II"),
        ("III Year", "ECE", "II"),
        ("IV Year", "CSE", "II"),
        ("IV Year", "Prime", "I"),
    ]
    assert _cells(admin)["IV Year", "Prime", "I"]["name"] == "IV Year · Prime I"


def test_the_legend_counts_what_each_link_lists(client, admin, section, master, head, make_student, make_faculty):
    make_batch(section, "kumar", 1, "22CS001", "22CS002", "22CS003")
    make_batch(section, "menon", 2, "22CS004", "22CS005", "22CS006")
    third = (section["offering"].semester, master["years"][4], master["cse"], master["sections"]["III"])
    make_student("22CS031", section="III")
    services.assign_mentor(head, *third, make_faculty("EMP1200"))
    legend = _legend(admin)
    assert list(legend) == [(1, "awaiting confirmation"), (1, "with unassigned students"), (1, "not set up")]
    assert [entry["tone"] for entry in legend.values()] == ["wait", "bad", "bad"]
    client.force_login(admin)
    for (n, text), entry in legend.items():
        context = client.get(entry["url"]).context
        if text == "with unassigned students":  # this one lists the students, also those of a Section without a Mentor
            assert {row["student"].roll_number for row in context["selection_rows"]} == {"22CS031", "22CS091"}
        else:
            assert context["section_page"].paginator.count == n
    for mentor in ("kumar", "menon"):
        services.confirm_formation(section[mentor], section["offering"])
    (finalised, *_), entry = next(iter(_legend(admin).items()))
    assert finalised == 1 and entry["text"] == "finalised" and entry["tone"] == "good"
    assert client.get(entry["url"]).context["section_page"].paginator.count == 1


def test_the_bars_count_students_who_have_signed_in(client, admin, section, make_student):
    make_student("23CS001", year=3, semester=5)
    make_student("25CS001", year=1, semester=2)  # I Year has no Section this semester: wrong term
    signed_in(section["students"][0].user, section["students"][1].user)
    three, four, faculty = admin_home.signed_in(_offerings(admin))
    assert (three["text"], three["n"], three["total"], three["share"]) == ("III Year", 0, 1, 0)
    assert (four["text"], four["n"], four["total"], four["share"]) == ("IV Year", 2, 7, 28.6)
    assert (faculty["text"], faculty["n"], faculty["total"], faculty["share"]) == ("Faculty", 0, 3, 0)
    client.force_login(admin)
    listed = client.get(four["url"]).context["page"]
    assert listed.paginator.count == four["total"] - four["n"] == 5
    assert "22CS001" not in {s.roll_number for s in listed}
    assert client.get(faculty["url"]).context["page"].paginator.count == 3


def test_a_year_without_active_students_has_no_bar(admin, master, section, head, make_faculty):
    empty = (section["offering"].semester, master["years"][3], master["cse"], master["sections"]["I"])
    services.assign_mentor(head, *empty, make_faculty("EMP1200"))
    assert _cells(admin)["III Year", "CSE", "I"]["tip"] == ["no eligible students"]
    assert _branches(admin)["III Year", "CSE"]["signed"] is None
    assert [bar["text"] for bar in admin_home.signed_in(_offerings(admin))] == ["IV Year", "Faculty"]


def test_without_faculty_there_is_no_faculty_bar(admin, make_student):
    make_student("22CS001")
    assert admin_home.signed_in(_offerings(admin)) == []


def _remind(admin):
    return services.remind_mentors(admin, _offerings(admin))


def test_the_button_counts_whom_a_reminder_reaches(admin, section):
    assert stuck.formation_reminder(_offerings(admin))["due"] == 2
    assert _remind(admin) == 2


@pytest.mark.parametrize("change", ["confirmed", "signed out for good", "no longer a Mentor", "inactive"])
def test_the_button_leaves_out_mentors_a_reminder_would_skip(admin, full, change):
    kumar = full["kumar"]
    if change == "confirmed":
        services.confirm_formation(kumar, full["offering"])
    elif change == "signed out for good":
        User.objects.filter(pk=kumar.pk).update(is_active=False)
    elif change == "no longer a Mentor":
        kumar.userrole_set.filter(role__code="MENTOR").delete()
    else:
        type(kumar.faculty).objects.filter(pk=kumar.faculty.pk).update(status="INACTIVE")
    assert stuck.formation_reminder(_offerings(admin))["due"] == 1
    assert _remind(admin) == 1


def test_no_button_for_a_section_whose_review_1_has_started(admin, review_world):
    """Its Batches are locked, so its Mentors can do nothing and the server reminds nobody."""
    offering = review_world["o"]
    SectionOffering.objects.filter(pk=offering.pk).update(formation_status="OPEN")
    offering.confirmations.update(confirmed=False)
    waiting = [o for o in _offerings(admin) if o.pk == offering.pk]
    assert waiting[0].tile.key == "awaiting"
    assert stuck.next_steps(waiting) == [] and stuck.formation_reminder(waiting) is None
    assert _remind(admin) == 0


def test_after_reminding_it_says_when(admin, section):
    _remind(admin)
    now = timezone.localtime()
    told = stuck.formation_reminder(_offerings(admin))
    assert (told["told"], told["when"]) == (2, f"today at {now:%H:%M}") and "due" not in told
    # Within 24 hours but past midnight, and then due again.
    later = now + datetime.timedelta(hours=23, minutes=59)
    assert stuck.formation_reminder(_offerings(admin), later)["when"] == f"{now.day} {now:%b} at {now:%H:%M}"
    assert stuck.formation_reminder(_offerings(admin), now + datetime.timedelta(hours=25))["due"] == 2


def test_only_those_not_yet_reminded_are_due(admin, section):
    services.remind_mentors(admin, _offerings(admin), recipient_id=section["kumar"].pk)
    assert stuck.formation_reminder(_offerings(admin))["due"] == 1
    assert _remind(admin) == 1


def test_no_reminder_when_nobody_has_a_next_step(admin, full):
    for mentor in ("kumar", "menon"):
        services.confirm_formation(full[mentor], full["offering"])
    assert stuck.formation_reminder(_offerings(admin)) is None


def test_more_sections_cost_no_more_queries(admin, master, section, head, make_student, make_faculty):
    def cost():
        offerings, states = _offerings(admin), overview.batch_states(active_semester())
        with CaptureQueriesContext(connection) as queries:
            college.sections(offerings, states, timezone.now())
            admin_home.signed_in(offerings), stuck.formation_reminder(offerings)
        return len(offerings), len(queries)

    few = cost()
    for branch in ("cse", "ece"):
        make_student(f"22{branch}31", branch=branch, section="III")
        third = (section["offering"].semester, master["years"][4], master[branch], master["sections"]["III"])
        services.assign_mentor(head, *third, make_faculty(f"EMP12{branch}"))
    more = cost()
    assert more[0] == few[0] + 2 and more[1] == few[1]


def test_filters_in_links(admin, section):
    assert _legend(admin)[1, "not set up"]["url"] == reverse("batches:formation") + "?focus=setup&open=0"
