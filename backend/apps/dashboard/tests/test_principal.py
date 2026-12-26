"""The Principal's pages: every branch's figures at once, then the HoD's own pages for any branch (BR-345)."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from apps.academics.models import Branch, Student
from apps.achievements.models import Achievement
from apps.batches import changes, hod_scope
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.batches.tests.test_hod_phase3_scope import prime_world  # noqa: F401  (fixture)
from apps.core import roles
from apps.dashboard import hod, hod_results
from apps.dashboard.tests.test_dashboards import run  # noqa: F401  (fixture)
from apps.projects import services as projects
from apps.projects.models import MilestoneProgress, Project
from apps.results import services as results
from apps.results.tests.test_results_rankings import evaluate
from apps.reviews import scheduling
from apps.reviews.models import Review
from apps.years.models import SemesterProject
from conftest import enrollment_ids, mark_published

pytestmark = pytest.mark.usefixtures("file_root")

FULL, HALF, ZERO = [5, 10, 10, 5], [5, 10, 0, 0], [0, 0, 0, 0]
BANDED = ["projects", "milestones", "marks", "trl", "achievements"]


@pytest.fixture
def principal(make_user):
    return make_user("PRINCIPAL", roles=[roles.PRINCIPAL], full_name="Dr. K. Prasad")


@pytest.fixture
def marked(run, prime_world):  # noqa: F811
    """CSE II has Batches A (full marks) and B (half). In the Prime Section, after its marks were released, the one
    ECE student of Batch 1 and one ME student of Batch 3 moved to Batch 2, so ECE and ME share it now."""
    w = {**prime_world, **run}
    prime = {n: prime_world[f"b{n}"] for n in (1, 2, 3)}
    for batch in prime.values():
        scheduling.assign_reviewer(w["head"], w["r1"], batch, w["shah"].faculty)
    mark_published(w["r1"])
    given = [
        (run["b1"], run["kumar"], FULL),
        (run["b2"], run["menon"], HALF),
        (prime[1], prime_world["shared_mentor"].user, FULL),
        (prime[2], prime_world["shared_mentor"].user, ZERO),
        (prime[3], prime_world["me_only_mentor"].user, HALF),
    ]
    for batch, mentor, marks in given:
        rolls = batch.members.values_list("enrollment__student__roll_number", flat=True)
        evaluate(w, batch, mentor, dict.fromkeys(rolls, marks), marks)
    for offering in (run["o"], prime_world["prime_offering"]):
        results.release(w["head"], w["r1"], offering)

    def move(actor, source, roll):
        enrollment = source.members.get(enrollment__student__roll_number=roll).enrollment_id
        return changes.transfer_student(actor, source, prime[2], enrollment, None, "Works on this project")

    shared, other = prime_world["shared_mentor"].user, prime_world["me_only_mentor"].user
    move(shared, prime[1], "22EC101")
    changes.decide_change(shared, move(other, prime[3], "22ME103"), approve=True)
    return {**w, "A": run["b1"], "B": run["b2"], "P1": prime[1], "P2": prime[2], "P3": prime[3]}


@pytest.fixture
def college(marked, semester, head):
    """Figures a person can count by hand. CSE has A, B and P1; ECE has P2; ME has P2 and P3; QCE has nothing."""
    Branch.objects.create(department=marked["master"]["me_dept"], code="QCE", name="Quantum Computing")
    student = {s.roll_number: s for s in Student.objects.all()}
    SemesterProject.objects.filter(pk=semester.pk).update(
        activated_at=datetime.datetime(2026, 7, 1, tzinfo=datetime.UTC),
        final_submission_deadline=timezone.now() - datetime.timedelta(days=1),
        completed_at=None,
    )
    Review.objects.filter(pk=marked["r1"].pk).update(expected_trl=3, status=Review.Status.EVALUATION_OPEN)
    project = {name: marked[name].project for name in ("A", "B", "P1", "P2", "P3")}
    for name, steps in {"A": 1, "P2": 1, "P3": 2}.items():
        projects.ensure_progress(project[name])
        rows = MilestoneProgress.objects.filter(project=project[name], definition__sequence_no__lte=steps)
        rows.update(status=MilestoneProgress.Status.APPROVED)
    for name, fields in {
        "A": {"title": "Smart Irrigation", "current_trl": 3, "project_type": Project.ProjectType.APPLICATION},
        "P2": {"title": "Soil Sensor", "current_trl": 4},
        "P3": {"status": Project.Status.COMPLETED},
    }.items():
        Project.objects.filter(pk=project[name].pk).update(**fields)

    def earned(*rolls, project=None):
        found = Achievement.objects.create(
            kind=Achievement.Kind.COMPETITION,
            scope=Achievement.Scope.PROJECT if project else Achievement.Scope.PERSONAL,
            status=Achievement.Status.VERIFIED,
            project=project,
            academic_year=semester.academic_year,
            title="Hackathon",
            achieved_on=datetime.date(2026, 9, 1),
            submitted_by=head,
        )
        found.students.set(student[roll] for roll in rolls)

    earned(project=project["P2"])
    earned("22EC101")
    earned("22CS001")
    earned("22CS101", "22EC102")  # won together by a CSE and an ECE student
    type(head).objects.filter(login_id="22EC103").update(last_login=timezone.now())
    return marked


def _figures(user):
    scope = hod_scope.resolve_hod_scope(user)
    return {f.key: f for f in hod_results.by_branch(scope, hod.batches(scope))[0]}


def _own(user, branch):
    """The same figures as the branch's own HoD page works them out."""
    scope = hod_scope.resolve_hod_scope(user, {"branch": str(branch.pk)})
    rows = hod.batches(scope)
    return {card.key: card for card in hod_results.cards(scope, rows, hod.section_groups(scope, rows))}


