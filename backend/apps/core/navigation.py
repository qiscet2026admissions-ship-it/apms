"""Sidebar navigation per role (Interface Design Model §54).

Items reference URL names. Items whose view does not exist yet are shown
disabled, so the menu fills in as each implementation step adds its pages.
"""

from dataclasses import dataclass, field
from urllib.parse import urlencode

from django.conf import settings
from django.urls import NoReverseMatch, reverse
from django.utils.http import url_has_allowed_host_and_scheme

from . import roles


def safe_next(request):
    """The `next` address to return to after saving, or "" when there is none or it is on another site."""
    target = request.POST.get("next") or request.GET.get("next") or ""
    ok = url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return target if ok else ""


@dataclass
class NavItem:
    label: str
    icon: str = ""
    url_name: str = ""
    children: list["NavItem"] = field(default_factory=list)
    group: str = ""
    quiet: bool = False


def _i(label, icon, url_name=""):
    return NavItem(label, icon, url_name)


def _quiet(label, icon, url_name):
    """A side task: last in its group, and drawn lighter than the academic menu."""
    return NavItem(label, icon, url_name, quiet=True)


def _g(group, *items):
    """A labelled group of menu items; the sidebar prints the label once, above its first item."""
    for item in items:
        item.group = group
    return list(items)


def _grouped(groups):
    """Children of one menu entry, with a group label above each run."""
    children = []
    for group, items in groups:
        for item in items:
            item.group = group
            children.append(item)
    return children


def _academic_operations():
    """The academic pages a standalone Admin can already open, under one entry."""
    return NavItem(
        "Academic operations",
        "briefcase",
        "",
        children=_grouped(
            (
                (
                    "Set up",
                    [
                        _i("Semester Setup", "", "years:semester_setup"),
                        _i("Mentors", "", "batches:mentor_assignment"),
                        _i("Coordinators", "", "batches:coordinators"),
                    ],
                ),
                (
                    "Batches and projects",
                    [
                        _i("Batches", "", "batches:formation"),
                        _i("Projects", "", "projects:list"),
                    ],
                ),
                (
                    "Reviews",
                    [
                        _i("Reviews & Rubrics", "", "reviews:list"),
                        _i("Sessions", "", "reviews:sessions"),
                        _i("Reviewers", "", "reviews:reviewer_assignment"),
                    ],
                ),
                (
                    "Follow up",
                    [
                        _i("Results", "", "results:release"),
                        _i("Issues", "", "disputes:list"),
                        _i("Rankings", "", "rankings:index"),
                    ],
                ),
            )
        ),
    )


