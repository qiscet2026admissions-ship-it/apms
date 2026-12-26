"""The last blocks of Admin's dashboard: projects, milestones, reviews, the next dates and project hours.

Each is None or empty when there is nothing to show yet, and the page then leaves the block out.
"""

import datetime
from collections import Counter

from django.db.models import Count, Max, Min, Q
from django.template.defaultfilters import pluralize
from django.urls import reverse
from django.utils import timezone

from apps.achievements.models import Achievement
from apps.batches.models import SectionOffering
from apps.evaluations.models import Evaluation
from apps.projects.models import DeadlineExtension, MilestoneProgress, ProgressAttendance, ProgressLog, Project
from apps.projects.services import instant_from_parts
from apps.results.models import ResultRelease
from apps.reviews.models import Review, ReviewSession, SectionPublication

from . import overview, viz

WEEK = datetime.timedelta(days=7)
WEEKS = 6  # of project hours
DATES = 6  # under Coming up
ACHIEVEMENTS = {"PAPER": "Papers", "PATENT": "Patents", "COMPETITION": "Competitions", "OTHER": "Other"}
# A Batch on one milestone: the colour, and the words that follow the count.
STEPS = (
    ("good", "approved"),
    ("wait", "waiting for the Mentor"),
    ("bad", "overdue, returned or blocked"),
    ("none", "not there yet"),
)


def _start(date):
    """The first moment of that day."""
    return timezone.make_aware(datetime.datetime.combine(date, datetime.time()))


def _count(queryset, *fields):
    """{value, or tuple of values: how many}"""
    rows = queryset.order_by().values_list(*fields).annotate(Count("pk"))
    return {row[0] if len(fields) == 1 else row[:-1]: row[-1] for row in rows}


# ------------------------------------------------------------------ projects and achievements


def projects(semester):
    """Batches by type of project, and the academic year's verified achievements by kind; the largest first."""
    counts = _count(Project.objects.filter(batch__offering__semester=semester), "project_type")
    titles = f"{reverse('reports:titles')}?semester={semester.pk}&year=&branch=&section=&type="
    types = _bars((label, counts.get(key, 0), titles + key) for key, label in Project.ProjectType.choices)
    year = semester.academic_year_id
    verified = Achievement.objects.filter(academic_year=year, status=Achievement.Status.VERIFIED)
    won = _count(verified, "kind")
    listed = f"{reverse('achievements:list')}?year={year}&status={Achievement.Status.VERIFIED}&kind="
    achievements = _bars((text, won.get(key, 0), listed + key) for key, text in ACHIEVEMENTS.items())
    if not types and not achievements:
        return None
    untyped = counts.get("", 0)
    return {
        "types": types,
        "untyped": {"n": untyped, "url": titles + "none"} if untyped else None,
        "achievements": achievements,
    }


def _bars(found):
    found = sorted(((text, n, url) for text, n, url in found if n), key=lambda row: -row[1])
    return [{"text": text, "n": n, "url": url, "share": viz.percent(n, found[0][1])} for text, n, url in found]


# ------------------------------------------------------------------ milestones


def milestone_dates(semester):
    """[(milestone, the date that holds for every Batch without one of its own)], in order."""
    definitions = list(semester.milestones.filter(active=True).order_by("sequence_no"))
    moved = dict(  # the extension given last holds
        DeadlineExtension.objects.filter(definition__in=definitions, project=None)
        .order_by("set_at", "pk")
        .values_list("definition", "new_deadline")
    )
    for definition in definitions:
        definition.semester = semester
    return [(d, instant_from_parts(d, None, moved.get(d.pk))) for d in definitions]


def _going(semester):
    return Project.objects.filter(batch__offering__semester=semester).exclude(status__in=Project.CLOSED_STATUSES)


def milestones(semester, states, now):
    """Each milestone up to the next one due, by Year: approved, waiting for the Mentor, late. Finished ones go."""
    states = [s for s in states if s.state != overview.CLOSED]
    totals = Counter(s.batch.offering.year for s in states)  # Years in the order of the states: lowest first
    here = Counter((s.milestone.definition_id, s.batch.offering.year, s.state) for s in states if s.milestone)
    approved = _count(
        MilestoneProgress.objects.filter(project__in=_going(semester), status=MilestoneProgress.Status.APPROVED),
        "definition",
        "project__batch__offering__year",
    )
    rows = []
    for definition, due in milestone_dates(semester):
        cells = []
        for year, total in totals.items():
            done = approved.get((definition.pk, year.pk), 0)
            waiting = here[definition.pk, year, overview.AWAITING]
            late = sum(here[definition.pk, year, s] for s in (overview.OVERDUE, overview.CHANGES, overview.BLOCKED))
            found = [
                (*step, n)
                for step, n in zip(STEPS, (done, waiting, late, total - done - waiting - late), strict=True)
                if n
            ]
            cells.append(
                {
                    "n": done,
                    "total": total,
                    "words": ", ".join(f"{n} {words}" for _, words, n in found),
                    "parts": [{"tone": tone, "n": n} for tone, _, n in found],
                }
            )
        if any(cell["n"] < cell["total"] for cell in cells):
            rows.append({"name": str(definition), "due": viz.day(due, now, year=False), "cells": cells})
        if due >= now:
            break
    return {"years": [str(year) for year in totals], "rows": rows} if rows else None


# ------------------------------------------------------------------ reviews


