from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.academics.models import branch_choices, section_choices
from apps.batches.models import BatchMember, SectionOffering
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.evaluations.policies import is_assigned_reviewer
from apps.projects.models import Project
from apps.projects.policies import is_assigned_mentor, is_member, is_section_mentor
from apps.reviews.models import Review

from . import services


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def view_rules(user, project):
    """(member to restrict to or None, include Mentor marks?) for the Results views."""
    if is_member(user, project) and not (user.has_role(roles.HEAD) or user.has_role(roles.ADMIN)):
        member = BatchMember.objects.filter(batch=project.batch, enrollment__student__user=user).first()
        return member, True
    mentor = is_assigned_mentor(user, project) if project.semester.is_closed else is_section_mentor(user, project)
    if user.has_role(roles.HEAD) or user.has_role(roles.ADMIN) or roles.is_viewer(user) or mentor:
        # An HoD or the Principal has reached here through project.view: released marks, as the Head sees them.
        return None, True
    return None, False  # assigned Reviewer: never Mentor marks (BR-184)


def reviews_batch(user, review, project):
    if user.has_role(roles.HEAD) or user.has_role(roles.ADMIN) or is_member(user, project):
        return False
    return is_assigned_reviewer(user, review, project.batch)


def project_results_tab(request, project):
    member, include_mentor = view_rules(request.user, project)
    from apps.evaluations.seats import personal_released

    seated = personal_released(member, project.batch) if member is not None else []
    seated_ids = {seat.review_id for seat in seated}
    items = []
    for review in services.released_reviews(project.batch.offering):
        # BR-184: the Batch's Reviewer in this review never sees Mentor marks, even as a co-Mentor.
        mentor_marks = include_mentor and not reviews_batch(request.user, review, project)
        data = services.batch_results(review, project.batch, member, mentor_marks)
        if member is not None and not data["rows"] and review.pk in seated_ids:
            continue
        items.append({"review": review, "where": "", **data})
    for seat in seated:
        if any(item["review"].pk == seat.review_id for item in items):
            continue
        mentor_marks = include_mentor and not reviews_batch(request.user, seat.review, project)
        data = services.batch_results(seat.review, seat.batch, member, mentor_marks)
        items.append(
            {
                "review": seat.review,
                "where": f"Marked with {seat.batch.offering} · Batch {seat.batch.number}.",
                **data,
            }
        )
    items.sort(key=lambda item: item["review"].number)
    published_here = set(
        project.batch.offering.semester.reviews.filter(publications__offering=project.batch.offering).values_list(
            "pk", flat=True
        )
    )
    seated_results = [item for item in items if item["where"] and item["review"].pk not in published_here]
    pending = project.batch.offering.semester.reviews.exclude(pk__in=[i["review"].pk for i in items]).filter(
        publications__offering=project.batch.offering
    )
    return {
        "result_items": items,
        "seated_results": seated_results,
        "pending_reviews": pending,
        "include_mentor": include_mentor,
        "may_download": can(request.user, "report.download"),
    }


@login_required
def print_results(request, review_id, project_id):
    require(request.user, "report.download")
    project = get_object_or_404(
        Project.objects.select_related("batch__offering__semester__academic_year"), pk=project_id
    )
    review = get_object_or_404(Review, pk=review_id, semester=project.batch.offering.semester)
    require(request.user, "project.view", project)
    member, include_mentor = view_rules(request.user, project)
    include_mentor = include_mentor and not reviews_batch(request.user, review, project)
    from apps.evaluations.models import ReviewSeat

    seat = None
    if member is not None:
        seat = (
            ReviewSeat.objects.filter(review=review, member=member)
            .exclude(batch_id=project.batch_id)
            .select_related("batch__offering")
            .first()
        )
    if seat is not None and services.is_released(review, seat.batch.offering):
        data = services.batch_results(review, seat.batch, member, include_mentor)
    else:
        if not services.is_released(review, project.batch.offering):
            raise ActionNotAllowed(f"{review} results are not released yet.")
        data = services.batch_results(review, project.batch, member, include_mentor)
    return render(
        request, "results/print.html", {"project": project, "review": review, **data, "include_mentor": include_mentor}
    )