def _branches(figure):
    return {cell.branch.code: cell.text for cell in figure.cells}


def _cells(figure):
    return [(cell.branch.code, cell.text, cell.tone) for cell in figure.cells]


# ------------------------------------------------------------------ every branch at once


def test_every_branch_has_the_figures_worked_out_by_hand(college, principal):
    figures = _figures(principal)
    assert {key: (f.figure, _branches(f)) for key, f in figures.items() if key != "signed_in"} == {
        "titled": ("40%", {"CSE": "33%", "ECE": "100%", "ME": "50%"}),
        "first_milestone": ("60%", {"CSE": "33%", "ECE": "100%", "ME": "100%"}),
        "projects": ("20%", {"CSE": "0%", "ECE": "0%", "ME": "50%"}),
        "milestones": ("27%", {"CSE": "11%", "ECE": "33%", "ME": "50%"}),
        # 22EC101 earned full marks in Batch 1, which has no ECE student now: ECE's HoD no longer sees them, the
        # college's figure still counts them.
        "marks": ("61", {"CSE": "75", "ECE": "0", "ME": "50"}),
        "trl": ("40%", {"CSE": "33%", "ECE": "100%", "ME": "50%"}),
        "achievements": ("4", {"CSE": "2", "ECE": "3", "ME": "1"}),
    }


def test_every_branchs_figure_is_the_one_its_hod_sees(college, principal):
    figures, master = _figures(principal), college["master"]

    def shown(code):
        return {key: _branches(figures[key])[code] for key in BANDED}

    for code in ("cse", "ece", "me"):
        own = _own(principal, master[code])
        assert shown(code.upper()) == {key: own[key].figure for key in BANDED}
    hod_a = _own(college["hod_a"].user, master["ece"])
    assert shown("ECE") == {key: hod_a[key].figure for key in BANDED}


def test_students_signed_in_counts_active_students_of_every_year(college, principal, make_student):
    make_student("24EC001", year=2, semester=3, branch="ece")
    left = make_student("22EC900", branch="ece")
    Student.objects.filter(pk=left.pk).update(status=Student.Status.DETAINED)
    found = _figures(principal)["signed_in"]
    everyone = Student.objects.filter(status=Student.Status.ACTIVE).count()
    assert _branches(found) == {
        "CSE": "0%",
        "ECE": "25%",
        "ME": "0%",
    }  # 1 of 4: the detained one is left out
    assert found.figure == f"{hod_results.share(1, everyone)}%"


def test_the_figures_come_in_the_agreed_order(college, principal):
    assert [f.title for f in _figures(principal).values()] == [
        "Students signed in",
        "Projects with a title",
        "First milestone completed",
        "Projects completed",
        "Milestones completed",
        "Average marks",
        "Target TRL reached",
        "Achievements",
    ]