NAV = {
    roles.ADMIN: [
        _i("Dashboard", "layout-dashboard", "dashboard:home"),
        _academic_operations(),
        *_g(
            "People",
            _i("All Users", "users", "accounts:user_list"),
            _i("Heads of Department", "building-arch", "accounts:hod_list"),
            _i("Students", "school", "academics:student_list"),
            _i("Student Photos", "photo", "academics:photos"),
            _i("Faculty", "user-check", "academics:faculty_list"),
            _i("Import Users", "file-import", "academics:import"),
        ),
        *_g(
            "Academics",
            _i("Academic Master Data", "building", "academics:master_data"),
            _i("Promote Students", "arrow-right", "academics:promotion"),
            _i("Academic Years", "calendar-event", "years:list"),
        ),
        *_g(
            "Records",
            _i("Achievements", "award", "achievements:list"),
            _i("Reports", "file-report", "reports:index"),
            _i("Project Reports", "chart-bar", "reports:project_reports"),
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Saved Projects", "bookmark", "saved:bookmarks"),
            _i("Announcements", "speakerphone", "announcements:list"),
            _i("Resources", "books", "resources:list"),
            _i("Questions", "messages", "questions:list"),
        ),
        *_g(
            "System",
            _i("Audit Log", "history", "audit:log"),
            _i("Backups", "database-export", "core:backups"),
            _i("Emergency lockdown", "lock", "core:lockdown"),
            _i("Ask Settings", "message-chatbot", "assistant:manage"),
            _i("Feedback", "bug", "feedback:list"),
            _quiet("Project rooms", "building-warehouse", "stock:dashboard"),
            _i("Help", "help", "help:list"),
        ),
    ],
    roles.HEAD: [
        _i("Dashboard", "layout-dashboard", "dashboard:home"),
        *_g(
            "Set up",
            _i("Academic Year", "calendar-event", "years:list"),
            _i("Semester Setup", "settings", "years:semester_setup"),
            _i("Mentors", "user-check", "batches:mentor_assignment"),
            _i("Coordinators", "users", "batches:coordinators"),
            _i("Heads of Department", "building-arch", "accounts:hod_list"),
            _i("Batches", "users-group", "batches:formation"),
        ),
        *_g(
            "Reviews",
            _i("Reviews & Rubrics", "presentation", "reviews:list"),
            _i("Sessions", "calendar-time", "reviews:sessions"),
            _i("Reviewers", "user-search", "reviews:reviewer_assignment"),
            _i("Results", "report-analytics", "results:release"),
        ),
        *_g(
            "Track",
            _i("Issues", "alert-triangle", "disputes:list"),
            _i("Rankings", "trophy", "rankings:index"),
            _i("Achievements", "award", "achievements:list"),
        ),
        *_g(
            "Share",
            _i("Reports", "file-report", "reports:index"),
            _i("Project Reports", "chart-bar", "reports:project_reports"),
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Saved Projects", "bookmark", "saved:bookmarks"),
            _i("Announcements", "speakerphone", "announcements:list"),
            _i("Resources", "books", "resources:list"),
            _i("Questions", "messages", "questions:list"),
            _i("Feedback", "bug", "feedback:list"),
            _quiet("Project rooms", "building-warehouse", "stock:dashboard"),
            _i("Help", "help", "help:list"),
        ),
    ],
    roles.HOD: [
        _i("Dashboard", "layout-dashboard", "dashboard:home"),
        _i("Register events", "award", "achievements:outside"),
        _i("Project Reports", "chart-bar", "reports:project_reports"),
        _i("Saved Projects", "bookmark", "saved:bookmarks"),
        _i("Search", "search", "dashboard:hod_search"),  # phones have no top-bar search box
        _i("Announcements", "speakerphone", "announcements:list"),
        _i("Feedback", "bug", "feedback:list"),
        _i("Help", "help", "help:list"),
    ],
    roles.MENTOR: [
        _i("Dashboard", "layout-dashboard", "dashboard:home"),
        *_g(
            "My work",
            _i("Form Batches", "users-group", "batches:formation"),
            _i("My Batches", "folders", "projects:list"),
            _i("Reset student password", "key", "accounts:mentor_password_lookup"),
            _i("Pending approvals", "inbox", "projects:inbox"),
            _i("Deliverables", "file-report", "reports:deliverables"),
            _i("Project Reports", "chart-bar", "reports:project_reports"),
            _i("Reviews", "presentation", "reviews:list"),
            _i("Sessions", "calendar-time", "reviews:sessions"),
            _i("Reviewers", "user-search", "reviews:reviewer_assignment"),
            _i("Evaluations", "clipboard-check", "evaluations:list"),
            _i("Issues", "alert-triangle", "disputes:list"),
        ),
        *_g(
            "Explore",
            _i("Rankings", "trophy", "rankings:index"),
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Saved Projects", "bookmark", "saved:bookmarks"),
            _i("Achievements", "award", "achievements:list"),
            _i("Announcements", "speakerphone", "announcements:list"),
            _i("Resources", "books", "resources:list"),
            _i("Questions", "messages", "questions:list"),
            _i("Feedback", "bug", "feedback:list"),
            _quiet("Project rooms", "building-warehouse", "stock:dashboard"),
            _i("Help", "help", "help:list"),
        ),
    ],
    roles.REVIEWER: [
        _i("Dashboard", "layout-dashboard", "dashboard:home"),
        *_g(
            "My work",
            _i("Assigned Reviews", "presentation", "reviews:list"),
            _i("Assigned Batches", "folders", "projects:list"),
            _i("Evaluations", "clipboard-check", "evaluations:list"),
            _i("Project Reports", "chart-bar", "reports:project_reports"),
            _i("Issues", "alert-triangle", "disputes:list"),
        ),
        *_g(
            "Explore",
            _i("Rankings", "trophy", "rankings:index"),
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Saved Projects", "bookmark", "saved:bookmarks"),
            _i("Announcements", "speakerphone", "announcements:list"),
            _i("Questions", "messages", "questions:list"),
            _i("Feedback", "bug", "feedback:list"),
            _i("Help", "help", "help:list"),
        ),
    ],
    roles.STUDENT: [
        _i("Dashboard", "layout-dashboard", "dashboard:home"),
        _i("My Project", "folders", "projects:mine"),
        _i("Rankings", "trophy", "rankings:index"),
        _i("Project Titles", "list-details", "reports:titles"),
        _i("Saved Projects", "bookmark", "saved:bookmarks"),
        _i("Achievements", "award", "achievements:list"),
        _i("Announcements", "speakerphone", "announcements:list"),
        _i("Resources", "books", "resources:list"),
        _i("Questions", "messages", "questions:list"),
        _i("Feedback", "bug", "feedback:list"),
        _i("Help", "help", "help:list"),
    ],
}


