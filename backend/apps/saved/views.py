from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from apps.academics.models import Department
from apps.accounts.models import User
from apps.core import roles
from apps.core.navigation import safe_next
from apps.core.permissions import ActionNotAllowed
from apps.projects.models import Project

from . import access, services
from . import following as updates
from .models import NOTE_MAX, REMARK_MAX, Bookmark, Follow, FollowDefaults, Shortlist, ShortlistEntry

PER_PAGE = 30
PROJECT_LINE = (
    "project__batch__offering__semester__academic_year",
    "project__batch__offering__year",
    "project__batch__offering__branch",
    "project__batch__offering__section",
    "project__batch__mentor_assignment__faculty__user",
)
REMOVE_NOTE = "Remove this bookmark and its note?"


def _tab(request, tab, **context):
    listed = access.listed_projects(request.user)
    counts = {
        "bookmarks": request.user.bookmarks.filter(project__in=listed).count(),
        "following": request.user.follows.filter(project__in=listed).count(),
        "shortlists": access.visible_shortlists(request.user).count(),
    }
    show_shortlists = access.may_create_shortlist(request.user) or counts["shortlists"]
    return render(
        request,
        "saved/index.html",
        {"tab": tab, "counts": counts, "show_shortlists": show_shortlists, "here": request.get_full_path(), **context},
    )


def _rows(request, qs, *also):
    """One page of rows that each have a `project`, searched by title, Mentor and the fields in `also`.

    Roll numbers and student names are left out: finding a row by them would tell who is in a Batch the
    person cannot open.
    """
    q = request.GET.get("q", "").strip()
    qs = qs.filter(project__in=access.listed_projects(request.user)).select_related(*PROJECT_LINE)
    if q:
        match = Q(project__title__icontains=q) | Q(
            project__batch__mentor_assignment__faculty__user__full_name__icontains=q
        )
        for field in also:
            match |= Q(**{f"{field}__icontains": q})
        qs = qs.filter(match)
    page = Paginator(qs, PER_PAGE).get_page(request.GET.get("page"))
    openable = access.openable(request.user, [row.project for row in page.object_list])
    return {"page": page, "q": q, "openable": openable, "querystring": urlencode({"q": q}) if q else ""}


def _wants_json(request):
    return request.headers.get("accept") == "application/json"


def _back(request, default="saved:bookmarks"):
    return safe_next(request) or reverse(default)


@login_required
def bookmarks(request):
    return _tab(request, "bookmarks", note_max=NOTE_MAX, **_rows(request, request.user.bookmarks.all(), "note"))


@login_required
@require_POST
def bookmark(request, pk):
    project = get_object_or_404(Project, pk=pk)
    on = request.POST.get("on") == "1"
    if not on and not request.POST.get("confirmed"):
        if Bookmark.objects.filter(user=request.user, project=project).exclude(note="").exists():
            if _wants_json(request):
                return JsonResponse({"confirm": REMOVE_NOTE}, status=409)
            return render(
                request, "saved/confirm.html", {"question": REMOVE_NOTE, "action": "Remove", "back": _back(request)}
            )
    services.set_bookmark(request.user, project, on)
    return JsonResponse({"on": on}) if _wants_json(request) else redirect(_back(request))


@login_required
@require_POST
def note(request, pk):
    own = Bookmark.objects.filter(user=request.user, project_id=pk)
    row = get_object_or_404(own.select_related("project"))
    try:
        services.save_note(request.user, row.project, request.POST.get("note"))
    except ActionNotAllowed as refusal:  # too long: show the text again so nothing typed is lost
        return _tab(
            request,
            "bookmarks",
            note_max=NOTE_MAX,
            note_error=refusal.reason,
            note_text=request.POST.get("note"),
            **{**_rows(request, own), "here": _back(request)},
        )
    return redirect(_back(request))


def _choices(chosen):
    return [(key, label, key in chosen) for key, (label, _) in updates.CATEGORIES.items()]


@login_required
def following(request):
    defaults = FollowDefaults.objects.filter(user=request.user).first()
    rows = _rows(request, request.user.follows.all())
    for follow in rows["page"].object_list:
        follow.choices = _choices(updates.wanted(follow, defaults))
    default_choices = _choices(updates.DEFAULTS if defaults is None else defaults.categories)
    return _tab(request, "following", default_choices=default_choices, **rows)


@login_required
@require_POST
def follow(request, pk):
    on = request.POST.get("on") == "1"
    services.set_follow(request.user, get_object_or_404(Project, pk=pk), on)
    return JsonResponse({"on": on}) if _wants_json(request) else redirect(_back(request, "saved:following"))


@login_required
@require_POST
def follow_settings(request, pk):
    row = get_object_or_404(Follow.objects.select_related("project"), user=request.user, project_id=pk)
    keys = None if request.POST.get("use_defaults") else request.POST.getlist("categories")
    services.save_categories(request.user, row.project, keys)
    return redirect(_back(request, "saved:following"))


