"""Result release and released marks (UC-15, BR-213..BR-220)."""

from django.db import IntegrityError, transaction
from django.db.models import Count, prefetch_related_objects
from django.urls import reverse

from apps.audit.services import record
from apps.batches.models import Batch, SectionOffering
from apps.core.permissions import ActionNotAllowed, require
from apps.disputes.services import unresolved_counts
from apps.evaluations.models import Evaluation
from apps.evaluations.services import student_scores
from apps.notifications.services import notify
from apps.reviews import scheduling
from apps.reviews.models import Review
from apps.reviews.services import lock_review

from .models import ResultRelease


def release_status(semester):
    """Missing releases for each review, counting only sections with batches."""
    released = set(ResultRelease.objects.filter(review__semester=semester).values_list("review_id", "offering_id"))
    offerings = list(
        SectionOffering.objects.filter(semester=semester, batches__isnull=False)
        .distinct()
        .select_related("year", "branch", "section")
    )
    status = []
    for review in semester.reviews.order_by("number"):
        missing = [o for o in offerings if (review.pk, o.pk) not in released]
        status.append(
            {"review": review, "missing": missing, "total": len(offerings), "released": len(offerings) - len(missing)}
        )
    return status


def unreleased_results(semester):
    """years.completion_checks: every review released for every Section with Batches (BR-261)."""
    problems = []
    for item in release_status(semester):
        missing = item["missing"]
        if missing:
            where = ", ".join(map(str, missing)) if len(missing) <= 3 else f"{len(missing)} of {item['total']} Sections"
            problems.append(f"{item['review']} results not released for {where}.")
    return problems


def is_released(review, offering):
    return ResultRelease.objects.filter(review=review, offering=offering).exists()


def released_reviews(offering):
    """Reviews whose results are released for this Section, in order."""
    return Review.objects.filter(releases__offering=offering).order_by("number")


def readiness(review, offerings=None):
    """Per Section: evaluation counts and what blocks release (BR-215..BR-217).

    The same handful of queries however many Sections and Batches there are; pass `offerings` to check only some.
    """
    if offerings is None:
        offerings = SectionOffering.objects.filter(semester=review.semester, batches__isnull=False).distinct()
    offerings = list(
        offerings.select_related("year", "branch", "section").order_by(
            "year__year_number", "branch__code", "section__code"
        )
    )
    batch_ids = {}
    for pk, offering_id in Batch.objects.filter(offering__in=offerings).values_list("pk", "offering_id"):
        batch_ids.setdefault(offering_id, []).append(pk)
    done = {
        (offering_id, kind): n
        for offering_id, kind, n in Evaluation.objects.filter(
            review=review, batch__offering__in=offerings, status="SUBMITTED"
        )
        .values_list("batch__offering", "kind")
        .annotate(n=Count("pk"))
        .order_by()
    }
    issues = unresolved_counts(offerings)
    releases = {
        r.offering_id: r
        for r in ResultRelease.objects.filter(review=review, offering__in=offerings).select_related("released_by")
    }
    published = set(review.publications.filter(offering__in=offerings).values_list("offering_id", flat=True))
    started = scheduling.started_batches(review, [b for ids in batch_ids.values() for b in ids])
    rows = []
    for offering in offerings:
        ids = batch_ids.get(offering.pk, [])
        mentor_done, reviewer_done = done.get((offering.pk, "MENTOR"), 0), done.get((offering.pk, "REVIEWER"), 0)
        problems = []
        if offering.pk not in published:
            problems.append(f"{review} is not scheduled for this Section.")
        for who, evaluates, n in (
            ("Mentor", review.mentor_evaluates, mentor_done),
            ("Reviewer", review.reviewer_evaluates, reviewer_done),
        ):
            missing = len(ids) - n
            if evaluates and missing:
                problems.append(f"{missing} {who} evaluation{'s' if missing > 1 else ''} pending.")
        waiting = sum(1 for b in ids if b not in started)
        if waiting:
            problems.append(
                f"{waiting} Batch{'es have' if waiting > 1 else ' has'} not had their {review} session yet."
            )
        n_issues = issues.get(offering.pk, 0)
        if n_issues:
            problems.append(f"{n_issues} unresolved Milestone/TRL issue{'s' if n_issues > 1 else ''}.")
        rows.append(
            {
                "offering": offering,
                "batches": len(ids),
                "mentor_done": mentor_done,
                "reviewer_done": reviewer_done,
                "issues": n_issues,
                "problems": problems,
                "release": releases.get(offering.pk),
                "published": offering.pk in published,
            }
        )
    return rows


