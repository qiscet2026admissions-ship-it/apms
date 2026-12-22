"""Set up one Section from its row on the Review page's Sections tab: sessions, Reviewers, then Schedule.

Routing and display only. Every change goes through the same services and rules as the Sessions and
Reviewers pages (scheduling.save_session, scheduling.assign_reviewer, scheduling.publish).
"""

from urllib.parse import urlencode

from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty
from apps.batches.models import Batch, SectionOffering
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.core.templatetags.apms import by_department

from . import scheduling
from .forms_schedule import SessionForm
from .models import ReviewSession
from .sections_tab import STATES

NOTE_KEY = "review_section_note"
TYPED = ("date", "start_time", "minutes", "venue")  # session fields carried back to the form
ROW_ACTIONS = {"row_session", "row_reviewers"}

MISSING = {  # what the session form says for each field left empty or wrong (as on the Sessions page)
    "date": "Enter the date.",
    "start_time": "Enter the start time.",
    "minutes": "Enter a length from 15 to 600 minutes.",
    "venue": "Choose a venue.",
}


OUTSIDE = ("formation", "mentor")  # needs fixed on another page, not in the Section panel


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def ranges(numbers):
    """Batch numbers as short ranges: [1, 2, 3, 5, 7, 8] → "1–3, 5, 7–8"."""
    runs = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in runs)


def active_reviewers():
    """Active faculty with the Reviewer role: the only people a Reviewer dropdown offers (BR-143)."""
    return list(
        Faculty.objects.filter(status="ACTIVE", user__userrole__role__code=roles.REVIEWER)
        .select_related("user", "department")
        .order_by("user__full_name")
    )


def row_url(review, offering_pk, data=None, carry=None):
    """The Sections tab opened on one Section's row, keeping the list filters that were in use."""
    data = data or {}
    keep = {k: str(_int(data.get(k))) for k in ("year", "branch") if _int(data.get(k)) is not None}
    if data.get("status") in STATES:
        keep["status"] = data["status"]
    query = urlencode({"tab": "sections", **keep, **(carry or {}), "sec": offering_pk})
    return f"{reverse('reviews:detail', args=[review.pk])}?{query}#sec-{offering_pk}"


def leave_note(request, offering_pk, level, texts):
    """The outcome of a row action, shown inside that row's panel on the next page (not at the page top)."""
    request.session[NOTE_KEY] = {"sec": offering_pk, "level": level, "texts": [t for t in texts if t]}


def take_note(request, offering_pk):
    note = request.session.pop(NOTE_KEY, None)
    return note if note and note.get("sec") == offering_pk else None


def handle(request, review):
    """POST from a Section's panel: add a session or save Reviewers. Returns the URL to go back to."""
    action = request.POST.get("action")
    offering = get_object_or_404(SectionOffering, pk=_int(request.POST.get("offering")), semester=review.semester)
    carry = {}
    try:
        if action == "row_session":
            from .policies import allow_timetable

            allow_timetable(request.user, review, offering, "review.schedule")
            typed = {k: request.POST.get(k, "") for k in TYPED}
            carry = typed  # a mistake comes back with what was typed
            form = SessionForm(request.POST)
            if not form.is_valid():
                raise ActionNotAllowed(" ".join(MISSING[f] for f in SessionForm.base_fields if f in form.errors))
            batches = list(Batch.objects.filter(pk__in=request.POST.getlist("batches"), offering=offering))
            saved = scheduling.save_session(request.user, review, offering, batches=batches, **form.cleaned_data)
            carry = {**typed, "start_time": f"{saved.end_time:%H:%M}"}  # the next slot, same day and venue
            label = ranges(b.number for b in batches)
            leave_note(
                request, offering.pk, "success", [f"Session saved for Batch{'es' if len(batches) > 1 else ''} {label}."]
            )
        elif action == "row_reviewers":
            from .policies import allow_timetable

            allow_timetable(request.user, review, offering, "review.assign_reviewers")
            saved, refused = save_reviewers(request, review, offering)
            if saved:
                texts = [f"Reviewer saved for {saved} Batch{'es' if saved != 1 else ''}.", *refused]
            else:
                texts = refused or ["No Reviewer was changed."]
            leave_note(request, offering.pk, "danger" if refused else "success" if saved else "info", texts)
    except ActionNotAllowed as exc:
        leave_note(request, offering.pk, "danger", [exc.reason])
    return row_url(review, offering.pk, request.POST, carry)