@login_required
@require_POST
def follow_defaults(request):
    services.save_defaults(request.user, request.POST.getlist("categories"))
    return redirect(_back(request, "saved:following"))


# ------------------------------------------------------------------ shortlists


@login_required
def shortlists(request):
    counted = access.visible_shortlists(request.user).select_related("owner", "department")
    seen = Q(entries__project__in=access.listed_projects(request.user))
    counted = counted.annotate(size=Count("entries", filter=seen, distinct=True)).order_by("name", "pk")
    mine = list(counted.filter(owner=request.user))
    page = Paginator(counted.exclude(owner=request.user), PER_PAGE).get_page(request.GET.get("page"))
    may_create = access.may_create_shortlist(request.user)
    return _tab(request, "shortlists", mine=mine, page=page, may_create=may_create)


def _shortlist_page(request, pk, **context):
    shortlist = get_object_or_404(access.visible_shortlists(request.user).select_related("owner", "department"), pk=pk)
    rows = _rows(request, shortlist.entries.all(), "remark")
    hidden = shortlist.entries.exclude(project__in=access.listed_projects(request.user)).count()
    return render(
        request,
        "saved/shortlist.html",
        {
            "shortlist": shortlist,
            "size": shortlist.entries.count() - hidden,
            "hidden": hidden,
            "own": shortlist.owner_id == request.user.pk,
            "remark_max": REMARK_MAX,
            "here": request.get_full_path(),
            **rows,
            **context,
        },
    )


@login_required
def shortlist(request, pk):
    return _shortlist_page(request, pk)


def _form_people(request, students):
    """People ticked in the form, plus those typed as login IDs; raises for an ID that cannot be used."""
    people = list(User.objects.filter(pk__in=_ids(request, "person"), is_active=True).order_by("full_name"))
    choosable = access.choosable_roles(request.user)
    typed = request.POST.get("logins", "").replace(",", " ").split()
    problem = ""
    for login in dict.fromkeys(typed):
        user = User.objects.filter(login_id__iexact=login, is_active=True).first()
        if user is None:
            problem = problem or f"No active account has the ID {login}."
        elif user.has_role(roles.CHAIRMAN) and roles.CHAIRMAN not in choosable:
            problem = problem or "Only the Head of Projects can share a shortlist with the Chairman."
        elif not students and not user.role_codes() & choosable:
            problem = problem or f"{user.login_id} is a student. Tick “Students can see it” to add students."
        elif user not in people:
            people.append(user)
    return people, problem


def _shortlist_form(request, row):
    if not access.may_create_shortlist(request.user):
        raise ActionNotAllowed("Your role does not allow this action.")
    own_department = Department.objects.filter(faculty__user=request.user).first()
    if request.method == "POST":
        students = bool(request.POST.get("students"))
        department = next((d for d in Department.objects.all() if str(d.pk) == request.POST.get("department")), None)
        values = {
            "name": request.POST.get("name", ""),
            "sharing": request.POST.get("sharing", ""),
            "department": department,
            "students": students,
        }
        values["people"], error = _form_people(request, students)
        if values["sharing"] != Shortlist.Sharing.PEOPLE:
            error = ""
        if not error:
            try:
                saved = services.save_shortlist(request.user, row, **values)
                return redirect("saved:shortlist", saved.pk)
            except ActionNotAllowed as refusal:
                error = refusal.reason
        values["logins"] = request.POST.get("logins", "")
    else:
        error = ""
        values = {
            "name": row.name if row else "",
            "sharing": row.sharing if row else Shortlist.Sharing.PRIVATE,
            "department": (row.department if row else None) or own_department,
            "students": bool(row and row.students),
            "people": list(User.objects.filter(pk__in=row.people.values("user")).order_by("full_name")) if row else [],
        }
    departments = Department.objects.filter(
        Q(active=True) | Q(pk=values["department"].pk if values["department"] else 0)
    )
    return render(
        request,
        "saved/shortlist_form.html",
        {"row": row, "values": values, "error": error, "choices": SHARING_LABELS, "departments": departments},
    )


SHARING_LABELS = [
    (Shortlist.Sharing.PRIVATE, "Only me"),
    (Shortlist.Sharing.INSTITUTION, "Institution: all staff"),
    (Shortlist.Sharing.DEPARTMENT, "Department: its staff, its HoD, the Head of Projects, the Principal and Admin"),
    (Shortlist.Sharing.PEOPLE, "Selected people"),
]


@login_required
def shortlist_new(request):
    return _shortlist_form(request, None)


@login_required
def shortlist_edit(request, pk):
    return _shortlist_form(request, get_object_or_404(Shortlist, pk=pk, owner=request.user))