def test_each_branchs_figure_has_the_colour_of_its_band(college, principal):
    figures = _figures(principal)
    assert _cells(figures["first_milestone"]) == [
        ("CSE", "33%", "low"),
        ("ECE", "100%", "good"),
        ("ME", "100%", "good"),
    ]
    assert _cells(figures["marks"]) == [("CSE", "75", "good"), ("ECE", "0", "low"), ("ME", "50", "low")]
    assert _cells(figures["achievements"]) == [("CSE", "2", "mid"), ("ECE", "3", "mid"), ("ME", "1", "mid")]


def test_a_branch_has_a_column_once_it_has_a_figure(college, principal, make_student):
    assert "QCE" not in _branches(_figures(principal)["titled"])
    make_student("22QC001", section="I", branch="me")
    Student.objects.filter(roll_number="22QC001").update(branch=_branch("QCE"))
    figures = _figures(principal)
    assert _cells(figures["signed_in"])[-1] == ("QCE", "0%", "low")
    assert _cells(figures["titled"])[-1] == ("QCE", "–", "none")


def test_a_branch_without_achievements_has_a_zero(college, principal):
    Achievement.objects.filter(project__isnull=False).delete()
    assert _cells(_figures(principal)["achievements"]) == [("CSE", "2", "mid"), ("ECE", "2", "mid"), ("ME", "0", "low")]
    Achievement.objects.all().delete()
    nothing = _figures(principal)["achievements"]
    assert (nothing.figure, nothing.cells) == ("", [])


def test_the_colleges_own_figure_takes_the_colour_of_its_band(college, principal):
    figures = _figures(principal)
    assert {key: f.tone for key, f in figures.items() if key != "signed_in"} == {
        "titled": "low",
        "first_milestone": "mid",
        "projects": "low",
        "milestones": "low",
        "marks": "mid",
        "trl": "low",
        "achievements": "",  # a count for the whole college: the bands are for one branch
    }


def test_unfinished_projects_are_no_alarm_before_the_final_submission_is_due(college, principal, semester):
    def completed():
        found = _figures(principal)["projects"]
        return found.figure, found.tone, _cells(found)

    def all_in(tone):
        return [("CSE", "0%", tone), ("ECE", "0%", tone), ("ME", "50%", tone)]

    assert completed() == ("20%", "low", all_in("low"))
    SemesterProject.objects.filter(pk=semester.pk).update(
        final_submission_deadline=timezone.now() + datetime.timedelta(days=30)
    )
    assert completed() == ("20%", "", all_in("none"))
    Project.objects.update(status=Project.Status.ACTIVE)
    assert completed() == ("", "", [])
    SemesterProject.objects.filter(pk=semester.pk).update(
        final_submission_deadline=timezone.now() - datetime.timedelta(days=1)
    )
    assert completed()[:2] == ("0%", "low")


def test_project_types_are_counted_once_for_the_college_the_most_common_first(college, principal):
    def types():
        scope = hod_scope.resolve_hod_scope(principal)
        return hod_results.by_branch(scope, hod.batches(scope))[1]

    assert types() == [("Application", 1), ("Type not set", 4)]
    Project.objects.filter(batch__in=[college["B"], college["P1"]]).update(project_type=Project.ProjectType.RESEARCH)
    assert types() == [("Research", 2), ("Application", 1), ("Type not set", 2)]


def test_a_figure_nobody_has_yet_is_empty(college, principal):
    Review.objects.update(expected_trl=None)
    trl = _figures(principal)["trl"]
    assert (trl.figure, trl.tone, trl.cells) == ("", "", [])


def test_more_branches_take_no_more_queries(college, principal):
    def queries(**params):
        scope = hod_scope.resolve_hod_scope(principal, params)
        rows = hod.batches(scope)
        with CaptureQueriesContext(connection) as caught:
            hod_results.by_branch(scope, rows)
        return len(caught)

    assert queries() == queries(branch=str(college["master"]["cse"].pk))


# ------------------------------------------------------------------ the first page


def show(client, user, role, url="/"):
    client.force_login(user)
    session = client.session
    session["active_role"] = role
    session.save()
    return client.get(url)


def _branch(code):
    return Branch.objects.get(code=code)


def _tiles(response):
    return [
        (line["label"], tile.numeral, tile.batches, tile.attention)
        for group in response.context["groups"]
        for line in group["lines"]
        for tile in line["tiles"]
    ]


