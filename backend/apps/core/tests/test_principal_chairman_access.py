"""What the Principal's and the Chairman's logins reach, address by address (BR-345, BR-346)."""

import re
from html import unescape

import pytest
from django.apps import apps as installed
from django.core.management.color import no_style
from django.db import connection
from django.test import Client
from django.urls import resolve, reverse

from apps.academics.models import Student
from apps.achievements.models import Achievement
from apps.announcements import services as announcements
from apps.announcements.models import Target
from apps.core import permissions, roles
from apps.core.permissions import can
from apps.core.tests.test_lockdown import every_route, fill
from apps.dashboard.tests.test_dashboards import run  # noqa: F401  (fixture)
from apps.dashboard.tests.test_hod_project_page import _files_of_one_project
from apps.feedback import services as feedback
from apps.help.models import Article
from apps.notifications.models import Notification
from apps.projects.models import DiscussionPost, ProgressLog
from apps.results import services as results
from apps.saved.models import Shortlist

pytestmark = pytest.mark.usefixtures("ids_from_one", "file_root", "feedback_on")
WAYS = ("download", "view", "preview")

# The rules that let each login in. A new rule for "every role" must say here what the two may do.
RULES = {
    roles.PRINCIPAL: {
        "achievement.view",
        "chairman.view",
        "discussion.view",
        "feedback.comment",
        "feedback.submit",
        "feedback.view",
        "feedback.withdraw",
        "file.download",
        "help.view",
        "hod.view",
        "progress.view",
        "project.view",
        "ranking.view",
        "report.project_analytics",
        "report.project_common",
        "report.project_titles",
        "workspace.view",
    },
    roles.CHAIRMAN: {
        "achievement.view",
        "chairman.view",
        "discussion.view",
        "file.download",
        "progress.view",
        "project.view",
        "report.project_common",
        "workspace.view",
    },
}
OWN_PAGES = {"healthz", "accounts:login", "accounts:logout", "accounts:password_change", "accounts:profile"}
CHAIRMANS_PAGES = {
    "dashboard:home",
    "dashboard:chairman",
    "dashboard:chairman_projects",
    "dashboard:chairman_project",
    "reports:project_reports",
}
# The documents on a project's page, in the viewer or as a download. File 1 belongs to a project with a title.
CHAIRMANS_FILES = {"files:download", "files:preview", "files:preview_content", "files:view"}
# Pages that open for the Principal. Everything else is refused or not found, or leads elsewhere.
PRINCIPAL_READS = {
    "healthz",
    "accounts:password_change",
    "accounts:profile",
    "achievements:detail",
    "announcements:detail",
    "announcements:list",
    "core:not_built",
    "dashboard:branch",
    "dashboard:chairman",
    "dashboard:chairman_project",
    "dashboard:chairman_projects",
    "dashboard:hod_mentors",
    "dashboard:hod_search",
    "dashboard:hod_section",
    "dashboard:home",
    "feedback:create",
    "feedback:detail",
    "feedback:list",
    "files:download",
    "files:preview",
    "files:view",
    "help:detail",
    "help:list",
    "notifications:list",
    "projects:detail",
    "projects:list",
    "rankings:index",
    "reports:project_report",
    "reports:project_reports",
    "reports:titles",
    "saved:add_to_shortlist",
    "saved:bookmarks",
    "saved:following",
    "saved:people_search",
    "saved:shortlist",
    "saved:shortlist_edit",
    "saved:shortlist_new",
    "saved:shortlists",
}
# Forms the Principal may send: their own account, feedback, notifications and saved projects.
PRINCIPAL_SENDS = ("accounts:", "feedback:", "notifications:", "saved:")
TABS = ("overview", "problem", "milestones", "progress", "discussion", "reviews", "final", "achievements")
PRINTOUTS = re.compile(r"format=(xlsx|print)|export=(xlsx|print)|/print/")


@pytest.fixture
def ids_from_one(db):
    """Every table counts from 1 again, as SQLite does by itself: PostgreSQL goes on counting from test to test."""
    with connection.cursor() as cursor:
        for statement in connection.ops.sequence_reset_sql(no_style(), installed.get_models(include_auto_created=True)):
            cursor.execute(statement)


@pytest.fixture
def feedback_on(settings):
    settings.APMS_FEEDBACK_ENABLED = True


@pytest.fixture
def college(run, semester, make_user, head):  # noqa: F811
    """One of everything a page can be about, each with id 1, and a released review."""
    _files_of_one_project(run, semester)
    project = run["b1"].project
    type(project).objects.filter(pk=project.pk).update(title="Smart Irrigation")
    log = ProgressLog.objects.create(project=project, mentor=run["kumar"].faculty, work_completed="x", pending_work="y")
    DiscussionPost.objects.create(project=project, author=run["kumar"], text="Good work")
    leaders = {role: make_user(role, roles=[role], full_name=f"Dr. {role.title()}") for role in roles.LEADERS}
    announcements.save(head, None, title="Holiday", message="Friday", targets=[(Target.Kind.ALL, None, None)])
    Article.objects.create(title="Start", body="Text", status="PUBLISHED", for_everyone=True, written_by=head)
    principal = leaders[roles.PRINCIPAL]
    Shortlist.objects.create(owner=principal, name="Best ones")
    feedback.create(
        principal,
        kind="BUG",
        title="The page is slow",
        body="Opening the first page took a long while.",
        page_path="/",
        active_role=roles.PRINCIPAL,
        user_agent="",
    )
    return {**run, **leaders, "log": log}