@login_required
@require_POST
def shortlist_delete(request, pk):
    row = get_object_or_404(Shortlist, pk=pk, owner=request.user)
    if not request.POST.get("confirmed"):
        return render(
            request,
            "saved/confirm.html",
            {
                "question": "Delete this shortlist and its remarks?",
                "detail": ""
                if row.sharing == Shortlist.Sharing.PRIVATE
                else "People you shared it with will no longer see it.",
                "action": "Delete shortlist",
                "back": reverse("saved:shortlist", args=[row.pk]),
            },
        )
    services.delete_shortlist(request.user, row)
    return redirect("saved:shortlists")


def _own_entry(request, pk):
    return get_object_or_404(ShortlistEntry.objects.select_related("shortlist"), pk=pk, shortlist__owner=request.user)


@login_required
@require_POST
def remark(request, pk):
    entry = _own_entry(request, pk)
    try:
        services.save_remark(request.user, entry, request.POST.get("remark"))
    except ActionNotAllowed as refusal:
        rows = _rows(request, ShortlistEntry.objects.filter(pk=entry.pk))
        here = _back(request, "saved:shortlists")
        text = request.POST.get("remark")
        return _shortlist_page(
            request, entry.shortlist_id, **{**rows, "remark_error": refusal.reason, "remark_text": text, "here": here}
        )
    return redirect(safe_next(request) or reverse("saved:shortlist", args=[entry.shortlist_id]))


@login_required
@require_POST
def entry_remove(request, pk):
    entry = _own_entry(request, pk)
    if entry.remark and not request.POST.get("confirmed"):
        back = reverse("saved:shortlist", args=[entry.shortlist_id])
        question = "Remove this project and its remark from the shortlist?"
        return render(request, "saved/confirm.html", {"question": question, "action": "Remove", "back": back})
    services.remove_entry(request.user, entry)
    return redirect(safe_next(request) or reverse("saved:shortlist", args=[entry.shortlist_id]))


def _ids(request, name):
    return {int(v) for v in request.POST.getlist(name) if v.isascii() and v.isdigit()}


@login_required
def add_to_shortlist(request, pk):
    """Tick the person's own shortlists for one project, or start a new one with it."""
    project = get_object_or_404(
        Project.objects.select_related(*(f.removeprefix("project__") for f in PROJECT_LINE)), pk=pk
    )
    if not access.may_create_shortlist(request.user) or not access.may_save(request.user, project):
        raise ActionNotAllowed("You cannot add this project to a shortlist.")
    error, new_name = "", request.POST.get("new_name", "")
    own_entries = project.shortlist_entries.filter(shortlist__owner=request.user)
    chosen = was = set(own_entries.values_list("shortlist_id", flat=True))
    if request.method == "POST":
        chosen, was = _ids(request, "shortlist"), _ids(request, "was")
        losing = own_entries.filter(shortlist__in=was - chosen).exclude(remark="")
        if losing.exists() and not request.POST.get("confirmed"):
            fields = [("shortlist", pk) for pk in chosen] + [("was", pk) for pk in was] + [("new_name", new_name)]
            context = {
                "question": "Remove this project and its remark from the shortlist?",
                "detail": "Remarks in: " + ", ".join(losing.values_list("shortlist__name", flat=True)),
                "action": "Remove",
                "fields": fields,
                "back": _back(request, "saved:shortlists"),
                "cancel": request.get_full_path(),
            }
            return render(request, "saved/confirm.html", context)
        try:
            with transaction.atomic():
                ids = set(chosen)
                if new_name.strip():
                    ids.add(services.save_shortlist(request.user, None, name=new_name, sharing="PRIVATE").pk)
                services.set_shortlists(request.user, project, ids, was)
            return redirect(_back(request, "saved:shortlists"))
        except ActionNotAllowed as refusal:
            if chosen - set(request.user.shortlists.values_list("pk", flat=True)):
                raise
            error = refusal.reason
    return render(
        request,
        "saved/add.html",
        {
            "project": project,
            "openable": access.openable(request.user, [project]),
            "mine": [(row, row.pk in chosen) for row in request.user.shortlists.all()],
            "back": _back(request, "saved:shortlists"),
            "was": sorted(was),
            "new_name": new_name,
            "error": error,
        },
    )


@login_required
def people_search(request):
    if not access.may_create_shortlist(request.user):
        raise ActionNotAllowed("Your role does not allow this action.")
    q = request.GET.get("q", "").strip()
    found = User.objects.none()
    if len(q) >= 2:
        found = User.objects.filter(Q(login_id__icontains=q) | Q(full_name__icontains=q), is_active=True)
        found = found.exclude(pk=request.user.pk)
        choosable = access.choosable_roles(request.user)
        if request.GET.get("students"):
            choosable |= {roles.STUDENT}
        found = found.filter(roles__code__in=choosable).distinct()
    rows = found.order_by("full_name", "login_id")[:10]
    return JsonResponse({"people": [{"id": u.pk, "name": u.full_name, "login": u.login_id} for u in rows]})
