"""The Chairman's first page: student projects in plain facts (BR-346)."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Branch, Student
from apps.accounts.models import HodBranchAssignment, User
from apps.achievements.models import Achievement
from apps.batches.models import Batch, MentorAssignment
from apps.core import roles
from apps.dashboard import chairman as page
from apps.dashboard.tests.chairman_fixtures import (  # noqa: F401  (fixtures)
    NOW,
    allow_marks,
    at,
    chairman,
    college,
    finish,
    main,
    prime_world,
    principal,
    run,
    stop_the_clock,
    submit_marks,
)
from apps.projects.models import Project
from apps.reviews.models import Review
from apps.saved.models import Shortlist, ShortlistEntry, ShortlistPerson
from apps.years.models import SemesterProject

pytestmark = pytest.mark.usefixtures("file_root")


@pytest.fixture
def found(college, chairman, principal):  # noqa: F811
    return page.context(now=NOW)


def test_the_counts_under_the_title_have_each_project_once(found):
    """6 CSE students, 1 in another Section, 8 in the Prime Section and 2 in II Year; III Year has no projects."""
    assert found["counts"] == ["6 projects", "17 students", "3 branches", "4 Mentors"]


def test_mentors_are_not_counted_until_there_are_any(college, chairman):  # noqa: F811
    MentorAssignment.objects.update(active=False)
    assert page.context(now=NOW)["counts"] == ["6 projects", "17 students", "3 branches"]


def test_what_students_are_making(found):
    assert [(s["name"], s["n"]) for s in found["stages"]] == [("Ideas", 3), ("Prototypes", 2), ("Finished product", 1)]
    assert [(f["name"], f["n"], f["share"]) for f in found["fields"]] == [
        ("IoT", 2, 100),
        ("Web", 1, 50),
        ("Other", 1, 50),
    ]
    assert found["no_field"] == 2


def test_achievements_this_year_are_verified_patents_papers_and_prizes(found):
    assert found["earned"] == [
        (1, "Patent"),
        (2, "Research papers"),
        (2, "Prizes"),
        (1, "Industry-sponsored project"),
    ]
    assert [(a["what"], a["project"], a["title"], a["branches"]) for a in found["latest"]] == [
        ("Winner, National", "Soil Sensor", "Smart India", "ECE"),
        ("Paper, Scopus", "", "Soil study", "CSE, ECE"),  # two students' own paper
        ("Patent published", "Smart Irrigation", "Drip valve", "CSE"),
    ]


def test_what_a_listed_project_earned_leads_to_it(college, chairman, semester):  # noqa: F811
    project = college["project"]

    def leads_to():
        return [(a["project"], a["opens"]) for a in page.context(now=NOW)["latest"]]

    a, p2 = project["A"].pk, project["P2"].pk
    assert leads_to() == [("Soil Sensor", p2), ("", None), ("Smart Irrigation", a)]
    Project.objects.filter(pk=p2).update(title="")
    offering = college["b1"].offering  # A's Section, moved to the other semester of the year
    type(offering).objects.filter(pk=offering.pk).update(semester=semester.academic_year.semesters.get(semester_no=2))
    assert leads_to() == [("", None), ("", None), ("Smart Irrigation", None)]


def test_the_semesters_dates_in_one_list(found):
    """The final submission has the last step's own day, so the list says that day once."""
    keys = ("when", "name", "n", "share", "due")
    assert [tuple(row[key] for key in keys) for row in found["dates"]] == [
        ("10 Aug", "Problem Selection", 3, 50, True),
        ("10 Sep", "System Design", 2, 33, True),
        ("5 Oct", "Review 1 marks deadline", None, None, False),
        ("30 Nov", "Final Project Submission", 1, 17, False),
    ]


def test_the_final_submission_has_a_line_when_it_has_a_day_of_its_own(college, chairman, semester):  # noqa: F811
    SemesterProject.objects.filter(pk=semester.pk).update(final_submission_deadline=at(12, 10))
    last = page.context(now=NOW)["dates"][-1]
    assert (last["when"], last["name"], last["n"], last["due"]) == ("10 Dec", "Final submission", None, False)


def test_today_has_a_date_like_every_other_day(college, chairman, semester):  # noqa: F811
    """The list draws its own line at today."""
    later_today = NOW + datetime.timedelta(hours=1)
    SemesterProject.objects.filter(pk=semester.pk).update(final_submission_deadline=later_today)
    row = next(row for row in page.context(now=NOW)["dates"] if row["name"] == "Final submission")
    assert row["when"] == f"{timezone.localtime(NOW).day} {timezone.localtime(NOW):%b}"


