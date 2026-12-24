"""The Admin dashboard as a page: what waits, what is stuck, people's records, and where the college stands."""
# ruff: noqa: F811 (fixtures shared through admin_fixtures.py)

import datetime
import re

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.academics import services as academics
from apps.academics.models import Branch
from apps.accounts import services as accounts
from apps.accounts.models import User
from apps.batches import services
from apps.dashboard import admin_home, tasks
from apps.dashboard.tests.admin_fixtures import (  # noqa: F401
    admin,
    backup,
    full,
    make_batch,
    send_title,
    signed_in,
)
from apps.projects.models import Project

WAITING, STUCK = "waiting", "stuck"  # the two task lists


@pytest.fixture
def home(client, admin):
    """home() opens the dashboard as Admin and returns its HTML with single spaces."""
    client.force_login(admin)

    def _open():
        response = client.get("/")
        assert response.status_code == 200
        html = response.content.decode()
        return re.sub(r"\s+", " ", html[html.index('<main id="content"') : html.index("</main>")])

    return _open


def _text(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def _box(html, name):
    return re.search(rf'<section class="adm-box[^"]*" aria-labelledby="{name}-title">(.*?)</section>', html).group(1)


def _rows(html, which):
    """{what the row says: its HTML}"""
    found = re.findall(r'<li class="adm-task.*?</li>', _box(html, which))
    return {re.search(r"<b>(.*?)</b>", row).group(1): row for row in found}


def _shown(monkeypatch, *rows):
    """These rows, and only these, in the first list."""
    monkeypatch.setattr(admin_home, "attention", lambda *args: list(rows))


def test_the_heading_has_the_totals(home, full, make_student, make_faculty):
    make_student("22CS077", section="I", status="DETAINED")
    make_faculty("EMP1099", status="INACTIVE")
    Project.objects.filter(batch__number=1).update(title="Smart irrigation")
    signed_in(full["kumar"], full["menon"])
    User.objects.filter(pk=full["menon"].pk).update(last_login=timezone.now() - datetime.timedelta(days=8))
    html = home()
    heading = _text(html[: html.index("<section")])
    assert (
        "6 active students · 3 active faculty · 1 Section · 2 Batches · 1 project title"
        " · 2 people signed in within 7 days · Last backup 1 day ago"  # Kumar, and Admin just now
    ) in heading
    assert f'<a class="text-nowrap" href="{reverse("core:backups")}">Last backup 1 day ago</a>' in html


def test_between_semesters_the_heading_counts_people_only(home, make_student):
    make_student("22CS001")
    html = home()
    heading = _text(html[: html.index("<section")])
    assert "1 active student · 0 active faculty · 1 person signed in within 7 days · Last backup" in heading


def test_an_overdue_backup_is_made_from_its_row_and_leaves_the_heading(home, backup):
    backup(9)
    html = home()
    assert "Last backup" not in html
    form = re.search(rf'<form method="post" action="{reverse("core:backups")}"[^>]*>(.*?)</form>', html).group(1)
    assert 'name="next" value="/"' in form and "csrfmiddlewaretoken" in form
    row = re.search(r'<button type="submit" class="adm-task-link">(.*?)</button>', form).group(1)
    assert _text(row) == "9 Days since the last backup Back up now"


def test_what_waits_for_admin_comes_before_what_nobody_reported(home, full):
    html = home()
    assert html.index('id="waiting-title"') < html.index('id="stuck-title"')
    assert "Year without a coordinator" in _rows(html, WAITING)
    assert "Faculty who have never signed in" in _rows(html, STUCK)


def test_a_row_is_one_link_that_says_everything(home, full):
    row = _rows(home(), STUCK)["Faculty who have never signed in"]
    link = re.search(r'<li class="adm-task is-bad"> <a class="adm-task-link" href="([^"]+)">(.*?)</a>', row)
    assert link.group(1) == reverse("academics:faculty_list") + "?status=ACTIVE&amp;signin=never"
    assert _text(link.group(2)) == "3 Faculty who have never signed in 2 Batches are theirs Phone list"


def test_numbers_are_grouped_and_a_row_without_one_shows_a_mark(home, monkeypatch):
    _shown(
        monkeypatch,
        tasks.row("unassigned", 5795, "bad", "students without a Batch", "/batches/", "Assign"),
        tasks.row("head", None, "bad", "no Head of Projects is assigned", "/users/", "Choose"),
    )
    html = home()
    assert '<span class="adm-n">5,795</span>' in html and '<span class="adm-n" aria-hidden="true">!</span>' in html
    assert "No Head of Projects is assigned" in _rows(html, WAITING)


def test_a_row_that_opens_nothing_is_not_a_link(home, monkeypatch):
    _shown(monkeypatch, tasks.row("jobs", None, "bad", "the automatic jobs have stopped", "", "", "last run today"))
    row = _rows(home(), WAITING)["The automatic jobs have stopped"]
    assert "<a" not in row and "<button" not in row and 'class="btn' not in row
    assert "last run today" in row


def test_a_row_with_a_reminder_is_a_link_and_a_button_side_by_side(home, full):
    row = _rows(home(), STUCK)["Section whose Mentors have not finalised its Batches"]
    link, form = re.search(r"(<a .*?</a>) (<form.*?</form>)", row).groups()
    assert "focus=awaiting" in link and 'class="btn' not in link
    assert 'data-confirm="Remind 2 Mentors in APMS?"' in form and "confirm(" in form
    assert _text(form) == "Remind 2 Mentors"


def test_remind_comes_back_and_says_when(client, home, full):
    def row():
        return _rows(home(), STUCK)["Section whose Mentors have not finalised its Batches"]

    form = re.search(r"<form.*?</form>", row()).group()
    url = re.search(r'action="([^"]+)"', form).group(1).replace("&amp;", "&")
    sent = dict(re.findall(r'<input type="hidden" name="(action|next)" value="([^"]*)"', form))
    assert client.post(url, sent, follow=True).redirect_chain == [("/", 302)]
    assert "<form" not in row()
    assert _text(row()).endswith(f"2 Mentors reminded today at {timezone.localtime():%H:%M} Open")


def test_every_reminder_is_sent_by_the_button_that_offers_it(client, home, full):
    signed_in(full["kumar"], full["menon"])
    form = re.search(r"<form.*?</form>", _rows(home(), STUCK)["Batches waiting for their Mentor&#x27;s decision"])
    url = re.search(r'action="([^"]+)"', form.group()).group(1)
    sent = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', form.group()))
    assert url == reverse("dashboard:remind_mentors") and "action" not in sent
    assert client.post(url, {"next": sent["next"]}, follow=True).redirect_chain == [("/", 302)]
    assert "2 Mentors reminded today" in _rows(home(), STUCK)["Batches waiting for their Mentor&#x27;s decision"]


def test_nothing_waits_and_nothing_is_stuck(home, head, semester, tmp_path):
    signed_in(head)
    Branch.objects.update(active=False)
    (tmp_path / "jobs-last-run").touch()  # the automatic jobs have just run
    html = home()
    assert _text(_box(html, WAITING)) == "Waiting for Admin or the Head Nothing waits for Admin or the Head."
    assert _text(_box(html, STUCK)) == "Stuck, and nobody reported it Nothing is stuck."


def test_between_semesters_there_are_no_sections(home, make_student):
    make_student("22CS001")
    html = home()
    assert 'id="sections-title"' not in html and 'id="people-title"' in html and 'id="changes-title"' in html


def test_each_year_and_the_faculty_show_how_many_have_signed_in(home, master, section):
    signed_in(*[s.user for s in section["students"][:2]], section["kumar"])
    html = home()
    students, faculty = reverse("academics:student_list"), reverse("academics:faculty_list")
    links = {
        f"{students}?year={master['years'][4].pk}&amp;status=ACTIVE&amp;signin=never": ("IV Year 2 of 7", "28.6"),
        f"{faculty}?status=ACTIVE&amp;signin=never": ("Faculty 1 of 3", "33.3"),
    }
    for link, (words, share) in links.items():
        row = re.search(rf'<li><a class="adm-bar-link" href="{re.escape(link)}">(.*?)</a>', html).group(1)
        assert _text(row) == words and f'style="width:{share}%"' in row


def test_a_year_where_nobody_has_signed_in_has_an_empty_bar(home, section):
    row = re.search(r'<a class="adm-bar-link".*?</a>', home()).group()
    assert "0 of 7" in _text(row) and '<span class="adm-bar" aria-hidden="true"></span>' in row


def test_what_waits_on_the_mentors_is_read_once(admin, full):
    """The second list and the Mentors block both show it."""
    send_title(full["offering"].batches.get(number=1))
    with CaptureQueriesContext(connection) as queries:
        admin_home.context(admin)
    read = [q["sql"] for q in queries if q["sql"].startswith('SELECT "projects_problemsubmission"')]
    assert len(read) == 1


def test_the_blocks_come_in_the_order_of_their_use(home, section):
    titles = re.findall(r"<h2[^>]*>(.*?)</h2>", home())
    assert titles == [
        "Waiting for Admin or the Head",
        "Stuck, and nobody reported it",
        "People",
        "Recent changes",
        "HoDs and coordinators",
        "Missing from records",
        "Sections",
        "Mentors",
    ]


def test_the_search_works_without_javascript(client, home, section):
    form = re.search(r'<form class="adm-find"[^>]*>(.*?)</form>', home())
    assert f'action="{reverse("accounts:user_list")}"' in form.group(0)
    assert f'data-find="{reverse("dashboard:find_person")}"' in form.group(0)
    sent = dict(re.findall(r'<input type="hidden" name="(\w+)" value="(\w*)"', form.group(1)))
    assert 'name="q"' in form.group(1)
    page = client.get(reverse("accounts:user_list"), {**sent, "q": "22CS001"}).context["page"]
    assert [u.login_id for u in page] == ["22CS001"]  # students too, not only staff


def test_every_section_is_a_link_with_its_status(home, section):
    html = home()
    assert (
        'title="CSE II: 6 students without a Batch" aria-label="IV Year · CSE · Section II: 6 students without a Batch"'
        in html
    )
    assert "IV Year · CSE · Section I: no mentor" in html


def test_the_last_eight_changes(home, admin, make_student):
    for n in range(1, 11):
        # Two kinds by turns: the same change several times in a row shares one line.
        student = make_student(f"22CS0{n:02d}")
        if n % 2:
            academics.change_student_status(admin, student, "DETAINED")
        else:
            accounts.reset_password(admin, student.user, "Fresh-Start-2026")
    box = _box(home(), "changes")
    lines = [_text(line) for line in re.findall(r"<li>.*?</li>", box)]
    assert len(lines) == 8
    assert lines[0] == f"Password reset 22CS010 · Admin Office {timezone.localtime():%H:%M}"
    assert reverse("audit:log") in box


def test_no_changes_yet(home):
    assert "No changes yet." in home()


def test_what_left_the_page(home, section, make_user):
    make_user("U1", must_change_password=True)
    text = _text(home())
    for gone in ("Academic Year", "default password", "Recent Activity", "Users Who Have", "Needs your attention"):
        assert gone not in text


def test_a_larger_college_costs_no_more_queries(home, admin, master, section, head, make_student, make_faculty):
    def grow(n, branch, label):
        """One more Section with two students in a Batch and a Mentor, and one more password reset."""
        students = [make_student(f"22{branch}3{n}{k}", branch=branch, section=label) for k in range(2)]
        accounts.reset_password(admin, students[0].user, "Fresh-Start-2026")
        cohort = (section["offering"].semester, master["years"][4], master[branch], master["sections"][label])
        duty = services.assign_mentor(head, *cohort, make_faculty(f"EMP13{n}"))
        services.sync_enrollments(duty.offering)
        ids = list(duty.offering.enrollments.values_list("pk", flat=True))
        services.create_batch(duty.faculty.user, duty.offering, 1, ids, ids[0])
        signed_in(duty.faculty.user)

    def cost():
        with CaptureQueriesContext(connection) as queries:
            home()
        return len(queries)

    grow(0, "cse", "I")
    home()  # the first visit also reads the session
    few = cost()
    for n, (branch, label) in enumerate([("cse", "III"), ("ece", "I"), ("ece", "II"), ("ece", "III")], 1):
        grow(n, branch, label)
    assert cost() == few
