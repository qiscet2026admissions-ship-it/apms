"""Read the active semester's Section Offerings, students and work for the Batches workspace."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import groupby, zip_longest
from re import fullmatch
from urllib.parse import parse_qsl, urlencode

from django.core.paginator import Paginator
from django.db.models import Case, Count, Exists, F, OuterRef, Prefetch, Q, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from apps.academics.models import SEMESTERS_PER_YEAR, Branch, Section, Student, offering_sort_key, prime_numeral
from apps.core.permissions import can, require
from apps.notifications import reminders
from apps.years.models import SemesterProject

from . import changes, policies, services
from .models import Batch, BatchChangeRequest, BatchConfirmation, BatchMember, MentorAssignment, SectionOffering

FILTER_KEYS = ("year", "branch", "sec", "todo")
STATUS_FOCUSES = ("finalised", "awaiting", "unassigned", "setup")
FOCUSES = (*STATUS_FOCUSES, "pending", "sections", "batches", "students", "mentors")
BACK_KEYS = ("view", "open", "focus", *FILTER_KEYS, "q", "page", "return_anchor")
SEARCH_LIMIT = 40
SECTION_VIEWS = ("batches", "requests")
VIEWS = ("formation", "management")


@dataclass(frozen=True)
class Tile:
    key: str
    label: str
    count: int = 0
    reason: str = ""


def _offering_key(offering):
    return offering.year_id, offering.branch_id, offering.section_id


def _student_key(student):
    branch_id = None if prime_numeral(student.current_section.code) else student.branch_id
    return student.current_year_id, branch_id, student.current_section_id


def _ids(offerings):
    return [o.pk for o in offerings if o.pk is not None]


def _members():
    """Current memberships, using the same year, term, branch and Section rules as cohort_students."""
    year = F("batch__offering__year__year_number")
    term = (year - 1) * SEMESTERS_PER_YEAR + F("batch__offering__semester__semester_no")
    return BatchMember.objects.filter(
        enrollment__offering_id=F("batch__offering_id"),
        enrollment__student__status=Student.Status.ACTIVE,
        enrollment__student__current_year_id=F("batch__offering__year_id"),
        enrollment__student__current_section_id=F("batch__offering__section_id"),
        enrollment__student__current_semester_no=term,
    ).filter(
        Q(batch__offering__branch__isnull=True) | Q(enrollment__student__branch_id=F("batch__offering__branch_id"))
    )


def _total(rows, field):
    """How many of `rows` belong to each Section, as a subquery: joining them would repeat every other count per row."""
    found = rows.filter(**{field: OuterRef("pk")}).order_by().values(field).annotate(total=Count("pk")).values("total")
    return Coalesce(Subquery(found), 0)


def offerings_for(user):
    """Active offerings visible to this role, including unstaffed cohorts for overseers."""
    require(user, "batch.workspace")
    oversees = can(user, "batch.remind")
    semesters = SemesterProject.objects.filter(academic_year__status="ACTIVE").select_related("academic_year")
    semester = semesters.filter(status=SemesterProject.Status.ACTIVE).first()
    assignments = MentorAssignment.objects.filter(active=True)
    scope = SectionOffering.objects.filter(semester__in=semesters)
    if not oversees:
        scope = scope.filter(pk__in=assignments.filter(faculty__user=user).values("offering_id"))
    not_started = list(semesters.filter(status=SemesterProject.Status.CONFIGURATION, offerings__in=scope).distinct())
    if semester is None:
        return [], not_started
    removed = services.ineligible_removals().filter(enrollment__student__status=Student.Status.ACTIVE)
    invalid = (
        Batch.objects.filter(offering_id=OuterRef("pk")).annotate(size=Count("members"))
        .filter(Q(size__lt=services.MIN_SIZE) | Q(leader__isnull=True))
    )
    offerings = list(
        scope.filter(semester=semester)
        .select_related("semester__academic_year", "year", "branch", "section")
        .annotate(
            batch_count=_total(Batch.objects.all(), "offering_id"),
            member_count=_total(BatchMember.objects.all(), "batch__offering_id"),
            placed=_total(_members(), "batch__offering_id"),
            removed=_total(removed, "offering_id"),
            invalid_batches=Exists(invalid),
        )
        .prefetch_related(
            Prefetch(
                "mentor_assignments", queryset=assignments.select_related("faculty__user"), to_attr="active_mentors"
            ),
            Prefetch(
                "confirmations",
                queryset=BatchConfirmation.objects.filter(confirmed=True),
                to_attr="done_confirmations",
            ),
        )
    )
    cohorts = {(y.pk, b, s): (y, n) for y, b, s, n in services.cohorts(semester)}
    if oversees:
        missing = cohorts.keys() - {_offering_key(o) for o in offerings}
        branches = Branch.objects.in_bulk({b for _, b, _ in missing if b is not None})
        sections = Section.objects.in_bulk({s for _, _, s in missing})
        for key in missing:
            _, branch_id, section_id = key
            year, _ = cohorts[key]
            offering = SectionOffering(
                semester=semester, year=year, branch=branches.get(branch_id), section=sections[section_id]
            )
            offering.active_mentors = []
            offering.done_confirmations = []
            offering.batch_count = offering.member_count = offering.placed = offering.removed = 0
            offering.invalid_batches = False
            offerings.append(offering)

    for o in offerings:
        o.students = cohorts.get(_offering_key(o), (None, 0))[1]
        o.mentor_count = len(o.active_mentors)
        confirmed = {c.mentor_assignment_id for c in o.done_confirmations}
        o.pending_mentors = [a for a in o.active_mentors if a.pk not in confirmed]
        o.confirmed = o.mentor_count - len(o.pending_mentors)
        o.unassigned = (
            max(0, o.students - o.placed - o.removed) if o.formation_status == SectionOffering.Status.OPEN else 0
        )
        o.tile = classify(o, o.invalid_batches or o.placed != o.member_count)
        o.mine_pending = o.tile.key == "awaiting" and any(a.faculty.user_id == user.pk for a in o.pending_mentors)
        o.anchor = section_anchor(o)
    return sorted(offerings, key=offering_sort_key), not_started


def classify(offering, has_roster_problem):
    if offering.formation_status != SectionOffering.Status.OPEN:
        return Tile("finalised", "Finalised")
    if not offering.mentor_count:
        return Tile("setup", "Setup incomplete", reason="No mentor")
    if not offering.students:
        return Tile("setup", "Setup incomplete", reason="No eligible students")
    if offering.unassigned:
        return Tile("unassigned", "Unassigned students", offering.unassigned)
    if has_roster_problem:
        return Tile("setup", "Setup incomplete", reason="Check the Batches")
    if offering.pending_mentors:
        return Tile("awaiting", "Awaiting confirmation", len(offering.pending_mentors))
    return Tile("setup", "Setup incomplete", reason="Finalisation pending")


def apply_filters(offerings, params):
    return [
        o for o in offerings
        if params.get("year", "") in ("", "all", str(o.year_id))
        and params.get("branch", "") in ("", branch_value(o))
        and params.get("sec", "") in ("", str(o.section_id))
        and not (params.get("todo") and o.tile.key == "finalised")
    ]


def focus_offerings(offerings, focus, year, *, decisions=()):
    """Opening a year browses it. A count narrows the selected records and reports."""
    if not focus:
        return offerings
    selection = [o for o in offerings if year in ("", "0", str(o.year_id))]
    if focus == "unassigned":
        return [o for o in selection if o.unassigned]
    if focus == "pending":
        return [o for o in selection if o.tile.key != "finalised" or o.pk in decisions]
    if focus in STATUS_FOCUSES:
        return [o for o in selection if o.tile.key == focus]
    return selection


def change_counts(user, offerings):
    requests = changes.visible_requests(user).filter(
        offering_id__in=_ids(offerings), status=BatchChangeRequest.Status.PENDING
    ).select_related("offering__semester__academic_year", "incoming__faculty", "destination")
    visible, decisions = Counter(), Counter()
    for change in requests:
        visible[change.offering_id] += 1
        if can(user, "batch.decide_change", change):
            decisions[change.offering_id] += 1
    return visible, decisions


# (group, label) for each column of the requests grid; one with no value on the page is left out.
REQUEST_COLUMNS = (
    ("", "Year"), ("", "Branch"), ("", "Section"), ("", "Type"), ("", "Roll no."), ("", "Student"),
    ("From", "Batch"), ("From", "Mentor"), ("From", "size after"),
    ("To", "Batch"), ("To", "Mentor"), ("To", "size after"),
    ("", "New Leader"), ("", "Student record"), ("", "Reason"),
    ("Asked", "by"), ("Asked", "on"), ("", "Waiting for"),
    ("", "Status"), ("Decision", "by"), ("Decision", "on"),
)
REQUEST_RELATED = (
    "offering__year", "offering__branch", "offering__section", "offering__semester__academic_year",
    "batch", "destination", "enrollment__student__user", "replacement__student__user",
    "requested_by", "decided_by", "outgoing__faculty__user", "incoming__faculty__user",
)
REQUEST_TYPES = {"TRANSFER": "Transfer", "REASSIGNMENT": "Reassign", "ADD": "Add", "REMOVE": "Remove"}
REQUESTS_PER_PAGE = 20


def _day(moment):
    return date_format(timezone.localtime(moment), "j M") if moment else ""


def _request_values(change, row, members, batches, show_section):
    """One request as {(group, label): value}."""
    kinds, waiting = BatchChangeRequest.Kind, change.status == BatchChangeRequest.Status.PENDING
    values = {
        ("", "Type"): REQUEST_TYPES[change.kind],
        ("", "Reason"): change.why,
        ("", "Status"): "" if waiting else change.outcome,
        ("Decision", "on"): _day(change.decided_at),
    }
    if show_section:
        offering = change.offering
        values["", "Year"] = str(offering.year).removesuffix(" Year")
        values["", "Branch"] = offering.branch.code if offering.branch_id else "Prime"
        values["", "Section"] = offering.section.label
    if change.enrollment_id:
        values["", "Roll no."] = change.enrollment.student.roll_number
        values["", "Student"] = change.enrollment.student.user.full_name
    if change.replacement_id:
        values["", "New Leader"] = change.replacement.student.user.full_name
    if waiting and change.cause in BatchChangeRequest.INELIGIBLE_CAUSES:
        values["", "Student record"] = change.enrollment.student.get_status_display()
    if not change.is_direct:
        values["Asked", "by"], values["Asked", "on"] = change.asked_by.full_name, _day(change.requested_at)
    if waiting:
        values["", "Waiting for"] = "You" if row["is_mine"] else row["waiting_for"]
    elif change.decided_by_id and change.status != BatchChangeRequest.Status.EXPIRED:
        values["Decision", "by"] = change.decided_by.full_name

    def side(group, number, assignment, batch_id, step):
        values[group, "Batch"], values[group, "Mentor"] = number or "", assignment.faculty.user.full_name
        if waiting and change.kind == kinds.REASSIGNMENT:
            count = batches[assignment.pk] + step
            values[group, "size after"] = f"{count} Batch{'' if count == 1 else 'es'}"
        elif waiting:
            count = members.get(batch_id, 0) + step
            values[group, "size after"] = f"{count} student{'' if count == 1 else 's'}"

    if change.kind == kinds.ADD:
        side("To", change.batch_number, change.outgoing, change.batch_id, 1)
    else:
        side("From", change.batch_number, change.outgoing, change.batch_id, -1)
        if change.kind != kinds.REMOVE:
            side("To", change.destination_number, change.incoming, change.destination_id, 1)
    return values


def request_rows(user, requests):
    """Requests with what this viewer can do about each one that is still waiting."""
    waiting = [c for c in requests if c.status == BatchChangeRequest.Status.PENDING]
    told = {
        key: at
        for (_, key), at in sorted(
            reminders.recent(
                {u.pk for c in waiting for u in changes.deciders(c)}, [changes.reminder_key(c) for c in waiting]
            ).items(), key=lambda item: item[1]
        )
    }
    rows = []
    for c in requests:
        pending = c.status == BatchChangeRequest.Status.PENDING
        transfer = c.kind == BatchChangeRequest.Kind.TRANSFER
        rows.append({
            "change": c,
            "waiting_for": (c.transfer_decider.full_name if transfer else "Head of Projects") if pending else "",
            "told_at": told.get(changes.reminder_key(c)),
            "is_mine": pending and policies.waits_for(user, c),
            "may_decide": pending and can(user, "batch.decide_change", c),
            "may_withdraw": pending and can(user, "batch.withdraw_change", c),
            "may_remind": pending and can(user, "batch.remind_change", c),
        })
    return rows


def request_grid(request, requests, waiting, query, show_section=False):
    """One page of the current requests, the viewer's own decisions first, or of the past ones (?show=past).

    `query` is the page's own query string, kept by the Current, Past and page links.
    """
    user = request.user
    number, wanted = request.GET.get("page"), to_int(request.GET.get("request"))
    past = request.GET.get("show") == "past"
    if wanted and not number:  # a notification names its request, wherever that is now
        past = requests.filter(pk=wanted).exclude(status=BatchChangeRequest.Status.PENDING).exists()
    if past:
        ordered = requests.exclude(status=BatchChangeRequest.Status.PENDING).order_by("-requested_at", "-pk")
    else:
        ordered = requests.filter(status=BatchChangeRequest.Status.PENDING).order_by(
            Case(
                When(pk__in=[c.pk for c in waiting if policies.waits_for(user, c)], then=Value(0)),
                When(pk__in=[c.pk for c in waiting if can(user, "batch.decide_change", c)], then=Value(1)),
                default=Value(2),
            ),
            "-requested_at", "-pk",
        )
    if wanted and not number:
        keys = list(ordered.values_list("pk", flat=True))
        number = keys.index(wanted) // REQUESTS_PER_PAGE + 1 if wanted in keys else 1
    page = Paginator(ordered, REQUESTS_PER_PAGE).get_page(number)
    rows = request_rows(user, list(page.object_list))
    pending = [] if past else [row["change"] for row in rows]
    members = dict(
        Batch.objects.filter(pk__in={pk for c in pending for pk in (c.batch_id, c.destination_id)})
        .annotate(n=Count("members")).values_list("pk", "n")
    )
    batches = dict(
        MentorAssignment.objects.filter(pk__in={pk for c in pending for pk in (c.outgoing_id, c.incoming_id)})
        .annotate(n=Count("batches")).values_list("pk", "n")
    )
    for row in rows:
        row["values"] = _request_values(row["change"], row, members, batches, show_section)
    page.object_list = rows
    return {
        "request_page": page,
        "request_past": past,
        "request_query": query,
        "querystring": f"{query}&show=past" if past else query,
        **_request_table(rows),
    }


def _request_table(rows):
    """The columns these rows use, under their group headings; each row gets its cells in that order."""
    columns = [column for column in REQUEST_COLUMNS if any(row["values"].get(column) for row in rows)]
    for row in rows:
        change = row["change"]
        ends = change.batch_id, change.destination_id
        source, target = reversed(ends) if change.kind == BatchChangeRequest.Kind.ADD else ends
        opens = {("From", "Batch"): source, ("To", "Batch"): target}
        board = reverse("batches:board", args=[change.offering_id])
        row["cells"] = [
            {
                "label": " ".join(filter(None, column)), "value": row["values"].get(column, ""),
                "url": f"{board}?view=batches&batch={opens[column]}" if opens.get(column) else "",
            }
            for column in columns
        ]
    return {
        "request_heads": [
            {"group": group, "labels": [label for _, label in cols]}
            for group, cols in groupby(columns, key=lambda column: column[0])
        ],
        "request_actions": any(row["may_decide"] or row["may_withdraw"] or row["may_remind"] for row in rows),
    }


def year_rows(offerings, pending_counts):
    grouped = defaultdict(list)
    for offering in offerings:
        grouped[offering.year].append(offering)

    def counts(sections):
        statuses = Counter(o.tile.key for o in sections)
        return {
            "sections": len(sections),
            "finalised": statuses["finalised"],
            "awaiting": statuses["awaiting"],
            "unassigned": sum(o.unassigned for o in sections),
            "batches": sum(o.batch_count for o in sections),
            "students": sum(o.students for o in sections),
            "mentors": len({a.faculty_id for o in sections for a in o.active_mentors}),
            "changes": sum(pending_counts.get(o.pk, 0) for o in sections),
        }

    rows = [{"year": year, **counts(sections)} for year, sections in grouped.items()]
    return rows, counts(offerings)


def branch_value(offering):
    return str(offering.branch_id or 0)


def branch_name(offering):
    return offering.branch.code if offering.branch_id else "Prime"


def section_anchor(offering):
    if offering.pk is None:
        return f"section-setup-{offering.year_id}-{branch_value(offering)}-{offering.section_id}"
    return f"section-{offering.pk}"


def with_query(url, params, anchor=""):
    query = urlencode({k: v for k, v in params.items() if v != "" and v is not None})
    return url + (f"?{query}" if query else "") + (f"#{anchor}" if anchor else "")


def to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def safe_back(request):
    raw = request.POST.get("back") or request.GET.get("back") or ""
    return urlencode([(key, value) for key, value in parse_qsl(raw) if key in BACK_KEYS])


def overview_url(back, anchor=""):
    params = dict(parse_qsl(back))
    return_anchor = params.pop("return_anchor", "")
    if return_anchor == "batch-worklist":
        anchor = "batch-selection"
    elif return_anchor in ("batch-search-results", "batch-selection"):
        anchor = return_anchor
    return with_query(reverse("batches:formation"), {"list": 1, **params}, anchor)


def section_url(offering, *, view="", back="", anchor="", **params):
    if offering.pk is None:
        url = reverse("batches:section_setup", args=[offering.year_id, offering.branch_id or 0, offering.section_id])
    else:
        url = reverse("batches:board", args=[offering.pk])
    return with_query(url, {"view": view, "back": back, **params}, anchor)


def mentor_setup_url(offering):
    return with_query(
        reverse("batches:mentor_assignment"),
        {"semester": offering.semester_id, "year": offering.year_id, "branch": branch_value(offering),
         "section": offering.section_id},
        f"row-{offering.year_id}-{branch_value(offering)}-{offering.section_id}",
    )


def roster_students(offerings, *, unassigned=False):
    groups = defaultdict(list)
    for o in offerings:
        groups[(o.year_id, o.student_semester_no, o.branch_id)].append(o.section_id)
    scope = Q(pk__in=[])
    for (year_id, term, branch_id), section_ids in groups.items():
        placement = Q(current_year_id=year_id, current_semester_no=term, current_section_id__in=section_ids)
        if branch_id is not None:
            placement &= Q(branch_id=branch_id)
        scope |= placement
    removed = services.ineligible_removals().filter(
        offering_id__in=_ids(offerings), enrollment__student_id=OuterRef("pk")
    )
    students = Student.objects.filter(scope, status=Student.Status.ACTIVE).select_related(
        "user", "current_section", "branch"
    ).annotate(removal_cause=Subquery(removed.values("cause")[:1]))
    if unassigned:
        memberships = _members().filter(batch__offering_id__in=_ids(offerings)).order_by()
        students = students.filter(removal_cause__isnull=True).exclude(
            pk__in=memberships.values("enrollment__student_id")
        )
    return students


def student_rows(offerings, students):
    by_cohort = {_offering_key(o): o for o in offerings}
    by_student = {
        member.enrollment.student_id: member.batch
        for member in _members().filter(
            batch__offering_id__in=_ids(offerings), enrollment__student_id__in=students.values("pk")
        )
        .select_related(
            "enrollment", "batch__mentor_assignment__faculty__user", "batch__leader", "batch__project",
            "batch__offering__semester__academic_year",
        )
    }
    return [
        {
            "student": student,
            "offering": by_cohort[_student_key(student)],
            "batch": by_student.get(student.pk),
            "removal_reason": BatchChangeRequest.Cause(student.removal_cause).label if student.removal_cause else "",
        }
        for student in students
    ]


def batches_for(offerings):
    return Batch.objects.filter(offering_id__in=_ids(offerings)).select_related(
        "offering__year", "offering__branch", "offering__section", "offering__semester__academic_year",
        "mentor_assignment__faculty__user", "project", "leader",
    )


def mentor_rows(offerings):
    assignments = [a for o in offerings for a in o.active_mentors]
    counts = (
        Batch.objects.filter(mentor_assignment__in=assignments)
        .order_by().values("mentor_assignment_id")
        .annotate(batches=Count("pk", distinct=True), students=Count("members"))
    )
    by_assignment = {c["mentor_assignment_id"]: c for c in counts}
    for offering in offerings:
        for assignment in offering.active_mentors:
            yield {
                "offering": offering,
                "assignment": assignment,
                "batches": by_assignment.get(assignment.pk, {}).get("batches", 0),
                "students": by_assignment.get(assignment.pk, {}).get("students", 0),
                "status": _mentor_status(offering, assignment),
            }


def _mentor_status(offering, assignment):
    if offering.formation_status == SectionOffering.Status.OPEN and assignment not in offering.pending_mentors:
        return "Confirmed"
    return offering.tile.label


def assignment_url(user, offering, student_id, back):
    if offering.pk is None or not offering.unassigned:
        return ""
    if can(user, "batch.allocate", offering) and offering.batch_count:
        return section_url(offering, view="batches", back=back, anchor="assign-students", select_student=student_id)
    if not can(user, "batch.remind") and can(user, "batch.create", offering):
        return section_url(offering, view="batches", back=back, anchor="assign-students", select_student=student_id)
    return ""


def student_url(offering, student, back):
    """The Section page with this student's Batch open and their row marked."""
    return section_url(
        offering, view="batches", back=back, student=student.roll_number, anchor=f"student-{student.pk}"
    )