def test_marks_dates_that_have_passed_are_left_out(college, chairman):  # noqa: F811
    Review.objects.filter(pk=college["r1"].pk).update(evaluation_deadline=at(9, 1))
    assert "Review 1 marks deadline" not in [row["name"] for row in page.context(now=NOW)["dates"]]


def test_a_prime_batch_counts_in_each_branch_of_its_students(found):
    """The branch that moved most comes first; P1 is in all three rows, so they add up to 8."""
    keys = ("code", "n", "titled", "built", "earned", "moved", "share")
    assert [tuple(row[key] for key in keys) for row in found["branches"]] == [
        ("ME", 2, 1, 1, 2, 1, 50),
        ("CSE", 3, 2, 2, 3, 1, 33),
        ("ECE", 3, 3, 2, 3, 1, 33),
    ]


def test_year_by_year(found):
    keys = ("name", "n", "titled", "built", "earned", "moved", "share")
    assert [tuple(row[key] for key in keys) for row in found["years"]] == [
        ("II Year", 1, 1, 0, 0, 0, 0),
        ("IV Year", 5, 3, 3, 5, 3, 60),
    ]


def test_students_of_two_years_who_won_together_count_in_both(college, chairman):  # noqa: F811
    Achievement.objects.get(title="Quiz").students.add(Student.objects.get(roll_number="25EC001"))
    assert [(row["name"], row["earned"]) for row in page.context(now=NOW)["years"]] == [("II Year", 1), ("IV Year", 5)]


def test_needs_the_colleges_attention(client, college, chairman, principal):  # noqa: F811
    User.objects.filter(login_id__in=["22CS001", "22CS002"]).update(last_login=at(9, 1))
    untitled = f"{reverse('dashboard:chairman_projects')}?stage=untitled"
    assert page.context(now=NOW)["needs"] == [
        (16, "Students never signed in", ""),
        (2, "Projects without a title", untitled),
        (1, "Branch without an HoD", ""),
    ]
    assert f'<a href="{untitled}">Projects without a title</a>' in show(client, chairman, roles.CHAIRMAN)
    assert client.get(untitled).content.decode().count('<td class="ch-list-stage">') == 2
    User.objects.update(last_login=at(9, 1))
    Project.objects.update(title="A title")
    assert [n for n, *_ in page.context(now=NOW)["needs"]] == [1]  # lines that are zero go


def test_the_principals_number_stands_beside_what_needs_attention(client, college, chairman, principal):  # noqa: F811
    User.objects.filter(pk=principal.pk).update(phone="9848022338")
    contact = '<p class="ch-principal">Principal <b>Dr. K. Prasad</b> <a href="tel:9848022338">9848022338</a></p>'
    html = show(client, chairman, roles.CHAIRMAN)
    assert html.count(contact) == 1 and "Students never signed in" in html
    # with nothing to act on the red lines go and the number stays
    User.objects.update(last_login=NOW)
    Project.objects.filter(title="").update(title="Water Meter")
    me = Branch.objects.get(code="ME")
    HodBranchAssignment.objects.create(appointment=college["hod_a"], branch=me, assigned_by=college["head"])
    html = show(client, chairman, roles.CHAIRMAN)
    assert html.count(contact) == 1 and "never signed in" not in html


def test_only_branches_with_projects_count_as_without_an_hod(college, chairman):  # noqa: F811
    """The page counts branches with projects, so 15 without an HoD below "14 branches" would read wrong."""
    Branch.objects.create(department=college["master"]["me_dept"], code="QCE", name="Quantum Computing")
    found = page.context(now=NOW)
    assert "3 branches" in found["counts"]
    assert (1, "Branch without an HoD", "") in found["needs"]


# ------------------------------------------------------------------ projects for visitors


@pytest.fixture
def chosen(college, chairman):  # noqa: F811
    """The Head shares two lists with the Chairman by name. Everything else here must stay off the page."""
    project, head = college["project"], college["head"]

    def shortlist(owner, name, *entries, sharing="PEOPLE", user=chairman):
        row = Shortlist.objects.create(owner=owner, name=name, sharing=sharing)
        if user:
            ShortlistPerson.objects.create(shortlist=row, user=user)
        for which, remark, moment in entries:
            ShortlistEntry.objects.create(shortlist=row, project=project[which], remark=remark, added_at=moment)
        return row

    shortlist(head, "Visit", ("A", "An old line", at(9, 1)), ("P1", "", at(9, 2)), ("B", "No title", at(9, 9)))
    shortlist(head, "Expo", ("A", "Waters a field by itself", at(9, 3)))
    shortlist(head, "For everyone", ("Y2", "Open to all staff", at(9, 9)), sharing="INSTITUTION", user=None)
    shortlist(college["kumar"], "A Mentor's own", ("P2", "Not the Head's", at(9, 9)))
    return shortlist


