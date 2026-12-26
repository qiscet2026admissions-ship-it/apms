"""Read-only HoD pages: Sections, a Section, Mentors and search. Every request resolves its scope again.

The Principal opens the same pages for every branch, without the downloads (BR-345).
"""

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.academics.models import Branch, offering_sort_key
from apps.audit.services import record
from apps.batches import hod_scope
from apps.batches.models import SectionOffering
from apps.core import roles
from apps.core.permissions import can, require
from apps.reports.excel import respond
from apps.saved import controls as saved

from . import hod, hod_results

FORMATS = ("xlsx", "print")


def _scope(request):
    if roles.current_role(request) not in roles.VIEWERS:
        raise Http404
    return hod_scope.resolve_hod_scope(request.user, request.GET)


def _exporting(request):
    return request.GET.get("format") in FORMATS


def _scope_lines(scope, overlap=None):
    """One line naming the year, semester and branches, plus the Prime overlap note beside totals."""
    branches = ", ".join(f"{b.code} ({b.name})" for b in scope.selected_branches)
    lines = [f"{scope.academic_year.name} · {scope.semester.label} · {branches}"]
    if overlap and overlap.get("overlap_note"):
        lines.append(overlap["overlap_note"])
    return lines


def _export(request, scope, report, title, headers, rows, back, notes=(), groups=None, **detail):
    """Re-checked scope -> one audit entry (no row data) -> Excel or the print page.

    `detail` (ids only) goes into the audit entry; `groups` (print only) never does.
    """
    require(request.user, "hod.export")
    fmt = request.GET.get("format")
    record(
        request.user,
        "hod.export",
        scope.appointment,
        new={
            "report": report,
            "format": fmt,
            "academic_year": scope.academic_year.name,
            "semester": scope.semester.pk,
            "branches": [b.code for b in scope.selected_branches],
            "rows": len(rows),
            **detail,
        },
    )
    codes = "-".join(b.code for b in scope.selected_branches)
    filename = f"HoD-{title}-{scope.academic_year.name}-Sem-{scope.semester.semester_no}-{codes}"
    extra = {"groups": groups} if groups else {}
    return respond(
        request,
        title,
        headers,
        rows,
        filename,
        notes=list(notes),
        back_url=f"{back}?{scope.querystring()}",
        back_label="Back to Head of Department view",
        **extra,
    )


def _when(value, fmt="%d %b %Y %H:%M"):
    return timezone.localtime(value).strftime(fmt) if value else ""


def _contact(faculty):
    if faculty is None:
        return ["No Mentor assigned", "", ""]
    return [faculty.user.full_name, faculty.user.phone or "Not recorded", faculty.user.email or "Not recorded"]


BATCH_HEADERS = [
    "Year",
    "Branch",
    "Section",
    "Batch",
    "Project title",
    "Status",
    "Needs attention because",
    "Deadline",
    "Waiting (days)",
    "Mentor",
    "Mentor phone",
    "Mentor email",
]


def _batch_rows(rows):
    out = []
    for r in rows:
        branch = r.participation.branch_label if r.participation.is_prime else ", ".join(r.participation.branch_codes)
        reasons = "; ".join(f"{x.label}{f' ({x.detail})' if x.detail else ''}" for x in r.reasons)
        project = getattr(r.batch, "project", None)
        out.append(
            [
                str(r.batch.offering.year),
                branch,
                str(r.batch.offering.section),
                r.batch.number,
                (project.title if project else "") or "No title yet",
                "" if r.reasons else r.state.label,  # the reasons already say it
                reasons,
                _when(r.deadline),
                r.wait_days if r.wait_days is not None else "",
                *_contact(r.mentor),
            ]
        )
    return out


def _opened_branch(request, scope):
    """What the Principal's pages add for the one branch they are about: its name and whom to ask about it."""
    if roles.current_role(request) != roles.PRINCIPAL or len(scope.selected_branches) != 1:
        return {}
    (branch,) = scope.selected_branches
    return {"branch": branch, "branch_hod": hod.of_branches([branch]).get(branch.pk)}


def home_context(request):
    """The HoD landing page. An account without branches is shown its reason instead."""
    return _sections(hod_scope.resolve_hod_scope(request.user, request.GET, require_access=False))


def _sections(scope):
    """Six result cards over the scope's Sections, then a tile for each Section."""
    ctx = {"hod_scope": scope, "tab": "sections", "qs": ""}
    if scope.access_allowed and scope.semester is not None:
        rows = hod.batches(scope)
        groups = hod.section_groups(scope, rows)
        ctx.update(
            qs=scope.querystring(),
            groups=groups,
            sections=sum(len(line["tiles"]) for group in groups for line in group["lines"]),
            attention=sum(1 for r in rows if r.needs_attention),
            batches=len(rows),
            results=hod_results.cards(scope, rows, groups),
        )
    return ctx


@login_required
@require_GET
def branch(request, pk):
    """One branch for the Principal: the home its HoD has."""
    if roles.current_role(request) != roles.PRINCIPAL:
        raise Http404
    get_object_or_404(Branch, pk=pk, active=True)
    scope = hod_scope.resolve_hod_scope(request.user, {"branch": pk, "semester": request.GET.get("semester")})
    return render(request, "dashboard/branch.html", _sections(scope) | _opened_branch(request, scope))