def _resolve(item):
    available = False
    href = None
    if item.url_name:
        try:
            href = reverse(item.url_name)
            available = True
        except NoReverseMatch:
            # Not built yet: link to a placeholder that says when it will be.
            href = reverse("core:not_built") + "?" + urlencode({"page": item.label})
    children = [_resolve(c) for c in item.children]
    return {
        "label": item.label,
        "icon": item.icon,
        "group": item.group,
        "quiet": item.quiet,
        "href": href,
        "linked": available,
        "children": children,
        "available": available or any(c["available"] for c in children),
    }


def _links(entries):
    for entry in entries:
        if entry["linked"]:
            yield entry["href"]
        yield from _links(entry["children"])


def _current_href(entries, current_path):
    """The menu link for the current page: an exact match, else the longest
    link the path sits under (so /evaluations/1/43/mentor/ keeps Evaluations
    current). The root link only ever matches itself."""
    hrefs = list(_links(entries))
    if current_path in hrefs:
        return current_path
    parents = [h for h in hrefs if h != "/" and current_path.startswith(h)]
    return max(parents, key=len, default=None)


def _mark(entry, current, current_path):
    children = [_mark(c, current, current_path) for c in entry["children"]]
    is_current = entry.pop("linked") and entry["href"] == current
    entry["children"] = children
    entry["active"] = is_current or any(c["active"] for c in children)
    # aria-current: "page" on the link to this very page, "true" on the section an inner page belongs to
    # (the inner page may mark its own tab as the page).
    entry["current"] = ("page" if current == current_path else "true") if is_current else ""
    return entry


COORDINATOR_LINKS = frozenset({"reviews:sessions", "reviews:reviewer_assignment"})


def _coordinates(user):
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    from apps.batches.models import YearCoordinator

    return YearCoordinator.objects.filter(faculty__user=user, active=True).exists()


def menu_for(role, current_path, user=None):
    items = NAV.get(role, [])
    if not settings.APMS_FEEDBACK_ENABLED:
        items = [item for item in items if not item.url_name.startswith("feedback:")]
    if not settings.APMS_LOCKDOWN_ROOT:
        items = [item for item in items if item.url_name != "core:lockdown"]
    if role == roles.MENTOR and not _coordinates(user):
        items = [item for item in items if item.url_name not in COORDINATOR_LINKS]
    entries = [_resolve(item) for item in items]
    current = _current_href(entries, current_path)
    if current is None and role == roles.STUDENT and current_path.startswith("/projects/"):
        current = reverse("projects:mine")  # /projects/mine/ redirects to the student's own /projects/<pk>/
    if current is None and role == roles.HOD and current_path.startswith(("/hod/", "/projects/")):
        current = reverse("dashboard:home")  # Sections, Mentors, search and the projects opened from them
    if current is None and current_path.startswith("/evaluations/review/"):
        results = reverse("results:release")  # review progress is reached from Results
        current = results if results in _links(entries) else None
    return [_mark(entry, current, current_path) for entry in entries]