def test_projects_to_show_are_the_ones_the_head_shared_by_name(chosen, college):  # noqa: F811
    shown = page.context(now=NOW)["show"]
    assert [(p["title"], p["stage"].name, p["branches"]) for p in shown] == [
        ("Untitled project", "Idea", "CSE"),
        ("Smart Irrigation", "Prototype", "CSE"),
        ("Blood Bank Finder", "Finished product", "CSE, ECE, ME"),
    ]
    assert page.context(now=NOW)["chosen"]


def test_until_the_head_chooses_the_most_advanced_projects_stand_there(college, chairman, monkeypatch):  # noqa: F811
    def shown():
        ctx = page.context(now=NOW)
        return ctx["chosen"], [(p["title"], p["stage"].name, p["branches"]) for p in ctx["show"]]

    assert shown() == (
        False,
        [
            ("Blood Bank Finder", "Finished product", "CSE, ECE, ME"),
            ("Smart Irrigation", "Prototype", "CSE"),
            ("Soil Sensor", "Prototype", "ECE"),
            ("attendance Kiosk", "Idea", "ECE"),
        ],
    )
    monkeypatch.setattr(page, "ADVANCED", 2)
    assert [title for title, *_ in shown()[1]] == ["Blood Bank Finder", "Smart Irrigation"]
    Project.objects.update(title="")
    assert shown() == (False, [])


def test_a_list_with_nobody_on_it_is_not_shown_while_there_is_no_chairman(chosen, college, chairman):  # noqa: F811
    chosen(college["head"], "Not shared yet", ("A", "The Head's own note", at(9, 9)), user=None)
    chairman.userrole_set.all().delete()
    assert not page.context(now=NOW)["chosen"]


def test_every_project_the_head_chose_is_shown(chosen, college):  # noqa: F811
    head, project = college["head"], college["project"]["A"]
    for number in range(12):
        place = {"offering": project.batch.offering, "mentor_assignment": project.batch.mentor_assignment}
        batch = Batch.objects.create(number=100 + number, leader=project.batch.leader, **place)
        college["project"][f"N{number}"] = batch.project
    chosen(head, "Twelve more", *((f"N{number}", "", at(9, 10)) for number in range(12)))
    assert len(page.context(now=NOW)["show"]) == 3 + 12


def show(client, user, role, url="/"):
    client.force_login(user)
    session = client.session
    session["active_role"] = role
    session.save()
    response = client.get(url)
    assert response.status_code == 200, url
    return response.content.decode()


def test_only_the_head_gets_the_link_to_choose_projects_for_visitors(client, college, chairman):  # noqa: F811
    link, url = f'href="{reverse("saved:shortlists")}"', reverse("dashboard:chairman")
    html = show(client, chairman, roles.CHAIRMAN)
    assert ">Most advanced projects</h2>" in html and link not in html[html.index("<main") :]
    html = show(client, college["head"], roles.HEAD, url)
    main = html[html.index('id="ch-show"') :]
    assert link in main[: main.index("</section>")]


def test_the_heads_choice_has_a_heading_of_its_own_and_opens_as_a_list(client, college, chairman, chosen):  # noqa: F811
    html = show(client, chairman, roles.CHAIRMAN)
    assert ">Projects for visitors</h2>" in html and "Most advanced projects" not in html
    # the Head's remarks and the Batches' own words stay off the page
    assert "Waters a field by itself" not in html and "Find donors near a hospital" not in html
    opened = reverse("dashboard:chairman_project", args=[college["project"]["A"].pk])
    assert f'href="{opened}?list=visitors"' in html


# ------------------------------------------------------------------ the page itself


def test_the_first_page_names_nobody_but_the_principal(client, college, chairman, chosen, principal):  # noqa: F811
    html = show(client, chairman, roles.CHAIRMAN)
    assert '<h1 class="page-title">Student projects</h1>' in html
    assert "Dr. K. Prasad" in html and '<a href="tel:9849000002">9849000002</a>' in html
    for user in User.objects.exclude(pk__in=[chairman.pk, principal.pk]).exclude(phone=""):
        assert user.phone not in html and user.login_id not in html and f"{user.full_name}<" not in html


def test_marks_change_nothing_on_the_first_page(client, college, chairman):  # noqa: F811
    allow_marks(college)
    before = show(client, chairman, roles.CHAIRMAN)
    submit_marks(college)
    after = show(client, chairman, roles.CHAIRMAN)
    assert before[before.index("<main") :] == after[after.index("<main") :]