def save_reviewers(request, review, offering):
    """Save the panel's Reviewer choices: only changed Batches; each refusal is reported on its own."""
    by_pk = {f.pk: f for f in active_reviewers()}
    saved, refused = 0, []
    for batch in offering.batches.select_related("mentor_assignment__faculty").order_by("number"):
        mentor = getattr(getattr(batch, "mentor_assignment", None), "faculty_id", None)
        # The Batch's own select is the source of truth (the page's script fills it from "Same Reviewer for
        # all"); the group choice only fills a Batch left at "Choose…", for browsers without the script.
        chosen = _int(request.POST.get(f"reviewer-{batch.pk}"))
        if chosen is None and mentor:
            chosen = _int(request.POST.get(f"mentor-reviewer-{mentor}"))
        current = scheduling.reviewer_for(review, batch)
        if chosen is None or (current and current.pk == chosen):
            continue
        try:
            if chosen not in by_pk:
                raise ActionNotAllowed(f"Batch {batch.number}: choose an active Reviewer.")
            scheduling.assign_reviewer(request.user, review, batch, by_pk[chosen])
            saved += 1
        except ActionNotAllowed as exc:
            refused.append(exc.reason)
    return saved, refused


def _same_reviewer(batches):
    reviewers = {b.reviewer.pk if b.reviewer else None for b in batches}
    return batches[0].reviewer if len(batches) > 1 and len(reviewers) == 1 and None not in reviewers else None


def _mixed(batches):
    """True when the Batches already have two or more different Reviewers."""
    return len({b.reviewer.pk for b in batches if b.reviewer}) > 1


def _batches(n):
    return f"{n} Batch{'es' if n != 1 else ''}"


def schedule_needs(sessions, reviewers, needs=()):
    """Why a Section's Schedule button is off, in one line. What is outside the panel (Batches not final, no Mentor)
    is said plainly; otherwise the steps above already say what is left, so this only points at them."""
    outside = [NEEDS_OUTSIDE[k] for k in needs if k in NEEDS_OUTSIDE]
    if outside:
        return " ".join(outside)
    return "Schedule is off until the steps above are done." if sessions or reviewers else ""


NEEDS_OUTSIDE = {
    "formation": "Schedule is off until Batches are finalised.",
    "mentor": "Schedule is off until every Batch has an active Mentor.",
}


def scheduled_detail(review, offering, with_reviewers, viewer=None, role=None):
    """A scheduled Section's sessions and (for those who set it up) each Batch's Reviewer, read-only."""
    sessions = list(
        review.sessions.filter(offering=offering, status=ReviewSession.Status.SCHEDULED)
        .select_related("venue")
        .prefetch_related("batches")
        .order_by("date", "start_time")
    )
    for s in sessions:
        s.batch_label = ranges(b.number for b in s.batches.all())
    batches = []
    if with_reviewers:
        assigned = {
            a.batch_id: a.reviewer
            for a in review.reviewer_assignments.filter(batch__offering=offering).select_related("reviewer__user")
        }
        by_reviewer = {}  # one line per Reviewer: "Dr. X · Batches 1–6"
        for b in offering.batches.order_by("number"):
            reviewer = assigned.get(b.pk)
            by_reviewer.setdefault(reviewer.user.full_name if reviewer else "No Reviewer yet", []).append(b.number)
        batches = [(name, ranges(numbers), len(numbers)) for name, numbers in by_reviewer.items()]
    # Once a session date has come, the Section is in evaluation: say how many evaluations are in.
    evaluation = None
    if any(s.date <= timezone.localdate() for s in sessions):
        from apps.evaluations.models import Evaluation

        per_batch = int(bool(review.mentor_evaluates)) + int(bool(review.reviewer_evaluates))
        evaluation = {
            "submitted": Evaluation.objects.filter(
                review=review, batch__offering=offering, status=Evaluation.Status.SUBMITTED
            ).count(),
            "total": offering.batches.count() * per_batch,
            "url": reverse("evaluations:progress", args=[review.pk]),
        }
        faculty = Faculty.objects.filter(user=viewer).first() if viewer is not None and not with_reviewers else None
        if faculty is not None:  # a Mentor or Reviewer: their own Batches and evaluations, not the Section's
            mine = set()
            # The role in use decides which duty counts, as on the dashboard and the evaluations list.
            as_mentor = review.mentor_evaluates and role != roles.REVIEWER
            as_reviewer = review.reviewer_evaluates and role != roles.MENTOR
            if as_mentor:
                mine.update(offering.batches.filter(mentor_assignment__faculty=faculty).values_list("number", "pk"))
            due = len(mine)
            if as_reviewer:
                reviewing = set(
                    review.reviewer_assignments.filter(batch__offering=offering, reviewer=faculty).values_list(
                        "batch__number", "batch_id"
                    )
                )
                due += len(reviewing)
                mine |= reviewing
            evaluation = {
                "submitted": Evaluation.objects.filter(
                    review=review, batch__offering=offering, evaluator=faculty, status=Evaluation.Status.SUBMITTED,
                    kind__in=[k for k, on in (("MENTOR", as_mentor), ("REVIEWER", as_reviewer)) if on],
                ).count(),
                "total": due,
                "mine": ranges(n for n, _ in sorted(mine)),
                "url": reverse("evaluations:list"),
            }
    return {"sessions": sessions, "reviewers": batches, "evaluation": evaluation}


