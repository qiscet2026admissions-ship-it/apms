from types import SimpleNamespace
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.academics.models import Faculty, offering_sort_key, section_choices
from apps.batches.models import Batch, SectionOffering
from apps.core.permissions import ActionNotAllowed, can, require
from apps.core.templatetags.apms import by_department
from apps.years.access import closed_semesters

from . import scheduling
from .forms_schedule import SessionForm, VenueForm
from .models import Review, ReviewSession, Venue
from .policies import allow_timetable, coordinator_year_ids, section_ids_for
from .section_row import MISSING, active_reviewers, leave_note, ranges, row_url, save_reviewers


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _can_edit(user, review, offering, action):
    try:
        allow_timetable(user, review, offering, action)
    except ActionNotAllowed:
        return False
    return True


def _published_lock(user, review, offering):
    """The Section is published and this coordinator may no longer change it."""
    if offering is None or can(user, "review.schedule", review):
        return False
    return offering.year_id in coordinator_year_ids(user) and review.is_published_for(offering)


def _picked(request):
    """Year, branch and section from the query string. Branch "prime" selects a Prime section."""
    picked = {}
    for key in ("year", "branch", "sec"):
        raw = request.GET.get(key)
        picked[key] = "prime" if key == "branch" and raw == "prime" else _int(raw)
    return picked


def _review(request):
    source = Review.objects.filter(semester__academic_year__status="ACTIVE")
    if not can(request.user, "academic_year.manage"):
        source = source.exclude(closed_semesters("semester__"))
    reviews = list(
        source.select_related("semester")
        .order_by("semester__semester_no", "number")
    )
    chosen = next((r for r in reviews if r.pk == _int(request.GET.get("review"))), None)
    chosen = chosen or next((r for r in reviews if r.status != "COMPLETED" and r.semester.status == "ACTIVE"), None)
    return chosen or (reviews[0] if reviews else None), reviews


def _offerings(review):
    return (
        SectionOffering.objects.filter(semester=review.semester, batches__isnull=False)
        .distinct()
        .select_related("year", "branch", "section")
    )