def reopen_for_late_section(offering):
    """batches.formation_finalised: a review that completed before this Section had Batches is in
    progress again for it, so the Section can be scheduled, published and released (T-20)."""
    for review in Review.objects.filter(semester=offering.semester_id, status=Review.Status.COMPLETED):
        if not ResultRelease.objects.filter(review=review, offering=offering).exists():
            review.status = Review.Status.PUBLISHED
            review.save(update_fields=["status"])
            record(None, "review.reopen_for_section", review, new={"section": str(offering)})


def _tell_followers(actor, review, offerings):
    """One notice for each follower, however many Sections and Batches were released together."""
    from apps.projects import services as project_services
    from apps.saved import following

    batches = (
        Batch.objects.filter(offering__in=offerings, project__isnull=False)
        .select_related(
            "project",
            "offering__semester__academic_year",
            "offering__year",
            "offering__branch",
            "offering__section",
            "mentor_assignment__faculty__user",
        )
        .prefetch_related("members__enrollment__student__user")
    )
    told, mentors = {}, {}
    for batch in batches:
        batch.project.batch = batch
        told[batch.project.pk] = [m.enrollment.student.user for m in batch.members.all()]
        mentors.setdefault(batch.offering_id, []).append(batch.mentor_assignment.faculty.user)
    for batch in batches:
        told[batch.project.pk] += mentors[batch.offering_id]

    def title(followed):
        what = following.name(followed[0]) if len(followed) == 1 else f"{len(followed)} projects you follow"
        return f"{review} results released for {what}"

    def link(followed):
        return project_services.url(followed[0], "reviews") if len(followed) == 1 else reverse("saved:following")

    projects = [batch.project for batch in batches]
    following.tell("results", projects, title, link, actor=actor, told=told, action="progress.view")


@transaction.atomic
def release(actor, review, offering):
    """Release one Section's results; other Sections are unaffected (BR-213, BR-214, BR-217)."""
    released = _release(actor, review, offering)
    _tell_followers(actor, review, [offering])
    return released


def _release(actor, review, offering):
    require(actor, "results.release", lock_review(review))
    if review.semester.is_closed:
        raise ActionNotAllowed("The semester is closed and read-only.")
    if offering.semester_id != review.semester_id:
        raise ActionNotAllowed("Choose a Section in the review's semester.")
    row = next(iter(readiness(review, SectionOffering.objects.filter(pk=offering.pk, batches__isnull=False))), None)
    if row is None:
        raise ActionNotAllowed("This Section has no Batches in the review.")
    if row["release"]:
        raise ActionNotAllowed(f"{review} results are already released for {offering}.")
    if row["problems"]:
        raise ActionNotAllowed(f"Cannot release {offering}: " + " ".join(row["problems"]))
    try:
        with transaction.atomic():
            rel = ResultRelease.objects.create(review=review, offering=offering, released_by=actor)
    except IntegrityError as exc:
        raise ActionNotAllowed("These results were just released.") from exc
    record(actor, "result.release", rel, new={"review": review.number, "section": str(offering)})
    students, mentors = set(), set()
    for batch in offering.batches.select_related("mentor_assignment__faculty__user").prefetch_related(
        "members__enrollment__student__user"
    ):
        mentors.add(batch.mentor_assignment.faculty.user)
        students.update(m.enrollment.student.user for m in batch.members.all())
        notify(
            [m.enrollment.student.user for m in batch.members.all()],
            "result.released",
            f"{review} results released",
            link=f"{reverse('projects:detail', args=[batch.project.pk])}?tab=results",
        )
    notify(
        list(mentors), "result.released", f"{review} results released for {offering}", link=reverse("rankings:index")
    )
    others = SectionOffering.objects.filter(semester=review.semester, batches__isnull=False).exclude(pk=offering.pk)
    if not others.exclude(releases__review=review).exists():  # every Section released
        review.status = Review.Status.COMPLETED
        review.save(update_fields=["status"])
    return rel