def panel(request, review, row, may_schedule, may_assign):
    """What the open Section's panel shows: its sessions, each Batch's Reviewer and the forms to fill them."""
    offering = row["offering"]
    batches = list(offering.batches.select_related("mentor_assignment__faculty__user").order_by("number"))
    sessions = list(
        review.sessions.filter(offering=offering, status=ReviewSession.Status.SCHEDULED)
        .select_related("venue")
        .prefetch_related("batches")
        .order_by("date", "start_time")
    )
    in_session = {b.pk for s in sessions for b in s.batches.all()}
    for s in sessions:
        s.batch_label = ranges(b.number for b in s.batches.all())
    assigned = {
        a.batch_id: a.reviewer
        for a in review.reviewer_assignments.filter(batch__offering=offering).select_related("reviewer__user")
    }
    for b in batches:
        b.reviewer = assigned.get(b.pk)
        b.field_name = f"reviewer-{b.pk}"
        b.label = f"Reviewer for Batch {b.number}"
    groups = {}  # Batches by Mentor, as on the Reviewers page
    for b in batches:
        mentor = getattr(getattr(b, "mentor_assignment", None), "faculty", None)
        groups.setdefault(mentor, []).append(b)
    options = []
    if may_assign:
        reviewers = active_reviewers()
        load = dict(review.reviewer_assignments.values_list("reviewer").annotate(n=Count("pk")).order_by())
        names = {}
        for f in reviewers:
            names[f.user.full_name] = names.get(f.user.full_name, 0) + 1
        for f in reviewers:
            f.load = load.get(f.pk, 0)
            f.same_name = names[f.user.full_name] > 1  # the employee ID only tells two of the same name apart
        options = by_department(reviewers, offering.branch.department.code if offering.branch_id else "")
    typed = {k: request.GET[k] for k in TYPED if request.GET.get(k)}
    unscheduled = [b for b in batches if b.pk not in in_session]
    no_reviewer = sum(1 for b in batches if b.reviewer is None)
    return {
        "sessions": sessions,
        "unscheduled": unscheduled,
        "batches": batches,
        # Per Mentor: their Batches and, when every one has the same Reviewer, that Reviewer.
        # Each also says its Batch numbers and whether its Batches already have different Reviewers (opens the per-Batch picks).
        "groups": [(m, bs, _same_reviewer(bs), ranges(b.number for b in bs), _mixed(bs)) for m, bs in groups.items()],
        "no_reviewer": no_reviewer,
        "with_session": len(batches) - len(unscheduled),  # the progress bars at the top of the panel
        "with_reviewer": len(batches) - no_reviewer,
        # What is outside the panel is named once, under "Still missing"; this line says Schedule is off, and what to add.
        "schedule_needs": schedule_needs(
            len(unscheduled), no_reviewer if review.reviewer_evaluates else 0, row["needs"]
        ),
        "session_form": SessionForm(
            auto_id=f"sec{offering.pk}_%s", initial={"minutes": scheduling.DEFAULT_MINUTES} | typed
        ),
        "options": options,
        "may_schedule": may_schedule,
        "may_assign": may_assign,
        "elsewhere": [n for n in row["needs"] if n in OUTSIDE],
        "outside": [text for text, key in zip(row["problems"], row["needs"], strict=True) if key in OUTSIDE],
        "note": take_note(request, offering.pk),
    }
