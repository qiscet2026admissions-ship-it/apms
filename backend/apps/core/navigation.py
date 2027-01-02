"""The menu per role (Interface Design Model §54).

Items reference URL names. Items whose view does not exist yet are shown
disabled, so the menu fills in as each implementation step adds its pages.
"""

from dataclasses import dataclass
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
    group: str = ""


def _i(label, icon, url_name=""):
    return NavItem(label, icon, url_name)


def _g(group, *items):
    """The pages of one area, which is one button on the menu strip."""
    for item in items:
        item.group = group
    return list(items)


# The drawings are in menu_icons.json.
AREA_ICONS = {
    "Home": "home",
    "Batches": "users-group",
    "My Project": "folders",
    "Reviews": "clipboard-check",
    "People": "id",
    "Setup": "adjustments-horizontal",
    "Reports": "chart-bar",
    "Projects": "bulb",
    "Events": "award",
    "Saved": "bookmark",
    "Notices": "speakerphone",
    "Search": "search",
    "System": "server-2",
    "Help": "help",
}


NAV = {
    roles.ADMIN: [
        *_g("Home", _i("Dashboard", "home", "dashboard:home")),
        *_g(
            "Batches",
            _i("Batches", "users-group", "batches:formation"),
            _i("Projects", "folder", "projects:list"),
            _i("Issues", "alert-triangle", "disputes:list"),
            _i("Mentors", "user-check", "batches:mentor_assignment"),
            _i("Coordinators", "user-star", "batches:coordinators"),
        ),
        *_g(
            "Reviews",
            _i("Reviews & Rubrics", "presentation", "reviews:list"),
            _i("Sessions", "calendar-time", "reviews:sessions"),
            _i("Reviewers", "user-search", "reviews:reviewer_assignment"),
            _i("Results", "report-analytics", "results:release"),
            _i("Rankings", "trophy", "rankings:index"),
        ),
        *_g(
            "People",
            _i("Students", "school", "academics:student_list"),
            _i("Faculty", "id", "academics:faculty_list"),
            _i("Heads of Department", "building-arch", "accounts:hod_list"),
            _i("Principal and Chairman", "building-bank", "accounts:leaders"),
            _i("All Users", "users", "accounts:user_list"),
            _i("Student Photos", "photo", "academics:photos"),
            _i("Import Users", "file-import", "academics:import"),
        ),
        *_g(
            "Setup",
            _i("Academic Years", "calendar-event", "years:list"),
            _i("Semester Setup", "settings", "years:semester_setup"),
            _i("Academic Master Data", "database", "academics:master_data"),
            _i("Promote Students", "stairs-up", "academics:promotion"),
        ),
        *_g(
            "Reports",
            _i("Reports", "file-report", "reports:index"),
            _i("Project Reports", "chart-bar", "reports:project_reports"),
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Achievements", "award", "achievements:list"),
            _i("Saved Projects", "bookmark", "saved:bookmarks"),
        ),
        *_g(
            "Notices",
            _i("Announcements", "speakerphone", "announcements:list"),
            _i("Questions", "messages", "questions:list"),
            _i("Resources", "books", "resources:list"),
        ),
        *_g(
            "System",
            _i("Audit Log", "history", "audit:log"),
            _i("Backups", "database-export", "core:backups"),
            _i("Emergency lockdown", "lock", "core:lockdown"),
            _i("Ask Settings", "message-chatbot", "assistant:manage"),
            _i("Project rooms", "building-warehouse", "stock:dashboard"),
        ),
        *_g(
            "Help",
            _i("Help", "help", "help:list"),
            _i("Feedback", "message-report", "feedback:list"),
        ),
    ],
    roles.HEAD: [
        *_g("Home", _i("Dashboard", "home", "dashboard:home")),
        *_g(
            "Batches",
            _i("Batches", "users-group", "batches:formation"),
            _i("Issues", "alert-triangle", "disputes:list"),
            _i("Mentors", "user-check", "batches:mentor_assignment"),
            _i("Coordinators", "user-star", "batches:coordinators"),
            _i("Heads of Department", "building-arch", "accounts:hod_list"),
        ),
        *_g(
            "Reviews",
            _i("Reviews & Rubrics", "presentation", "reviews:list"),
            _i("Sessions", "calendar-time", "reviews:sessions"),
            _i("Reviewers", "user-search", "reviews:reviewer_assignment"),
            _i("Results", "report-analytics", "results:release"),
            _i("Rankings", "trophy", "rankings:index"),
        ),
        *_g(
            "Setup",
            _i("Academic Year", "calendar-event", "years:list"),
            _i("Semester Setup", "settings", "years:semester_setup"),
        ),
        *_g(
            "Reports",
            _i("Reports", "file-report", "reports:index"),
            _i("Project Reports", "chart-bar", "reports:project_reports"),
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Achievements", "award", "achievements:list"),
            _i("Saved Projects", "bookmark", "saved:bookmarks"),
            _i("Chairman's page", "presentation", "dashboard:chairman"),
        ),
        *_g(
            "Notices",
            _i("Announcements", "speakerphone", "announcements:list"),
            _i("Questions", "messages", "questions:list"),
            _i("Resources", "books", "resources:list"),
            _i("Project rooms", "building-warehouse", "stock:dashboard"),
        ),
        *_g(
            "Help",
            _i("Help", "help", "help:list"),
            _i("Feedback", "message-report", "feedback:list"),
        ),
    ],
    roles.HOD: [
        *_g("Home", _i("Dashboard", "home", "dashboard:home")),
        *_g("Reports", _i("Project Reports", "chart-bar", "reports:project_reports")),
        *_g("Events", _i("Register events", "award", "achievements:outside")),
        *_g("Saved", _i("Saved Projects", "bookmark", "saved:bookmarks")),
        *_g("Notices", _i("Announcements", "speakerphone", "announcements:list")),
        *_g("Search", _i("Search", "search", "dashboard:hod_search")),  # phones have no top-bar search box
        *_g(
            "Help",
            _i("Help", "help", "help:list"),
            _i("Feedback", "message-report", "feedback:list"),
        ),
    ],
    roles.PRINCIPAL: [
        *_g("Home", _i("Dashboard", "home", "dashboard:home")),
        *_g(
            "Projects",
            _i("Projects", "folder", "projects:list"),
            _i("Reports", "chart-bar", "reports:project_reports"),
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Rankings", "trophy", "rankings:index"),
        ),
        *_g("Saved", _i("Saved Projects", "bookmark", "saved:bookmarks")),
        *_g("Notices", _i("Announcements", "speakerphone", "announcements:list")),
        *_g("Search", _i("Search", "search", "dashboard:hod_search")),
        *_g(
            "Help",
            _i("Help", "help", "help:list"),
            _i("Feedback", "message-report", "feedback:list"),
        ),
    ],
    roles.CHAIRMAN: [
        *_g("Home", _i("Student projects", "home", "dashboard:home")),
        *_g("Projects", _i("Projects", "folders", "dashboard:chairman_projects")),
        *_g("Reports", _i("Reports", "chart-bar", "reports:project_reports")),
    ],
    roles.MENTOR: [
        *_g("Home", _i("Dashboard", "home", "dashboard:home")),
        *_g(
            "Batches",
            _i("My Batches", "folders", "projects:list"),
            _i("New work", "list-check", "projects:new_work"),
            _i("Form Batches", "users-group", "batches:formation"),
            _i("Pending approvals", "inbox", "projects:inbox"),
            _i("Deliverables", "file-report", "reports:deliverables"),
            _i("Issues", "alert-triangle", "disputes:list"),
            _i("Reset student password", "key", "accounts:mentor_password_lookup"),
        ),
        *_g(
            "Reviews",
            _i("Evaluations", "clipboard-check", "evaluations:list"),
            _i("Reviews", "presentation", "reviews:list"),
            _i("Sessions", "calendar-time", "reviews:sessions"),
            _i("Reviewers", "user-search", "reviews:reviewer_assignment"),
        ),
        *_g(
            "Projects",
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Project Reports", "chart-bar", "reports:project_reports"),
            _i("Rankings", "trophy", "rankings:index"),
            _i("Achievements", "award", "achievements:list"),
            _i("Saved Projects", "bookmark", "saved:bookmarks"),
        ),
        *_g(
            "Notices",
            _i("Announcements", "speakerphone", "announcements:list"),
            _i("Questions", "messages", "questions:list"),
            _i("Resources", "books", "resources:list"),
            _i("Project rooms", "building-warehouse", "stock:dashboard"),
        ),
        *_g(
            "Help",
            _i("Help", "help", "help:list"),
            _i("Feedback", "message-report", "feedback:list"),
        ),
    ],
    roles.REVIEWER: [
        *_g("Home", _i("Dashboard", "home", "dashboard:home")),
        *_g(
            "Reviews",
            _i("Evaluations", "clipboard-check", "evaluations:list"),
            _i("Assigned Reviews", "presentation", "reviews:list"),
            _i("Assigned Batches", "folders", "projects:list"),
            _i("Issues", "alert-triangle", "disputes:list"),
        ),
        *_g(
            "Projects",
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Project Reports", "chart-bar", "reports:project_reports"),
            _i("Rankings", "trophy", "rankings:index"),
            _i("Saved Projects", "bookmark", "saved:bookmarks"),
        ),
        *_g(
            "Notices",
            _i("Announcements", "speakerphone", "announcements:list"),
            _i("Questions", "messages", "questions:list"),
        ),
        *_g(
            "Help",
            _i("Help", "help", "help:list"),
            _i("Feedback", "message-report", "feedback:list"),
        ),
    ],
    roles.STUDENT: [
        *_g("Home", _i("Dashboard", "home", "dashboard:home")),
        *_g("My Project", _i("My Project", "folders", "projects:mine")),
        *_g(
            "Projects",
            _i("Project Titles", "list-details", "reports:titles"),
            _i("Saved Projects", "bookmark", "saved:bookmarks"),
            _i("Rankings", "trophy", "rankings:index"),
            _i("Achievements", "award", "achievements:list"),
        ),
        *_g(
            "Notices",
            _i("Announcements", "speakerphone", "announcements:list"),
            _i("Questions", "messages", "questions:list"),
            _i("Resources", "books", "resources:list"),
        ),
        *_g(
            "Help",
            _i("Help", "help", "help:list"),
            _i("Feedback", "message-report", "feedback:list"),
        ),
    ],
}