def release_ready(actor, review, offerings):
    """Release the given Sections that are ready (the ones on screen); returns them."""
    require(actor, "results.release", review)
    ids = [o.pk for o in offerings]
    candidates = SectionOffering.objects.filter(pk__in=ids, semester=review.semester, batches__isnull=False).distinct()
    sections = [r["offering"] for r in readiness(review, candidates) if not r["release"] and not r["problems"]]
    if not sections:
        raise ActionNotAllowed(f"No Section is ready to release for {review}.")
    with transaction.atomic():
        for offering in sections:
            _release(actor, review, offering)
        _tell_followers(actor, review, sections)
    return sections


def batch_results(review, batch, member=None, include_mentor=True):
    """Released marks for a Batch, per student and per criterion (BR-218, BR-219)."""
    evaluations = {
        e.kind: e
        for e in Evaluation.objects.filter(review=review, batch=batch, status="SUBMITTED")
        .select_related("rubric", "review", "batch")
        .prefetch_related("marks", "absences")
    }
    if not include_mentor:
        evaluations.pop("MENTOR", None)
    # Each rubric's sections and criteria are read once here, not once per student.
    prefetch_related_objects([ev.rubric for ev in evaluations.values()], "sections__criteria")
    per_kind = {kind: {s.member.pk: s for s in student_scores(ev)} for kind, ev in evaluations.items()}
    marks = {kind: {(m.criterion_id, m.member_id): m.score for m in ev.marks.all()} for kind, ev in evaluations.items()}
    absent = {kind: {a.member_id for a in ev.absences.all()} for kind, ev in evaluations.items()}
    if evaluations:
        roster = {}
        for scores in per_kind.values():
            for score in scores.values():
                roster.setdefault(score.member.pk, score.member)
        ordered = sorted(roster.values(), key=lambda m: m.enrollment.student.roll_number)
    else:
        ordered = list(
            batch.members.select_related("enrollment__student__user").order_by("enrollment__student__roll_number")
        )
    rows = []
    for m in ordered:
        if member is not None and m.pk != member.pk:
            continue
        row = {"member": m, "scores": {}, "total": 0, "criteria": []}
        # One line per criterion: a shared rubric, or separate rubrics with matching section code and
        # criterion name, show Mentor and Reviewer side by side (T-14).
        by_criterion = {}
        for kind, ev in evaluations.items():
            score = per_kind[kind].get(m.pk)
            if score is None:
                continue
            row["scores"][kind] = score
            row["total"] += score.scaled
            for section in ev.rubric.sections.all():
                for c in section.criteria.all():
                    key = (c.pk, None if section.kind == "GROUP" else m.pk)
                    value = "AB" if section.kind == "INDIVIDUAL" and m.pk in absent[kind] else marks[kind].get(key)
                    same = (section.code, section.kind, c.name)
                    line = by_criterion.get(same)
                    if line is None:
                        line = by_criterion[same] = {"section": section, "criterion": c, "values": {}}
                        row["criteria"].append(line)
                    line["values"][kind] = value
        for line in row["criteria"]:
            line["cells"] = [line["values"].get(kind) for kind in evaluations]
        rows.append(row)
    return {"evaluations": evaluations, "rows": rows}