@pytest.fixture
def released(college):
    from apps.results.tests.test_results_rankings import evaluate_all

    evaluate_all(college)
    results.release(college["head"], college["r1"], college["o"])
    return college


def addresses():
    """{name of the view: an address of it}, for every address but Django's own admin."""
    paths = {fill(route) for route in every_route()}
    found = {resolve(path).view_name: path for path in paths}
    found["reports:project_report"] = reverse("reports:project_report", args=["profile"])
    return {name: path for name, path in found.items() if not name.startswith("admin:")}


def signed_in(user):
    client = Client(raise_request_exception=False)
    client.force_login(user)
    return client


def test_exactly_these_rules_let_them_in():
    rules = permissions._REGISTRY.items()
    assert {role: {name for name, rule in rules if role in rule.roles} for role in roles.LEADERS} == RULES


def test_the_chairman_opens_a_few_pages_and_nothing_else(college):
    client = signed_in(college[roles.CHAIRMAN])
    allowed = OWN_PAGES | CHAIRMANS_PAGES | CHAIRMANS_FILES
    paths = addresses()
    assert len(paths) > 200 and allowed <= set(paths)
    assert {client.get(paths[name]).status_code for name in CHAIRMANS_PAGES} == {200}
    assert {name: client.get(paths[name]).status_code for name in CHAIRMANS_FILES} == {
        "files:download": 200,
        "files:preview": 200,
        "files:preview_content": 404,  # this one is no PDF or picture
        "files:view": 200,
    }
    for name, path in sorted(paths.items()):
        if name in allowed:
            continue
        for response in (client.get(path), client.post(path)):
            assert response.status_code == 403, (name, response.status_code)
            assert "You do not have access to this page." in response.content.decode(), name
    for path in ("/django-admin/", "/django-admin/login/", "/django-admin/accounts/user/"):
        assert client.get(path).status_code == 403


def test_the_principal_opens_these_pages_and_no_others(released):
    client = signed_in(released[roles.PRINCIPAL])
    answers = {name: client.get(path).status_code for name, path in addresses().items() if name != "accounts:logout"}
    assert {name for name, status in answers.items() if status == 200} == PRINCIPAL_READS
    assert not {name: status for name, status in answers.items() if status >= 500}


def test_the_chairman_opens_the_same_files_of_any_project_as_the_principal(run, semester, make_user):  # noqa: F811
    files = _files_of_one_project(run, semester)  # of a project without a title
    clients = [signed_in(make_user(role, roles=[role])) for role in roles.LEADERS]

    def opened():
        """The areas whose file opens; the viewer, the preview and the download agree."""
        found = []
        for client in clients:
            answers = {
                area: {client.get(reverse(f"files:{way}", args=[record.pk])).status_code for way in WAYS}
                for area, record in files.items()
            }
            assert all(status in ({200}, {403}) for status in answers.values()), answers
            found.append({area for area, status in answers.items() if status == {200}})
        assert found[0] == found[1]
        return found[0]

    assert opened() == set(files)
    # A semester that has not started is open to neither.
    type(semester).objects.filter(pk=semester.pk).update(status="CONFIGURATION")
    assert opened() == set()


def leads_to(html):
    """The addresses of APMS a page leads to: its links and the forms that only ask."""
    found = re.findall(r'<a [^>]*href="(/[^"]*)"', html)
    found += re.findall(r'<form method="get"[^>]* action="(/[^"]*)"', html)
    return {unescape(path).partition("#")[0] for path in found}


def follow_links(client):
    """{address: status} of every page reached from the first one by its links. Addresses that differ only in the
    values of their query are one page."""
    waiting, answers, seen = ["/"], {}, set()
    while waiting:
        path = waiting.pop()
        place, _, query = path.partition("?")
        page = resolve(place).view_name, resolve(place).kwargs.get("pk"), re.sub("=[^&]*", "", query)
        if page in seen:
            continue
        seen.add(page)
        response = client.get(path)
        answers[path] = response.status_code
        if response.status_code == 200 and "text/html" in response["Content-Type"]:
            waiting += leads_to(response.content.decode())
    return answers


def test_every_link_the_chairman_sees_opens(college):
    answers = follow_links(signed_in(college[roles.CHAIRMAN]))
    assert set(answers.values()) == {200}, answers
    names = {resolve(path.partition("?")[0]).view_name for path in answers}
    own = {"accounts:profile", "accounts:password_change", "files:view"}
    assert names == CHAIRMANS_PAGES - {"dashboard:chairman"} | own