def student_actions(user, row, back):
    student, offering, batch = row["student"], row["offering"], row["batch"]
    url = student_url(offering, student, back)
    actions = [{"label": "Open", "href": url}]
    if row["removal_reason"]:
        return actions
    if batch is None:
        assign = assignment_url(user, offering, student.pk, back)
        if assign:
            actions.append({"label": "Assign", "href": assign})
    elif can(user, "batch.correct", batch):
        actions.extend(correction_actions(batch, "students", back, student=student))
    return actions


def locate_student(user, batch, roll, back):
    """Why a student is not on this Batch's Add list, and the step this viewer can take.

    `action` is a link for Admin. Everyone else gets a form: `pull` asks for the student, and `report` sends
    the finding to Admin with `report` as the page that puts it right.
    """
    admin = can(user, "student.manage")

    def fix(text, label, view, *args):
        href = reverse(f"academics:{view}", args=args)
        return {"text": text, "action": {"label": label, "href": href}} if admin else {"text": text, "report": href}

    student = Student.objects.select_related(
        "user", "branch", "current_year", "current_section"
    ).filter(roll_number__iexact=roll).first()
    if student is None:
        return fix(f"No student has the roll number {roll}.", "Add student record", "student_create")
    name = f"{student.roll_number} {student.user.full_name}"
    if student.status != Student.Status.ACTIVE:
        text = f"{name} is {student.get_status_display()}. Only Active students can join a Batch."
        return fix(text, "Change status", "student_status", student.pk)
    member = BatchMember.objects.filter(
        enrollment__student=student, batch__offering__semester=batch.offering.semester_id
    ).select_related("batch__offering__section", "batch__mentor_assignment__faculty__user").first()
    if member is None:
        cause = services.ineligible_removals().filter(
            offering=batch.offering, enrollment__student=student
        ).values_list("cause", flat=True).first()
        if cause:
            return {"text": f"{name} was removed as {BatchChangeRequest.Cause(cause).label} in this Section."}
        if changes.students_without_batch(batch.offering).filter(pk=student.pk).exists():
            return {"text": f"{name} has no Batch and can be added above.", "student": student.pk}
        text = f"{name} is not in this Section. Their record says {student.placement}."
        return fix(text, "Edit student record", "student_edit", student.pk)
    current = member.batch
    if current.pk == batch.pk:
        return {"text": f"{name} is already in this Batch."}
    mentor = current.mentor_assignment.faculty.user.full_name
    text = f"{name} is in Batch {current.number} of {current.offering}, with {mentor}."
    if can(user, "batch.correct", current):
        href = with_query(
            reverse("batches:admin_move", args=[current.pk]),
            {"student": student.pk, "to": batch.pk, "view": "batches", "back": back},
        )
        return {"text": text, "action": {"label": f"Move to Batch {batch.number}", "href": href}}
    if current.offering_id != batch.offering_id:
        return {"text": text, "report": reverse("academics:student_edit", args=[student.pk])}
    own = current.mentor_assignment_id == batch.mentor_assignment_id
    at_once = own or can(user, "batch.change_member", batch)
    others = current.members.select_related("enrollment__student__user").filter(enrollment__eligibility="ELIGIBLE")
    return {
        "text": text,
        "pull": member.enrollment_id,
        "label": f"Move to Batch {batch.number}" if at_once else "Ask for this student",
        "leaders": [m.enrollment for m in others.exclude(pk=member.pk)] if current.leader_id == student.pk else [],
        "leader_of": current.number,
    }