def _resolve(item):
    try:
        href, available = reverse(item.url_name), True
    except NoReverseMatch:
        # Not built yet: link to a placeholder that says when it will be.
        href, available = reverse("core:not_built") + "?" + urlencode({"page": item.label}), False
    return {"label": item.label, "icon": item.icon, "group": item.group, "href": href, "available": available}


def _links(entries):
    return [entry["href"] for entry in entries if entry["available"]]


def _current_href(entries, current_path):
    """The menu link for the current page: an exact match, else the longest
    link the path sits under (so /evaluations/1/43/mentor/ keeps Evaluations
    current). The root link only ever matches itself."""
    hrefs = _links(entries)
    if current_path in hrefs:
        return current_path
    parents = [h for h in hrefs if h != "/" and current_path.startswith(h)]
    return max(parents, key=len, default=None)


def _mark(entry, current, current_path):
    entry["active"] = entry["available"] and entry["href"] == current
    # aria-current: "page" on the link to this very page, "true" on the section an inner page belongs to
    # (the inner page may mark its own tab as the page).
    entry["current"] = ("page" if current == current_path else "true") if entry["active"] else ""
    return entry


COORDINATOR_LINKS = frozenset({"reviews:sessions", "reviews:reviewer_assignment"})


def _coordinates(user):
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    from apps.batches.models import YearCoordinator

    return YearCoordinator.objects.filter(faculty__user=user, active=True).exists()