@login_required
def release_page(request):
    require(request.user, "results.release")
    reviews = list(
        Review.objects.filter(semester__academic_year__status="ACTIVE")
        .exclude(status="CONFIGURATION")
        .select_related("semester")
        .order_by("semester__semester_no", "number")
    )
    review = next((r for r in reviews if r.pk == _int(request.GET.get("review"))), None) or (
        next((r for r in reviews if r.status != "COMPLETED"), None) or (reviews[-1] if reviews else None)
    )
    if review is None:
        messages.info(request, "No review has been scheduled yet.")
        return redirect("reviews:list")
    require(request.user, "results.release", review)
    keep = {k: request.GET.get(k, "") for k in ("year", "branch", "sec", "status")}
    here = f"{reverse('results:release')}?" + urlencode({"review": review.pk, **{k: v for k, v in keep.items() if v}})
    if request.method == "POST":
        try:
            if request.POST.get("action") == "release_ready":
                # Only the Sections on screen: the button's count is theirs, and a release cannot be undone.
                shown = [r["offering"] for r in _placed(services.readiness(review), keep, "year" in request.GET)]
                sections = services.release_ready(request.user, review, shown)
                messages.success(
                    request,
                    f"{review} results released for {len(sections)} Section{'s' if len(sections) != 1 else ''}. "
                    "Students and Mentors are notified.",
                )
            else:
                offering = get_object_or_404(SectionOffering, pk=request.POST.get("offering"), semester=review.semester)
                services.release(request.user, review, offering)
                messages.success(
                    request, f"{review} results released for {offering}. Students and Mentors are notified."
                )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(here)

    rows = services.readiness(review)
    years = list(dict.fromkeys(r["offering"].year for r in rows))
    placed = _placed(rows, keep, "year" in request.GET)
    # The status counts cover the Sections the Year / Branch / Section filters show, and filter them further.
    summary = {
        s: sum(1 for r in placed if r["state"] == s) for s in ("released", "ready", "pending", "blocked", "unscheduled")
    }
    if keep["status"] not in STATUS_CHIPS:
        keep["status"] = "open"
    chips, alias = _chips(summary, len(placed), keep["status"])
    keep["status"] = alias.get(keep["status"], keep["status"])  # a chip left out as a repeat shows as the one kept
    shown = [r for r in placed if keep["status"] == "all" or r["state"] in STATUS_SETS[keep["status"]]]
    # Nothing on screen is scheduled: the one useful act is scheduling, so the page shows only that banner.
    none_scheduled = bool(placed) and all(r["state"] == "unscheduled" for r in placed)
    # The banner speaks for the rows the filters show: a Section not scheduled yet is counted only where it is listed.
    # Two or more listed Sections not scheduled yet get one line with one link instead of a note on each row.
    unscheduled = [r for r in shown if r["state"] == "unscheduled"]
    unscheduled_line = None
    if none_scheduled:
        shared = _unscheduled_banner(review, placed)
    else:
        shared = _shared_blocker(review, [r for r in shown if r["state"] in ("pending", "blocked")])
        if len(unscheduled) > 1:
            unscheduled_line = _unscheduled_banner(review, unscheduled)
    for r in shown:
        r["own_problems"] = (
            []  # not scheduled: nothing else can have happened yet, so the badge says it all
            if r["state"] == "unscheduled"
            else [p for p in r["problems"] if not (shared and p == shared["text"]) and not _shown_elsewhere(p)]
        )
    in_year = [r for r in rows if keep["year"] in ("", "all", str(r["offering"].year_id))]
    page = Paginator(shown, PER_PAGE).get_page(request.GET.get("page"))
    query = urlencode({k: v for k, v in keep.items() if v and k != "status"})
    return render(
        request,
        "results/release.html",
        {
            "review": review,
            "reviews": reviews,
            "rows": page.object_list,
            "page": page,
            "querystring": f"review={review.pk}&{query}&status={keep['status']}",
            "none_scheduled": none_scheduled,
            "total": len(rows),
            "summary": summary,
            "chips": chips,
            "shared": shared,
            "unscheduled_line": unscheduled_line,
            "filters": keep,
            "query": query,
            "years": years,
            "branches": branch_choices(r["offering"].branch for r in in_year),
            "sections": section_choices(r["offering"].section for r in in_year),
            "may_release": can(request.user, "results.release", review),
            "release_visible": any(r["state"] == "ready" for r in shown),
        },
    )


PER_PAGE = 50
STATUS_CHIPS = {
    "open": "To release",
    "ready": "Ready",
    "pending": "Evaluating",
    "blocked": "Blocked",
    "unscheduled": "Not scheduled yet",
    "released": "Released",
    "all": "All",
}
STATUS_SETS = {
    "open": ("ready",),  # only a Section that can be released now; evaluating and blocked ones have their own chips
    "ready": ("ready",),
    "pending": ("pending",),
    "blocked": ("blocked",),
    "unscheduled": ("unscheduled",),
    "released": ("released",),
}