def main(response):
    """The page's own words, without its menu."""
    page = response.content.decode().split("<main", 1)[1].split("</main>")[0]
    return " ".join(strip_tags(page.split(">", 1)[1]).split())


def test_first_page_leads_with_the_batches_that_need_attention(client, college, principal, semester):
    """CSE has A, B and P1; ECE has P2; ME has P2 and P3, which is completed. P2 counts in both its branches and once
    in the college's number."""
    college["hod_a"].faculty.user.__class__.objects.filter(pk=college["hod_a"].faculty.user_id).update(
        phone="9848022338"
    )
    response = show(client, principal, roles.PRINCIPAL)
    html, words = response.content.decode(), main(response)
    assert words.startswith("Dashboard 4 branches · 2 Sections Batches needing attention 4 of 5 3/3 Computer Science")
    assert "1/1 Electronics Dr. HoD A 9848022338 1/2 Mechanical Engineering No HoD Progress and results" in words
    assert "Quantum Computing" not in words  # a branch without Sections has nothing to open
    link = f"{reverse('dashboard:branch', args=[_branch('CSE').pk])}?semester={semester.pk}"
    assert f'href="{link}"' in html and html.count('href="tel:9848022338"') == 2
    assert "Print" not in html and "Excel" not in html


def test_the_branch_with_most_to_attend_to_comes_first(client, college, principal):
    def order():
        rows = show(client, principal, roles.PRINCIPAL).context["branches"]
        return [(row.branch.code, row.attention) for row in rows]

    assert order() == [("CSE", 3), ("ECE", 1), ("ME", 1)]
    ended = Project.objects.filter(batch__in=[college["A"], college["B"], college["P1"]])
    ended.update(status=Project.Status.COMPLETED)
    assert order() == [("ECE", 1), ("ME", 1), ("CSE", 0)]


def test_first_page_says_when_no_batch_needs_attention(client, college, principal):
    Project.objects.update(status=Project.Status.COMPLETED)
    words = main(show(client, principal, roles.PRINCIPAL))
    assert "Batches needing attention 0 of 5" in words and "0/3 Computer Science" in words


def test_a_branch_with_sections_but_no_batches_says_so(client, college, principal, semester, make_student):
    make_student("22QC001", section="I", branch="me")
    student = Student.objects.get(roll_number="22QC001")
    Student.objects.filter(pk=student.pk).update(branch=_branch("QCE"))
    batches.assign_mentor(
        college["head"],
        semester,
        college["master"]["years"][4],
        _branch("QCE"),
        college["master"]["sections"]["I"],
        college["kumar"].faculty,
    )
    assert " 0 Quantum Computing No HoD " in main(show(client, principal, roles.PRINCIPAL))


def test_first_page_holds_names_labels_and_numbers_only(client, college, principal, semester):
    """A golden page below the branches: whatever is added to it must be added here, so no sentence slips in."""
    response = show(client, principal, roles.PRINCIPAL)
    signed_in = hod_results.share(1, Student.objects.filter(status=Student.Status.ACTIVE).count())
    assert main(response).partition(" No HoD ")[2] == " ".join(
        [
            "Progress and results College CSE ECE ME",
            f"Students signed in {signed_in}% 0% 33% 0%",
            "Projects with a title 40% 33% 100% 50%",
            "First milestone completed 60% 33% 100% 100%",
            "Projects completed 20% 0% 0% 50%",
            "Milestones completed 27% 11% 33% 50%",
            "Average marks 61 75 0 50",
            "Target TRL reached 40% 33% 100% 50%",
            "Achievements 4 2 3 1",
            "Project types 1 Application 4 Type not set",
        ]
    )
    link = f"{reverse('dashboard:branch', args=[_branch('ME').pk])}?semester={semester.pk}"
    assert f'<a href="{link}" title="Mechanical Engineering">ME</a>' in response.content.decode()


def test_a_figure_nobody_has_yet_keeps_its_place(client, college, principal):
    Review.objects.update(expected_trl=None)
    assert "Average marks 61 75 0 50 Target TRL reached – Achievements 4 2 3 1" in main(
        show(client, principal, roles.PRINCIPAL)
    )
    Achievement.objects.all().delete()
    assert "Target TRL reached – Achievements – Project types" in main(client.get("/"))