@login_required
@require_GET
def export(request):
    """The home's one Excel: every permitted Batch, one row each."""
    scope = _scope(request)
    if request.GET.get("format") != "xlsx" or scope.semester is None:
        raise Http404
    rows = sorted(hod.batches(scope), key=lambda r: (offering_sort_key(r.batch.offering), r.batch.number))
    return _export(
        request,
        scope,
        "sections",
        "Sections",
        BATCH_HEADERS,
        _batch_rows(rows),
        reverse("dashboard:home"),
        notes=_scope_lines(scope),
    )


@login_required
@require_GET
def mentors(request):
    """Each Mentor of a permitted Batch, with a tile for every Section where they mentor one. No export."""
    scope = _scope(request)
    rows = hod.batches(scope)
    ctx = _opened_branch(request, scope) | {
        "hod_scope": scope,
        "tab": "mentors",
        "qs": scope.querystring(),
        "people": hod.mentor_tiles(scope, rows),
        "attention": sum(1 for r in rows if r.needs_attention),
    }
    return render(request, "dashboard/hod_mentors.html", ctx)


SECTION_HEADERS = [
    "Mentor",
    "Mentor phone",
    "Batch",
    "Project title",
    "Status",
    "Roll number",
    "Name",
    "Leader",
    "Attendance",
]
SECTION_PRINT_HEADERS = ["Roll number", "Name", "Leader", "Attendance"]


def _status(r):
    """The reasons a Batch needs attention, or its state and current milestone ("On track · M3")."""
    if r.reasons:
        return "; ".join(f"{x.label}{f' ({x.detail})' if x.detail else ''}" for x in r.reasons)
    milestone = r.state.milestone
    return f"{r.state.label} · M{milestone.definition.sequence_no}" if milestone else r.state.label


def _attendance(row):
    return f"{row['present']} of {row['recorded']}" if row["recorded"] else "No records"


def _section_export(request, scope, offering, data):
    """One row per permitted student in Excel; in print, the students grouped under their Batch and Mentor."""
    table, groups = [], []
    for group in data["groups"]:
        name, phone, _ = _contact(group["mentor"])
        for r in group["rows"]:
            project = getattr(r.batch, "project", None)
            title = (project.title if project else "") or "No title yet"
            status = _status(r)
            lines = [
                [s["student"].roll_number, s["student"].user.full_name, "Yes" if s["is_leader"] else "", _attendance(s)]
                for s in r.students
            ]
            table += [[name, phone, r.batch.number, title, status, *line] for line in lines]
            mentor = f"{name}, {phone}" if group["mentor"] and group["mentor"].user.phone else name
            groups.append((f"Batch {r.batch.number} · {title} · {mentor} · {status}", lines))
    notes = [*_scope_lines(scope), str(offering), "Attendance: present out of recorded project hours this semester."]
    if offering.branch_id is None:
        notes.append(f"Prime Section: only students of {', '.join(scope_codes(scope))} are listed.")
    printing = request.GET.get("format") == "print"
    return _export(
        request,
        scope,
        "section",
        str(offering),
        SECTION_PRINT_HEADERS if printing else SECTION_HEADERS,
        [line for _, lines in groups for line in lines] if printing else table,
        reverse("dashboard:hod_section", args=[offering.pk]),
        notes=notes,
        groups=groups if printing else None,
        offering=offering.pk,
    )


def scope_codes(scope):
    return [b.code for b in scope.selected_branches]


def _back_from(request, scope, offering):
    """The Dashboard, or the branch the Principal came through; a Prime Section has none, so its link names it."""
    wanted = offering.branch_id or hod_scope._positive_id(request.GET.get("branch"))
    branch = next((b for b in scope.selected_branches if b.pk == wanted), None)
    if roles.current_role(request) != roles.PRINCIPAL or branch is None:
        return {"url": reverse("dashboard:home"), "label": "Dashboard"}
    return {"url": reverse("dashboard:branch", args=[branch.pk]), "label": branch.name}


@login_required
@require_GET
def section(request, pk):
    """One Section: its Mentors with their Batches, each opening in place to its students. No semester picker:
    the Section belongs to one semester, and the way back keeps it."""
    if roles.current_role(request) not in roles.VIEWERS:
        raise Http404
    offering = get_object_or_404(
        SectionOffering.objects.select_related("year", "branch", "section", "semester__academic_year"), pk=pk
    )
    scope = hod_scope.resolve_hod_scope(request.user, {"semester": offering.semester_id})
    data = hod.section_page(scope, offering)
    if _exporting(request):
        return _section_export(request, scope, offering, data)
    wanted = hod_scope._positive_id(request.GET.get("batch"))
    batch_ids = {r.batch.pk for g in data["groups"] for r in g["rows"]}
    ctx = {
        "hod_scope": scope,
        "offering": offering,
        "back": _back_from(request, scope, offering),
        "qs": scope.querystring(),
        "may_export": can(request.user, "hod.export"),
        "open_batch": wanted if wanted in batch_ids else None,
        "saved": saved.states(
            request.user,
            [r.batch.project for g in data["groups"] for r in g["rows"] if getattr(r.batch, "project", None)],
        ),
        **data,
    }
    return render(request, "dashboard/hod_section.html", ctx)


@login_required
@require_GET
def search(request):
    """Students, Batches and Mentors within the HoD's scope, in the semester the search was started from."""
    scope = _scope(request)
    q = request.GET.get("q", "").strip()[:100]
    found = hod.search(scope, q)
    ctx = {
        "hod_scope": scope,
        "qs": scope.querystring(),
        "q": q,
        "search_page": True,  # the page's own box replaces the top bar's
        "total": sum(found["counts"].values()),
        "limit": hod.SEARCH_LIMIT,
        **found,
    }
    return render(request, "dashboard/hod_search.html", ctx)