def _chips(summary, total, active):
    """((key, label, count) chips, {left-out key: the chip showing the same Sections}).

    A chip with no Sections is left out unless chosen, and so is one that lists the same Sections as an earlier chip
    (Ready and To release)."""
    out, alias, seen = [], {}, {}
    for key, label in STATUS_CHIPS.items():
        states = frozenset(x for x in (STATUS_SETS[key] if key != "all" else summary) if summary[x])
        n = total if key == "all" else sum(summary[x] for x in STATUS_SETS[key])
        if not states:
            if key not in (active, "all"):
                continue
        elif states in seen:
            alias[key] = seen[states]
            continue
        else:
            seen[states] = key
        out.append((key, label, n))
    return out, alias


def _shown_elsewhere(problem):
    """True for a blocker the row already shows: its status badge (not scheduled) or its count columns
    (pending evaluations; unresolved issues, whose count the Status cell repeats only below xl)."""
    return problem.endswith(("evaluation pending.", "evaluations pending.", "is not scheduled for this Section.")) or (
        "unresolved Milestone/TRL issue" in problem
    )


def _shared_blocker(review, blocked):
    """The problem most blocked Sections share, said once above the table with where to fix it; or None."""
    counts = {}
    for r in blocked:
        for p in r["problems"]:
            counts[p] = counts.get(p, 0) + 1
    if not counts:
        return None
    text, n = max(counts.items(), key=lambda kv: kv[1])
    if n < 2 or n * 2 <= len(blocked):
        return None
    lower = text.lower()
    shown = text
    if "not scheduled" in lower:
        url, label = reverse("reviews:detail", args=[review.pk]) + "?tab=sections", "Schedule Sections"
        shown = f"{review} is not scheduled for {'them' if n > 1 else 'it'} yet."
    elif "issue" in lower:
        url, label = reverse("disputes:list"), "View issues"
    else:
        url, label = reverse("evaluations:progress", args=[review.pk]), "Evaluations"
    return {"text": text, "shown": shown, "count": n, "url": url, "label": label}


def _unscheduled_banner(review, placed):
    """The banner when no Section on screen is scheduled: how many, and one link to schedule them."""
    n = len(placed)
    url = reverse("reviews:detail", args=[review.pk]) + "?tab=sections"
    if n == 1:
        o = placed[0]["offering"].pk
        url += f"&sec={o}#sec-{o}"
    return {
        "text": "",
        "shown": f"{review} is not scheduled for {'them' if n > 1 else 'it'} yet.",
        "count": n,
        "url": url,
        "label": "Schedule Sections" if n > 1 else "Schedule",
    }


def _placed(rows, keep, year_chosen):
    """The rows the Year / Branch / Section filters show, each with its state. Opens on the first year with
    a scheduled Section still to release when no year was chosen ("all" shows every year); `keep` gets that year."""
    for r in rows:
        r["state"] = (
            "released"
            if r["release"]
            else "unscheduled"
            if not r["published"]
            else "ready"
            if not r["problems"]
            # Red only for a real blocker (an unresolved issue); evaluations or sessions still to come are pending.
            else "blocked"
            if any("unresolved Milestone/TRL issue" in p for p in r["problems"])
            else "pending"
        )
    if not year_chosen:
        years = list(dict.fromkeys(r["offering"].year for r in rows))
        # The first year with a scheduled Section still to release, else the first with anything to release.
        first = next(
            (r["offering"].year for r in rows if r["published"] and not r["release"]),
            next((r["offering"].year for r in rows if not r["release"]), years[0] if years else None),
        )
        keep["year"] = str(first.pk) if first else "all"
    in_year = [r for r in rows if keep["year"] in ("", "all", str(r["offering"].year_id))]
    if keep["branch"] and keep["branch"] not in {str(r["offering"].branch_id) for r in in_year}:
        keep["branch"] = ""  # not in this year: show "All Branches" and mean it
    in_branch = [r for r in in_year if keep["branch"] in ("", str(r["offering"].branch_id))]
    if keep["sec"] and keep["sec"] not in {str(r["offering"].section_id) for r in in_branch}:
        keep["sec"] = ""
    return [
        r
        for r in rows
        if keep["year"] in ("", "all", str(r["offering"].year_id))
        and keep["branch"] in ("", str(r["offering"].branch_id))
        and keep["sec"] in ("", str(r["offering"].section_id))
    ]