def test_every_link_the_principal_sees_opens(released):
    answers = follow_links(signed_in(released[roles.PRINCIPAL]))
    assert not {path: status for path, status in answers.items() if status not in (200, 302)}
    names = {resolve(path.partition("?")[0]).view_name for path in answers}
    assert {"projects:list", "projects:detail", "rankings:index", "reports:titles"} <= names
    assert not {name for name in names if name.startswith("dashboard:chairman")}


def test_the_chairmans_top_bar_has_only_the_account(college):
    html = signed_in(college[roles.CHAIRMAN]).get("/").content.decode()
    bar = html[html.index("<header") : html.index("</header>")]
    assert leads_to(bar) == {reverse("accounts:profile"), reverse("accounts:password_change")}
    assert "Sign out" in bar and "<input" not in bar.replace('<input type="hidden" name="csrfmiddlewaretoken"', "")
    assert 'data-bs-target="#assistant"' not in html and "data-updates-open" not in html


def everything():
    """Every row of every table, but for what a visit itself leaves behind."""
    left = {"sessions.session", "accounts.user", "announcements.read", "assistant.assistantsettings"}
    models = [m for m in installed.get_models(include_auto_created=True) if m._meta.label_lower not in left]
    return {m._meta.label_lower: sorted(map(repr, m.objects.values_list())) for m in models}


def test_a_form_sent_to_any_address_changes_nothing(college):
    client, before = signed_in(college[roles.PRINCIPAL]), everything()
    for name, path in addresses().items():
        if not name.startswith(PRINCIPAL_SENDS):
            client.post(path, {"name": "x", "title": "Changed", "student": 1, "faculty": 1, "mentor": 1, "reason": "x"})
    assert everything() == before


def test_no_form_of_a_project_page_works_for_the_principal(college):
    from apps.projects import problem_views

    project, log = college["b1"].project, college["log"]
    client, before = signed_in(college[roles.PRINCIPAL]), everything()
    data = {
        "progress": project.milestones.first().pk,
        "log": log.pk,
        "level": 5,
        "text": "The Principal was here",
        "title": "Changed",
        "new_deadline": "2099-01-01",
        "reason": "x",
        "note": "x",
        "comment": "x",
        "remarks": "x",
    }
    forms = ["profile", "approve_up_to", "approve_milestone", "revoke_milestone", "note", "extend", "trl"]
    forms += ["add_progress", "edit_progress", "correct_attendance", "withdraw_progress", "comment", "post", "venue"]
    sent = [("overview", action) for action in [*forms, *sorted(problem_views.ACTIONS)]]
    sent += [(tab, action) for tab in TABS for action in ("upload", "send_back", "approve", "withdraw")]
    url = reverse("projects:detail", args=[project.pk])
    for tab, action in sent:
        response = client.post(f"{url}?tab={tab}", {**data, "action": action})
        assert response.status_code == 302 and response["Location"].startswith(f"{url}?tab="), (tab, action)
    assert everything() == before
    assert "Read-only access." in client.get(url).content.decode()


@pytest.mark.parametrize("role", roles.LEADERS)
def test_no_address_hands_them_a_file_or_a_printout(released, role):
    client = signed_in(released[role])
    for name, path in sorted(addresses().items()):
        if name == "accounts:logout" or name.startswith("files:"):
            continue
        for kind in ("xlsx", "print"):
            response = client.get(f"{path}?report=batches&format={kind}&export={kind}")
            assert "spreadsheet" not in response.get("Content-Type", ""), (name, kind)
            assert "Content-Disposition" not in response, (name, kind)
            if response.status_code == 200:
                assert "window.print()" not in response.content.decode(), (name, kind)


def test_no_page_offers_them_an_export(released):
    client = signed_in(released[roles.PRINCIPAL])
    paths = [path for name, path in addresses().items() if name in PRINCIPAL_READS and not name.startswith("files:")]
    for path in paths:
        assert not PRINTOUTS.search(client.get(path).content.decode()), path


def test_an_announcement_to_everyone_reaches_the_principal_only(college):
    told = Notification.objects.filter(notification_type="announcement").values_list("user__login_id", flat=True)
    assert roles.PRINCIPAL in told and roles.CHAIRMAN not in told


def test_both_see_the_projects_of_every_branch(college, make_student):
    project = college["b1"].project
    stranger = make_student("22EC001", branch="ece")
    from apps.batches import hod_scope

    for role in roles.LEADERS:
        leader = college[role]
        for action in ("project.view", "progress.view", "discussion.view", "workspace.view"):
            assert can(leader, action, project), (role, action)
        assert hod_scope.permits_student(leader, college["b1"].leader)
        assert not hod_scope.permits_student(leader, stranger)  # in no Batch
    assert Achievement.objects.count() == 1 and Student.objects.exists()