def test_the_first_page_leads_to_the_projects_it_counts(client, college, chairman):  # noqa: F811
    html = show(client, chairman, roles.CHAIRMAN)
    listed = reverse("dashboard:chairman_projects")
    master = college["master"]
    iot = college["project"]["A"].domain_id
    for query in (
        "",
        "?stage=prototype",
        f"?branch={master['cse'].pk}",
        f"?year={master['years'][2].pk}",
        f"?field={iot}",
    ):
        assert f'href="{listed}{query}"' in html, query
    assert f'action="{listed}"' in html


def test_the_first_page_holds_names_labels_and_numbers_only(client, college, chairman, principal, monkeypatch):  # noqa: F811
    """A golden page: whatever is added to it must be added here, so no sentence slips in."""
    stop_the_clock(monkeypatch, page)
    assert main(show(client, chairman, roles.CHAIRMAN)) == " ".join(
        [
            "Student projects 6 projects · 17 students · 3 branches · 4 Mentors Search",
            "3 Ideas 2 Prototypes 1 Finished product",
            "Most advanced projects",
            "Blood Bank Finder Finished product CSE, ECE, ME Smart Irrigation Prototype CSE",
            "Soil Sensor Prototype ECE attendance Kiosk Idea ECE",
            "18 Students never signed in 2 Projects without a title 1 Branch without an HoD",
            "Principal Dr. K. Prasad 9849000002",
            "Achievements this year 1 Patent 2 Research papers 2 Prizes 1 Industry-sponsored project",
            "Winner, National ECE Soil Sensor Smart India Paper, Scopus CSE, ECE Soil study",
            "Patent published CSE Smart Irrigation Drip valve",
            "Projects by branch and Year",
            "Projects Titled Prototypes and products Achievements Progress in 30 days",
            "Mechanical Engineering 2 1 1 2 1 of 2 Computer Science 3 2 2 3 1 of 3 Electronics 3 3 2 3 1 of 3",
            "II Year 1 1 0 0 0 of 1 IV Year 5 3 3 5 3 of 5",
            "Milestones completed 10 Aug Problem Selection 3 of 6 10 Sep System Design 2 of 6 Today",
            "5 Oct Review 1 marks deadline 30 Nov Final Project Submission 1 of 6",
            "Fields IoT 2 Web 1 Other 1 Not set 2",
        ]
    )


def test_a_name_with_markup_is_shown_as_text(client, college, chairman, chosen):  # noqa: F811
    bad = "<script>alert(1)</script>"
    Project.objects.filter(pk=college["project"]["A"].pk).update(title=bad)
    ShortlistEntry.objects.update(remark=bad)
    html = show(client, chairman, roles.CHAIRMAN)
    assert bad not in html and "&lt;script&gt;" in html


def test_before_any_project_and_without_a_semester_the_page_says_so(client, chairman, semester):  # noqa: F811
    assert main(show(client, chairman, roles.CHAIRMAN)) == "Student projects No projects"
    SemesterProject.objects.update(status=SemesterProject.Status.CONFIGURATION)
    assert main(show(client, chairman, roles.CHAIRMAN)) == "Student projects No active semester"
    type(semester.academic_year).objects.update(status="CONFIGURATION")
    assert main(show(client, chairman, roles.CHAIRMAN)) == "Student projects No active semester"


def test_a_completed_semester_stays_until_the_next_one_starts(college, chairman, semester):  # noqa: F811
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    assert page.context(now=NOW)["projects"] == 6


def test_who_may_open_the_chairmans_page(client, college, chairman, principal):  # noqa: F811
    url = reverse("dashboard:chairman")
    for user, role in ((college["head"], roles.HEAD), (principal, roles.PRINCIPAL), (college["admin"], roles.ADMIN)):
        assert "Projects by branch and Year" in show(client, user, role, url)
    for user in (college["kumar"], college["hod_a"].user, User.objects.get(login_id="22CS001")):
        client.force_login(user)
        assert client.get(url).status_code == 403


def test_more_projects_take_no_more_queries(college, chairman, chosen, semester):  # noqa: F811
    def queries():
        with CaptureQueriesContext(connection) as caught:
            page.context(now=NOW)
        return len(caught)

    everything = queries()
    Shortlist.objects.filter(name="Visit").delete()
    assert queries() == everything
    ShortlistEntry.objects.all().delete()  # then the most advanced projects are looked up
    assert queries() <= everything + 1
    chosen(college["head"], "Open day", ("A", "", at(9, 9)))
    finish(college["project"]["B"], at(9, 15))
    assert queries() == everything <= 30