def current_settings(batch, *keys):
    """[(label, value)] of what is set now, for the top of a form that changes it."""
    leader = batch.leader
    values = {
        "mentor": ("Current Mentor", batch.mentor_assignment.faculty.user.full_name),
        "leader": ("Current Leader", f"{leader.roll_number} {leader.user.full_name}" if leader else "None"),
        "students": ("Students", batch.members.count()),
    }
    return [values[key] for key in keys]


def correction_actions(batch, view, back, student=None):
    params = {"view": view, "back": back}
    if student is not None:
        params["student"] = student.pk
    return [
        {"label": label, "href": with_query(reverse(f"batches:admin_{action}", args=[batch.pk]), params)}
        for action, label in (("mentor", "Change mentor"), ("leader", "Change leader"), ("move", "Move student"))
    ]


def search_results(user, offerings, query, back):
    """Keep exact roll and Batch number matches ahead of partial results."""
    students = roster_students(offerings).filter(Q(roll_number__icontains=query) | Q(user__full_name__icontains=query))
    students = students.order_by(Case(When(roll_number__iexact=query, then=0), default=1), "roll_number")
    student_hits = []
    for row in student_rows(offerings, students[:SEARCH_LIMIT]):
        student, batch = row["student"], row["batch"]
        student_hits.append({
            **row,
            "title": student.user.full_name, "roll": student.roll_number,
            "unassigned": batch is None and not row["removal_reason"],
            "actions": student_actions(user, row, back),
        })

    number_match = fullmatch(r"(?:batch\s+)?([0-9]{1,10})", query.lower())
    batch_filter = Q(project__title__icontains=query)
    if number_match:
        number = int(number_match[1])
        batch_filter |= Q(number=number)
    batches = batches_for(offerings).filter(batch_filter)
    if number_match:
        batches = batches.order_by(Case(When(number=number, then=0), default=1), "offering", "number")
    batch_hits = []
    for batch in batches[:SEARCH_LIMIT]:
        url = section_url(batch.offering, view="batches", back=back, anchor=f"batch-{batch.pk}", batch=batch.pk)
        actions = [{"label": "Open", "href": url}]
        if can(user, "batch.correct", batch):
            actions.extend(correction_actions(batch, "batches", back))
        batch_hits.append({
            "title": f"Batch {batch.number}", "offering": batch.offering, "batch": batch, "actions": actions,
        })

    mentor_hits = []
    for offering in offerings:
        for assignment in offering.active_mentors:
            name = assignment.faculty.user.full_name
            if query.casefold() in name.casefold():
                url = section_url(offering, back=back, anchor=f"mentor-{assignment.pk}")
                mentor_hits.append({"title": name, "offering": offering, "actions": [{"label": "Open", "href": url}]})

    exact_students = [hit for hit in student_hits if hit["roll"].casefold() == query.casefold()]
    partial_students = student_hits[len(exact_students):]
    exact_batches = [hit for hit in batch_hits if number_match and hit["batch"].number == number]
    partial_batches = batch_hits[len(exact_batches):]
    mixed = [hit for group in zip_longest(partial_students, partial_batches, mentor_hits) for hit in group if hit]
    return (exact_students + exact_batches + mixed)[:SEARCH_LIMIT]