@login_required
def sessions(request):
    require(request.user, "review.view_config")
    review, reviews = _review(request)
    if review is None:
        messages.info(request, "Add reviews to the active semester first.")
        return redirect("reviews:list")
    # Batches are locked by the scheduled job (apms_tick) and checked live; loading this page writes nothing.
    keep = request.POST if request.method == "POST" else request.GET
    shown_section = _int(keep.get("offering")) or _int(keep.get("section"))
    here = f"{reverse('reviews:sessions')}?review={review.pk}" + (f"&section={shown_section}" if shown_section else "")
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "venue":
                form = VenueForm(request.POST)
                if form.is_valid():
                    scheduling.save_venue(request.user, None, form.cleaned_data["name"], form.cleaned_data["capacity"])
                    messages.success(request, "Venue added.")
            elif action == "session":
                offering = get_object_or_404(SectionOffering, pk=request.POST.get("offering"))
                session = ReviewSession.objects.filter(pk=_int(request.POST.get("session")), review=review).first()
                # A mistake comes back with what was typed; a new session goes on to the next Section.
                typed = {k: request.POST.get(k, "") for k in ("date", "start_time", "minutes", "venue")}
                if session is None:
                    here += "&" + urlencode(typed)
                form = SessionForm(request.POST)
                if not form.is_valid():
                    raise ActionNotAllowed(" ".join(MISSING[f] for f in SessionForm.base_fields if f in form.errors))
                batches = list(Batch.objects.filter(pk__in=request.POST.getlist("batches"), offering=offering))
                saved = scheduling.save_session(
                    request.user, review, offering, batches=batches, session=session, **form.cleaned_data
                )
                if session is not None:
                    messages.success(request, "Session saved.")
                else:
                    nxt = _next_to_schedule(review, offering)
                    if nxt is None:
                        messages.success(request, f"Session saved. Every Section of {review} has its sessions.")
                        here = f"{reverse('reviews:sessions')}?review={review.pk}&section={offering.pk}"
                    else:
                        messages.success(request, f"Session saved. Next: {nxt}.")
                        carry = {**typed, "start_time": f"{saved.end_time:%H:%M}"}  # the next slot, same day and venue
                        here = f"{reverse('reviews:sessions')}?review={review.pk}&section={nxt.pk}&" + urlencode(carry)
            elif action == "cancel":
                session = get_object_or_404(ReviewSession, pk=request.POST.get("session"), review=review)
                here = f"{reverse('reviews:sessions')}?review={review.pk}&section={session.offering_id}"
                scheduling.cancel_session(request.user, session)
                messages.success(request, "Session cancelled.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
            rescheduled = _int(request.POST.get("session")) if action == "session" else None
            if rescheduled:  # a refused Reschedule stays open with what was typed
                typed = {k: request.POST.get(k, "") for k in ("date", "start_time", "minutes", "venue")}
                here += f"&edit={rescheduled}&" + urlencode(typed)
        return redirect(here)

    edit = _int(request.GET.get("edit"))
    carried = {k: request.GET[k] for k in ("date", "start_time", "minutes", "venue") if request.GET.get(k)}
    offerings = _scheduling_counts(review)
    visible = section_ids_for(request.user, review)  # None: every Section (Head, Admin)
    if visible is not None:
        offerings = [o for o in offerings if o.pk in visible]
    picked = _picked(request)
    if any(picked.values()):
        offering = _pick_offering(offerings, picked["year"], picked["branch"], picked["sec"])
    else:
        offering = next((o for o in offerings if o.pk == _int(request.GET.get("section"))), None) or _first_to_schedule(
            offerings, set(review.publications.values_list("offering_id", flat=True))
        )
    may_edit = offering is not None and _can_edit(request.user, review, offering, "review.schedule")
    published_lock = _published_lock(request.user, review, offering)
    section = None
    if offering is not None:
        offering_sessions = list(
            review.sessions.filter(offering=offering).select_related("venue").prefetch_related("batches")
        )
        scheduled = {b.pk for x in offering_sessions if x.is_scheduled for b in x.batches.all()}
        batches = list(offering.batches.select_related("mentor_assignment__faculty__user").order_by("number"))
        for x in offering_sessions:
            if may_edit and x.pk == edit:
                x.form = SessionForm(
                    auto_id=f"edit{x.pk}_%s",
                    initial={
                        "date": x.date,
                        "start_time": x.start_time,
                        "venue": x.venue,
                        "minutes": int(
                            (x.end_time.hour * 60 + x.end_time.minute) - (x.start_time.hour * 60 + x.start_time.minute)
                        ),
                    }
                    | carried,  # after a refusal, the values that were typed
                )
                in_session = {b.pk for b in x.batches.all()}
                x.choices = [(b, b.pk in in_session) for b in batches if b.pk not in scheduled or b.pk in in_session]
        for x in offering_sessions:
            numbers = sorted(b.number for b in x.batches.all())
            x.batch_label = f"All {len(batches)} Batches" if len(numbers) == len(batches) > 1 else _ranges(numbers)
        section = {
            "offering": offering,
            "sessions": offering_sessions,
            "editing": next((x for x in offering_sessions if getattr(x, "form", None)), None),
            "unscheduled": [b for b in batches if b.pk not in scheduled],
            "scheduled": len(batches) - len([b for b in batches if b.pk not in scheduled]),
            "total": len(batches),
            "form": SessionForm(
                auto_id=f"new{offering.pk}_%s",
                initial={"minutes": scheduling.DEFAULT_MINUTES}
                | {k: request.GET[k] for k in ("date", "start_time", "minutes", "venue") if request.GET.get(k)},
            ),
            "next": request.GET.get("start_time") and not request.GET.get("edit"),
        }
    return render(
        request,
        "reviews/sessions.html",
        {
            "review": review,
            "reviews": reviews,
            "section": section,
            "pickers": _picker_choices(offerings, offering) if offering else ([], [], []),
            "may_edit": may_edit,
            "published_lock": published_lock,
            "venues": Venue.objects.all(),
            "venue_form": VenueForm(),
            "may_venue": can(request.user, "venue.manage"),
            "edit": edit,
        },
    )


@login_required
def reviewer_assignment(request):
    require(request.user, "review.view_config")
    review, reviews = _review(request)
    if review is None:
        messages.info(request, "Add reviews to the active semester first.")
        return redirect("reviews:list")
    here = f"{reverse('reviews:reviewer_assignment')}?review={review.pk}"
    keep = request.POST if request.method == "POST" else request.GET
    if _int(keep.get("section")):
        here += f"&section={_int(keep.get('section'))}"
    if keep.get("missing") == "1":
        here += "&missing=1"
    reviewers = active_reviewers()
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            reviewer = Faculty.objects.filter(pk=_int(request.POST.get("reviewer"))).first()
            if action in ("batch", "mentor") and reviewer is None:
                raise ActionNotAllowed("Choose a Reviewer.")
            if action == "batch":
                batch = get_object_or_404(Batch, pk=request.POST.get("batch"))
                scheduling.assign_reviewer(request.user, review, batch, reviewer)
                messages.success(request, f"Reviewer saved for Batch {batch.number}.")
            elif action == "mentor":
                n = scheduling.assign_by_mentor(
                    request.user,
                    review,
                    get_object_or_404(Faculty, pk=request.POST.get("mentor")),
                    reviewer,
                )
                messages.success(request, f"Reviewer saved for {n} Batch{'es' if n != 1 else ''}.")
            elif action == "section":
                saved, refused = save_reviewers(
                    request, review, get_object_or_404(SectionOffering, pk=request.POST.get("offering"))
                )
                if saved:
                    messages.success(request, f"Reviewer saved for {saved} Batch{'es' if saved != 1 else ''}.")
                for reason in refused:
                    messages.error(request, reason)
                if not saved and not refused:
                    messages.info(request, "No Reviewer was changed.")
            elif action == "copy":
                source = get_object_or_404(
                    Review, pk=request.POST.get("source"), semester__academic_year=review.semester.academic_year
                )
                copied, skipped = scheduling.copy_assignments(request.user, review, source)
                messages.success(request, f"{copied} assignment{'s' if copied != 1 else ''} copied from {source}.")
                for reason in skipped:
                    messages.warning(request, reason)
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(here)

    # Each Reviewer's current load in this review, shown in every Reviewer dropdown (one query).
    from django.db.models import Count

    load = dict(review.reviewer_assignments.values_list("reviewer").annotate(n=Count("pk")).order_by())
    names = {}
    for f in reviewers:
        names[f.user.full_name] = names.get(f.user.full_name, 0) + 1
    for f in reviewers:
        f.load = load.get(f.pk, 0)
        f.same_name = names[f.user.full_name] > 1  # the employee ID only tells two of the same name apart
    offerings = sorted(_offerings(review), key=offering_sort_key)
    visible = section_ids_for(request.user, review)  # None: every Section (Head, Admin)
    if visible is not None:
        offerings = [o for o in offerings if o.pk in visible]
    counts = _reviewer_counts(review, offerings)
    for o in offerings:
        o.total, o.missing = counts.get(o.pk, (0, 0))
    picked = _picked(request)
    chosen = _int(request.GET.get("section"))
    if any(picked.values()):  # the Year / Branch / Section pickers
        offering = _pick_offering(offerings, picked["year"], picked["branch"], picked["sec"])
    else:
        offering = next((o for o in offerings if o.pk == chosen), None) or _pick_offering(offerings)
    only_missing = request.GET.get("missing") == "1"
    section = None
    if offering is not None:
        # One query for the Section's assignments, not one per Batch.
        assigned = {
            a.batch_id: a.reviewer
            for a in review.reviewer_assignments.filter(batch__offering=offering).select_related("reviewer__user")
        }
        batches = list(
            offering.batches.select_related("mentor_assignment__faculty__user", "project").order_by("number")
        )
        for b in batches:
            b.reviewer = assigned.get(b.pk)
            b.number_label = str(b.number)
            b.field_name = f"reviewer-{b.pk}"
        mentors = sorted({b.mentor_assignment.faculty for b in batches}, key=lambda f: f.user.full_name)
        shown = [b for b in batches if not (only_missing and b.reviewer)]
        section = {
            "offering": offering,
            "batches": shown,
            # Batches grouped under their Mentor; the group's select fills its Batch selects (saved with the rest)
            # and shows the Reviewer they all share, if any.
            "groups": [(m, g, _shared_reviewer(g)) for m in mentors for g in [_mentor_batches(shown, m)]],
            "mentors": mentors,
            "assigned": len(batches) - offering.missing,
            "total": len(batches),
            # Built once per page and shared by every Reviewer dropdown on it.
            "options": by_department(reviewers, offering.branch.department.code if offering.branch_id else ""),
        }
    return render(
        request,
        "reviews/reviewer_assignment.html",
        {
            "review": review,
            "reviews": reviews,
            "offerings": offerings,
            "pickers": _picker_choices(offerings, offering) if offering else ([], [], []),
            "section": section,
            "only_missing": only_missing,
            "assignment_count": sum(o.total - o.missing for o in offerings),  # from the counts above, no extra query
            "reviewers": reviewers,
            "may_edit": offering is not None and _can_edit(request.user, review, offering, "review.assign_reviewers"),
            "may_copy": can(request.user, "review.assign_reviewers", review),
            "published_lock": _published_lock(request.user, review, offering),
            "sources": list(
                Review.objects.filter(
                    semester__academic_year=review.semester.academic_year, reviewer_assignments__isnull=False
                )
                .exclude(pk=review.pk)
                .distinct()
                .select_related("semester")
                .order_by("semester__semester_no", "number")
            ),
        },
    )


@login_required
def publish(request, pk):
    review = get_object_or_404(Review, pk=pk)
    from_row = request.POST.get("row") == "1"  # the Schedule button inside a Section's panel
    if request.method == "POST":
        try:
            if request.POST.get("section") == "ready":
                sections = scheduling.publish_ready(request.user, review)
            else:
                offering = get_object_or_404(
                    SectionOffering, pk=_int(request.POST.get("section")), semester=review.semester
                )
                scheduling.publish(request.user, review, offering)
                sections = [offering]
        except ActionNotAllowed as exc:
            if from_row:
                leave_note(request, _int(request.POST.get("section")), "danger", [exc.reason])
            else:
                messages.error(request, exc.reason)
        else:
            n = len(sections)
            text = (
                f"Scheduled {sections[0] if n == 1 else f'{n} Sections'}. "
                f"{'Its' if n == 1 else 'Their'} students, Mentors and Reviewers are notified."
            )
            if from_row:
                # On to the next Section that still needs something, its panel open.
                nxt = _next_needing_action(review, sections[0])
                if nxt is not None:
                    leave_note(request, nxt.pk, "success", [f"Scheduled {sections[0]}. Next: {nxt}."])
                    return redirect(row_url(review, nxt.pk, request.POST))
                messages.success(request, text)
                return redirect(reverse("reviews:detail", args=[review.pk]) + "?tab=sections")
            messages.success(request, text)
    one = _int(request.POST.get("section"))
    if one:
        return redirect(row_url(review, one, request.POST if from_row else None))
    return redirect(reverse("reviews:detail", args=[review.pk]) + "?tab=sections")


def _next_needing_action(review, after):
    """The next unscheduled Section after `after` in list order (wrapping round), or None."""
    rows = scheduling.section_readiness(review)
    order = [r["offering"] for r in rows]
    at = next((i for i, o in enumerate(order) if o.pk == after.pk), -1)
    waiting = {r["offering"].pk for r in rows if not r["publication"]}
    return next((o for o in order[at + 1 :] + order[: at + 1] if o.pk in waiting), None)


def _scheduling_counts(review):
    """The review's Sections in order, each with .total Batches and .missing without a session (three queries)."""
    offerings = sorted(_offerings(review), key=offering_sort_key)
    totals = dict(
        Batch.objects.filter(offering__in=offerings).values_list("offering").annotate(n=Count("pk")).order_by()
    )
    scheduled = dict(
        Batch.objects.filter(
            offering__in=offerings,
            review_sessions__review=review,
            review_sessions__status=ReviewSession.Status.SCHEDULED,
        )
        .values_list("offering")
        .annotate(n=Count("pk", distinct=True))
        .order_by()
    )
    for o in offerings:
        o.total = totals.get(o.pk, 0)
        o.missing = o.total - scheduled.get(o.pk, 0)
    return offerings


def _next_to_schedule(review, after):
    """The next Section (after `after`, wrapping round) that still has Batches without a session, or None."""
    offerings = _scheduling_counts(review)
    at = next((i for i, o in enumerate(offerings) if o.pk == after.pk), -1)
    return next((o for o in offerings[at + 1 :] + offerings[: at + 1] if o.missing), None)


def _first_to_schedule(offerings, published):
    """A Section the review is published for that still needs sessions, else the first that needs them."""
    return next((o for o in offerings if o.pk in published and o.missing), None) or _pick_offering(offerings)


_ranges = ranges  # kept for the tests and callers that use the old name


def _pick_offering(offerings, year=None, branch=None, sec=None):
    """Keep each filter that matches, then prefer an offering that still needs action."""
    pool = list(offerings)
    for attr, value in (("year_id", year), ("branch_id", branch), ("section_id", sec)):
        if value is None:
            continue
        if attr == "branch_id" and value == "prime":
            value = None
        narrowed = [o for o in pool if getattr(o, attr) == value]
        if narrowed:
            pool = narrowed
    return next((o for o in pool if o.missing), pool[0] if pool else None)


def _picker_choices(offerings, offering):
    """([years], [branches in the chosen year], [Sections in the chosen year and branch]) in list order.

    A Prime section is offered as the Branch choice "Prime" so the select stays on it.
    """

    def unique(items):
        return list(dict.fromkeys(items))

    years = unique(o.year for o in offerings)
    same_year = [o for o in offerings if o.year == offering.year]
    branches = unique(o.branch for o in same_year if o.branch is not None)
    if any(o.branch is None for o in same_year):
        branches.append(SimpleNamespace(pk="prime", code="Prime"))
    sections = section_choices(o.section for o in same_year if o.branch == offering.branch)
    return years, branches, sections


def _mentor_batches(batches, mentor):
    return [b for b in batches if b.mentor_assignment.faculty_id == mentor.pk]


def _shared_reviewer(batches):
    """The Reviewer every one of these Batches has, else None."""
    reviewers = {b.reviewer.pk if b.reviewer else None for b in batches}
    return batches[0].reviewer if len(reviewers) == 1 and None not in reviewers else None


def _reviewer_counts(review, offerings):
    """{offering pk: (Batches, Batches without a Reviewer)} in two queries for every Section."""
    from django.db.models import Count

    totals = dict(
        Batch.objects.filter(offering__in=offerings).values_list("offering").annotate(n=Count("pk")).order_by()
    )
    done = dict(
        review.reviewer_assignments.filter(batch__offering__in=offerings)
        .values_list("batch__offering")
        .annotate(n=Count("pk"))
        .order_by()
    )
    return {pk: (n, n - done.get(pk, 0)) for pk, n in totals.items()}