def test_first_page_queries_do_not_grow_with_batches(client, college, principal, semester, make_student):
    show(client, principal, roles.PRINCIPAL)

    def count():
        with CaptureQueriesContext(connection) as caught:
            assert client.get("/").status_code == 200
        return len(caught)

    small = count()
    master, rolls = college["master"], [f"22EC2{n:02d}" for n in range(1, 7)]
    for roll in rolls:
        make_student(roll, section="I", branch="ece")
    batches.assign_mentor(
        college["head"], semester, master["years"][4], master["ece"], master["sections"]["I"], college["kumar"].faculty
    )
    offering = SectionOffering.objects.get(semester=semester, branch=master["ece"])
    batches.sync_enrollments(offering)
    for number, pair in enumerate((rolls[0:2], rolls[2:4], rolls[4:6]), 1):
        ids = enrollment_ids(offering, *pair)
        batches.create_batch(college["kumar"], offering, number, ids, ids[0])
    assert count() <= small + 2


def test_first_page_before_any_batch_and_without_a_semester_says_so(client, principal, semester):
    assert main(show(client, principal, roles.PRINCIPAL)) == "Dashboard No Sections"
    SemesterProject.objects.update(status=SemesterProject.Status.CONFIGURATION)
    html = client.get("/").content.decode()
    assert "No active or completed semester is available in 2026–27." in html and "hod-results" not in html
    type(semester.academic_year).objects.update(status="CONFIGURATION")
    assert "No active academic year is currently running." in client.get("/").content.decode()


def test_the_semester_can_be_chosen_only_when_there_is_a_choice(client, college, principal, semester):
    cse = _branch("CSE").pk
    addresses = ["/", reverse("dashboard:branch", args=[cse]), f"{reverse('dashboard:hod_mentors')}?branch={cse}"]
    for url in addresses:
        assert 'id="hod-semester"' not in show(client, principal, roles.PRINCIPAL, url).content.decode()
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    second = semester.academic_year.semesters.get(semester_no=2)
    SemesterProject.objects.filter(pk=second.pk).update(status=SemesterProject.Status.ACTIVE)
    for url in addresses:
        assert 'id="hod-semester"' in client.get(url).content.decode(), url
    old = client.get("/", {"semester": semester.pk})
    assert "Batches needing attention 0 of 5" in main(old)  # nothing is due once a semester has ended
    assert f'href="{addresses[1]}?semester={semester.pk}"' in old.content.decode()
    # the picker on the Mentors tab keeps the branch
    assert f'<input type="hidden" name="branch" value="{cse}">' in client.get(addresses[2]).content.decode()


# ------------------------------------------------------------------ one branch, as its HoD sees it


def test_a_branch_opens_as_its_hod_sees_it(client, college, principal):
    ece = _branch("ECE")
    mine = show(client, principal, roles.PRINCIPAL, reverse("dashboard:branch", args=[ece.pk]))
    html = mine.content.decode()
    theirs = show(client, college["hod_a"].user, roles.HOD, f"/?branch={ece.pk}")
    assert _tiles(mine) == _tiles(theirs) and _tiles(mine)
    assert [(c.title, c.figure, c.lines) for c in mine.context["results"]] == [
        (c.title, c.figure, c.lines) for c in theirs.context["results"]
    ]
    assert '<h1 class="page-title">Electronics</h1>' in html and "‹ Dashboard" in html
    assert "Dr. HoD A" in html and "Excel" not in html
    assert "Excel" in theirs.content.decode()
    # what needs attention comes before the figures, and is said once
    assert "Batches needing attention 1 of 1 IV Year" in main(mine)
    assert html.index("Batches needing attention") < html.index("Projects completed")
    assert "Red number" not in html and "Red number: Batches needing attention" in theirs.content.decode()


def test_a_branch_names_its_hod_or_says_there_is_none(client, college, principal):
    person = college["hod_a"].faculty.user
    type(person).objects.filter(pk=person.pk).update(phone="9848022338")
    cse, me = (reverse("dashboard:branch", args=[_branch(code).pk]) for code in ("CSE", "ME"))
    html = show(client, principal, roles.PRINCIPAL, cse).content.decode()
    assert "HoD Dr. HoD A" in " ".join(strip_tags(html).split()) and 'href="tel:9848022338"' in html
    assert "Mechanical Engineering No HoD · 1 Section" in main(client.get(me))