def reviews(semester, now):
    """How far each review has come, from its first published Section or planned session onwards."""
    today = timezone.localdate(now)
    of = SectionOffering.objects.filter(semester=semester, batches__isnull=False).distinct().count()
    publications = SectionPublication.objects.filter(review__semester=semester)
    published = _count(publications, "review")
    batches = dict(publications.order_by().values_list("review").annotate(Count("offering__batches")))
    released = _count(ResultRelease.objects.filter(review__semester=semester), "review")
    planned = ReviewSession.objects.filter(review__semester=semester, status=ReviewSession.Status.SCHEDULED)
    ever = _count(planned, "review")
    week = _count(planned.filter(date__gte=today, date__lt=today + WEEK), "review")
    marks = _count(Evaluation.objects.filter(review__semester=semester, status=Evaluation.Status.SUBMITTED), "review")
    rows = []
    for review in semester.reviews.order_by("number"):
        pk = review.pk
        if pk not in published and pk not in ever:
            continue
        rows.append(
            {
                "name": str(review),
                "url": reverse("reviews:detail", args=[pk]) + "?tab=sections",
                "sections": published.get(pk, 0),
                "of": of,
                "week": week.get(pk, 0),
                "sessions_url": f"{reverse('reviews:sessions')}?review={pk}",
                "marks": marks.get(pk, 0),
                "expected": batches.get(pk, 0) * (review.mentor_evaluates + review.reviewer_evaluates),
                "marks_url": reverse("evaluations:progress", args=[pk]),
                "released": released.get(pk, 0),
                "results_url": f"{reverse('results:release')}?review={pk}",
            }
        )
    return rows


# ------------------------------------------------------------------ coming up


def coming_up(semester, now):
    """The next dates: milestones, review sessions, marks and the final submission."""
    dates = [*_milestones_due(semester, now), *_review_dates(semester, now)]
    if semester.final_submission_deadline and semester.final_submission_deadline >= now:
        url = reverse("years:semester", args=[semester.pk, "submission"])
        dates.append((semester.final_submission_deadline, "Final submission", "", url))
    dates.sort(key=lambda date: date[0])
    return [
        {"when": viz.day(moment, now, year=False), "what": what, "detail": detail, "url": url}
        for moment, what, detail, url in dates[:DATES]
    ]


def _milestones_due(semester, now):
    """The semester's dates. Each approval in time gives a Batch dates of its own: those are counted, not listed."""
    pending = MilestoneProgress.objects.filter(project__in=_going(semester), status=MilestoneProgress.Status.PENDING)
    held = _count(pending, "definition", "effective_deadline")
    url = reverse("years:semester", args=[semester.pk, "milestones"])
    for definition, due in milestone_dates(semester):
        if due >= now:
            n = sum(count for (pk, deadline), count in held.items() if pk == definition.pk and deadline != due)
            others = f"{n:,} Batch{pluralize(n, 'es')} on {pluralize(n, 'another date,other dates')}" if n else ""
            yield due, str(definition), others, url


def _review_dates(semester, now):
    """The sessions of a review are one date: in a review week every day has some, and they would fill the list."""
    ahead = ReviewSession.objects.filter(
        review__semester=semester, status=ReviewSession.Status.SCHEDULED, date__gte=timezone.localdate(now)
    )
    sessions = {
        pk: dates
        for pk, *dates in ahead.order_by().values_list("review").annotate(Min("date"), Max("date"), Count("pk"))
    }
    for review in semester.reviews.exclude(status=Review.Status.COMPLETED):
        if review.pk in sessions:
            first, last, n = sessions[review.pk]
            until = f"until {viz.day(_start(last), now, year=False)}" if last > first else ""
            url = f"{reverse('reviews:sessions')}?review={review.pk}"
            yield _start(first), f"{review}: {n} session{pluralize(n)}", until, url
        if review.evaluation_deadline and review.evaluation_deadline >= now:
            yield review.evaluation_deadline, f"Marks for {review}", "", reverse("reviews:detail", args=[review.pk])


# ------------------------------------------------------------------ project hours


def hours(semester, now):
    """Meetings, Batches met and attendance of the last seven days, and the meetings of the last six weeks."""
    today = timezone.localdate(now)
    first = today - WEEKS * WEEK + datetime.timedelta(days=1)
    held = ProgressLog.objects.visible().filter(
        project__batch__offering__semester=semester, created_at__gte=_start(first)
    )
    weeks, recent, batches = [0] * WEEKS, [], set()
    for pk, project, moment in held.values_list("pk", "project", "created_at"):
        week = min((timezone.localdate(moment) - first).days // 7, WEEKS - 1)
        weeks[week] += 1
        if week == WEEKS - 1:
            recent.append(pk)
            batches.add(project)
    if not any(weeks):
        return None
    seats = ProgressAttendance.objects.filter(log__in=recent).aggregate(
        all=Count("pk"), present=Count("pk", filter=Q(present=True))
    )
    return {
        "meetings": len(recent),
        "batches": len(batches),
        "attendance": viz.percent(seats["present"], seats["all"]) if seats["all"] else None,
        "weeks": [
            {
                "from": viz.day(_start(first + n * WEEK), now, year=False),
                "n": count,
                "share": viz.percent(count, max(weeks)),
            }
            for n, count in enumerate(weeks)
        ],
        "url": reverse("reports:progress", args=[semester.pk]),
    }