# Pages at another address than the link they open from.
OPENED_FROM = {
    "/dashboard/": "dashboard:home",
    "/chairman/": "dashboard:home",  # the Chairman's first page; the Head and the Principal have a link to it
    "/semesters/": "years:semester_setup",
    "/milestones/review/": "projects:inbox",
    "/evaluations/review/": "results:release",
}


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
    if current is None and role in roles.VIEWERS and current_path.startswith(("/hod/", "/projects/")):
        current = reverse("dashboard:home")  # Sections, Mentors, search and the projects opened from them
    if current is None:
        opened_from = (reverse(name) for start, name in OPENED_FROM.items() if current_path.startswith(start))
        current = next((href for href in opened_from if href in _links(entries)), None)
    return [_mark(entry, current, current_path) for entry in entries]


def menu_areas(entries):
    """The menu strip: one button per area, with the pages it opens."""
    areas = []
    for entry in entries:
        if not areas or areas[-1]["label"] != entry["group"]:
            areas.append({"label": entry["group"], "icon": AREA_ICONS[entry["group"]], "pages": []})
        areas[-1]["pages"].append(entry)
    for area in areas:
        area["active"] = any(page["active"] for page in area["pages"])
    return areas


def behind_more(areas):
    """A phone has room for five buttons. With more areas it shows four, and a More button for these."""
    return areas[4:] if len(areas) > 5 else []