@pytest.mark.parametrize("code", ["QCE", "OLD"])
def test_a_branch_without_sections_says_so_and_a_closed_one_is_not_found(client, college, principal, code):
    if code == "OLD":
        Branch.objects.create(department=_branch("ME").department, code="OLD", name="Old branch", active=False)
    response = show(client, principal, roles.PRINCIPAL, reverse("dashboard:branch", args=[_branch(code).pk]))
    if code == "OLD":
        assert response.status_code == 404
    else:
        assert main(response).endswith("No Sections")


def test_only_the_principal_opens_a_branch_page(client, college):
    url = reverse("dashboard:branch", args=[_branch("CSE").pk])
    for user, role in (
        (college["hod_a"].user, roles.HOD),
        (college["head"], roles.HEAD),
        (college["admin"], roles.ADMIN),
    ):
        assert show(client, user, role, url).status_code == 404
    assert client.get(reverse("dashboard:branch", args=[99999])).status_code == 404


def test_a_branchs_mentors_are_a_tab_beside_its_sections(client, college, principal, semester):
    ece = _branch("ECE")
    sections = reverse("dashboard:branch", args=[ece.pk])
    mentors = f"{reverse('dashboard:hod_mentors')}?semester={semester.pk}&branch={ece.pk}"
    html = show(client, principal, roles.PRINCIPAL, sections).content.decode()
    assert f'href="{mentors.replace("&", "&amp;")}"' in html
    response = client.get(mentors)
    html = response.content.decode()
    theirs = show(client, college["hod_a"].user, roles.HOD, mentors)
    names = [p["faculty"].user.full_name for p in response.context["people"]]
    assert names == [p["faculty"].user.full_name for p in theirs.context["people"]] == ["Dr. Shared Mentor"]
    assert '<h1 class="page-title">Electronics</h1>' in html
    assert f'href="{sections}?semester={semester.pk}"' in html


def test_every_mentor_of_the_college_is_listed_without_a_branch(client, college, principal):
    response = show(client, principal, roles.PRINCIPAL, reverse("dashboard:hod_mentors"))
    html = response.content.decode()
    assert '<h1 class="page-title">Mentors</h1>' in html and "hod-tabs" not in html
    assert {p["faculty"].user.full_name for p in response.context["people"]} == {
        college["kumar"].full_name,
        college["menon"].full_name,
        "Dr. Shared Mentor",
        "Dr. ME Mentor",
    }


# ------------------------------------------------------------------ a Section and search


def test_a_section_shows_all_its_batches_and_leads_back_to_its_branch(client, college, principal, semester):
    url = reverse("dashboard:hod_section", args=[college["o"].pk])
    html = show(client, principal, roles.PRINCIPAL, url).content.decode()
    back = f"{reverse('dashboard:branch', args=[_branch('CSE').pk])}?semester={semester.pk}"
    assert f'<a href="{back}">‹ Computer Science</a>' in html
    assert "Excel" not in html and ">Print<" not in html
    assert ">Print<" in show(client, college["hod_a"].user, roles.HOD, url).content.decode()
    for name in ("xlsx", "print"):
        assert show(client, principal, roles.PRINCIPAL, f"{url}?format={name}").status_code == 403


def test_a_prime_section_opens_whole_and_leads_back_to_the_branch_it_was_opened_from(client, college, principal):
    ece, url = _branch("ECE"), reverse("dashboard:hod_section", args=[college["prime_offering"].pk])
    opened = show(client, principal, roles.PRINCIPAL, reverse("dashboard:branch", args=[ece.pk]))
    assert f'href="{url}?branch={ece.pk}"' in opened.content.decode()
    response = client.get(url, {"branch": ece.pk})
    html = response.content.decode()
    assert response.context["batch_count"] == 3 and "22ME103" in html and "22CS101" in html
    assert "‹ Electronics</a>" in html
    for odd in ({}, {"branch": "x"}, {"branch": 99999}):
        assert "‹ Dashboard</a>" in client.get(url, odd).content.decode()


def test_the_search_box_finds_anyone_in_the_college(client, college, principal):
    html = show(client, principal, roles.PRINCIPAL).content.decode()
    assert f'action="{reverse("dashboard:hod_search")}"' in html
    assert f'action="{reverse("projects:list")}"' not in html
    for text, found in (("22ME103", "22ME103"), ("smart irr", "Smart Irrigation"), ("me mentor", "Dr. ME Mentor")):
        assert found in client.get(reverse("dashboard:hod_search"), {"q": text}).content.decode()