def report_rows(report, offerings, user, *, unassigned=False):
    """Shared data for the count drill-downs and the four export formats."""
    if report == "students":
        headers = ["Roll number", "Name", "Year", "Branch", "Section", "Batch", "Leader", "Mentor", "Project"]
        rows = []
        for row in student_rows(offerings, roster_students(offerings, unassigned=unassigned)):
            student, offering, batch = row["student"], row["offering"], row["batch"]
            rows.append([
                student.roll_number, student.user.full_name, str(offering.year), student.branch.code,
                offering.section.label,
                batch.number if batch else "", batch.leader.roll_number if batch and batch.leader_id else "",
                batch.mentor_assignment.faculty.user.full_name if batch else "", _project_title(batch),
            ])
        return "Students", headers, rows
    if report == "batches":
        headers = ["Year", "Branch", "Section", "Batch", "Project", "Leader", "Mentor", "Members"]
        rows = []
        for batch in batches_for(offerings).prefetch_related("members__enrollment__student"):
            offering = batch.offering
            rows.append([
                str(offering.year), branch_name(offering), offering.section.label, batch.number, _project_title(batch),
                batch.leader.roll_number if batch.leader_id else "", batch.mentor_assignment.faculty.user.full_name,
                ", ".join(m.enrollment.student.roll_number for m in batch.members.all()),
            ])
        return "Batches", headers, rows
    if report == "mentors":
        headers = ["Mentor", "Year", "Branch", "Section", "Batches", "Students", "Confirmation"]
        rows = []
        for row in mentor_rows(offerings):
            offering, assignment = row["offering"], row["assignment"]
            rows.append([
                assignment.faculty.user.full_name, str(offering.year), branch_name(offering), offering.section.label,
                row["batches"], row["students"], row["status"],
            ])
        return "Mentors", headers, rows

    headers = ["Kind", "Year", "Branch", "Section", "Person", "Detail"]
    rows = []
    sections = [o for o in offerings if o.unassigned]
    for row in student_rows(sections, roster_students(sections, unassigned=True)):
        student = row["student"]
        rows.append(_pending_row("Unassigned student", row["offering"], student.user.full_name, student.roll_number))
    for offering in offerings:
        if offering.tile.key == "awaiting":
            rows.extend(
                _pending_row("Pending confirmation", offering, a.faculty.user.full_name, "Confirm Batches")
                for a in offering.pending_mentors
            )
    pending = changes.visible_requests(user).filter(
        offering_id__in=_ids(offerings), status="PENDING"
    ).select_related("offering__year", "offering__branch", "offering__section", "outgoing__faculty__user")
    for change in pending:
        rows.append(_pending_row(
            change.get_kind_display(), change.offering, change.outgoing.faculty.user.full_name, change.why
        ))
    return "Pending work", headers, rows


def _project_title(batch):
    return getattr(getattr(batch, "project", None), "title", "")


def _pending_row(kind, offering, name, detail):
    return [kind, str(offering.year), branch_name(offering), offering.section.label, name, detail]
