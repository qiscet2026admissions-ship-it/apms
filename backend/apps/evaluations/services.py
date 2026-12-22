"""Review submissions and evaluations (UC-10..UC-13, BR-148..BR-194)."""

import datetime
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Prefetch, prefetch_related_objects
from django.urls import reverse
from django.utils import timezone

from apps.audit.services import record
from apps.batches.models import BatchMember, SectionOffering
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.files import services as files
from apps.notifications import reminders
from apps.notifications.services import notify, remind_once
from apps.projects.services import lock_milestone_project
from apps.reviews import services as review_services
from apps.reviews.models import Review, RubricSection, SectionPublication
from apps.years.services import end_of_day, lock_semester

from .models import Absence, EvaluatedFile, Evaluation, EvaluationMark, ReviewSubmission, SubmissionVersion
from .policies import current_evaluator

E = Evaluation.Status


# ------------------------------------------------------------ submissions


@transaction.atomic
def upload(actor, review, batch, document, uploaded_file):
    """A Batch member uploads or replaces a review document; every version is kept (BR-150..BR-151)."""
    project = lock_milestone_project(batch.project)
    require(actor, "submission.upload", project)
    if not review.is_published_for(batch.offering_id):
        raise ActionNotAllowed(f"{review} is not scheduled for {batch.offering} yet.")
    if document.review_id != review.pk:
        raise ActionNotAllowed("This document is not part of the review.")
    with transaction.atomic():
        submission, _ = ReviewSubmission.objects.get_or_create(review=review, batch=batch, document=document)
        record_ = files.store(uploaded_file, actor, "review-files")
        return files.add_version(SubmissionVersion, "submission", submission, record_, actor)


def submissions_for(review, batch):
    """[(document, submission or None, current version or None)] in checklist order."""
    newest_first = SubmissionVersion.objects.order_by("-version_no").select_related("file", "uploaded_by")
    existing = {
        s.document_id: s
        for s in ReviewSubmission.objects.filter(review=review, batch=batch).prefetch_related(
            Prefetch("versions", queryset=newest_first)
        )
    }
    rows = []
    for doc in review.documents.all():
        sub = existing.get(doc.pk)
        versions = list(sub.versions.all()) if sub else []
        rows.append((doc, sub, versions[0] if versions else None))
    return rows


def missing_documents(review, batch, rows=None):
    """Required documents with no upload: a warning only, never a block (BR-149).

    Pass the rows of submissions_for() when they are already loaded.
    """
    rows = submissions_for(review, batch) if rows is None else rows
    return [doc.name for doc, _, current in rows if doc.required and current is None]


def missing_documents_bulk(rows):
    """missing_documents() for every worklist row in two queries: the required documents, then the uploads."""
    from apps.reviews.models import ReviewDocument

    reviews = {r["review"].pk for r in rows}
    required = {}
    for doc in ReviewDocument.objects.filter(review__in=reviews, required=True):
        required.setdefault(doc.review_id, []).append(doc)
    uploaded = set(
        ReviewSubmission.objects.filter(
            review__in=reviews, batch__in={r["batch"].pk for r in rows}, versions__isnull=False
        ).values_list("review_id", "batch_id", "document_id")
    )
    return [
        [d.name for d in required.get(r["review"].pk, []) if (r["review"].pk, r["batch"].pk, d.pk) not in uploaded]
        for r in rows
    ]


def may_open_review_file(user, record):
    """files.access_rules['review-files']: Batch, its Mentor, assigned Reviewer and Head (Permission Matrix §19)."""
    version = SubmissionVersion.objects.filter(file=record).select_related("submission__batch__project").first()
    if version is None:
        return record.uploaded_by_id == user.pk
    project = version.submission.batch.project
    return can(user, "progress.view", project) or (not project.semester.is_closed and record.uploaded_by_id == user.pk)


# ------------------------------------------------------------- evaluation


def find_or_new(actor, review, batch, kind):
    """The actor's evaluation for this Batch, or an unsaved one to show; viewing never starts it (T-04)."""
    who = current_evaluator(review, batch, kind)
    if who is None or (who.user_id != actor.pk and not actor.has_role(roles.ADMIN)):
        raise ActionNotAllowed("You are not the evaluator for this Batch.")
    evaluation = Evaluation.objects.filter(review=review, batch=batch, kind=kind).first()
    if evaluation is None:
        if not review.is_published_for(batch.offering_id):
            raise ActionNotAllowed(f"{review} is not scheduled for {batch.offering} yet.")
        return Evaluation(
            review=review, batch=batch, kind=kind, rubric=review.rubric_for(kind), evaluator=who, started_by=actor
        )
    return evaluation


@transaction.atomic
def get_or_start(actor, review, batch, kind):
    """The evaluation the actor is responsible for; a replaced evaluator's draft passes to the new one (BR-181)."""
    review.semester = lock_semester(review.semester_id)
    if review.semester.is_closed:
        raise ActionNotAllowed("The semester is closed and read-only.")
    evaluation = find_or_new(actor, review, batch, kind)
    who = current_evaluator(review, batch, kind)
    if evaluation.pk is None:
        evaluation.save()
        return evaluation
    if evaluation.evaluator_id != who.pk and evaluation.status != E.SUBMITTED:
        evaluation.evaluator = who
        evaluation.save(update_fields=["evaluator", "updated_at"])
    return evaluation


def reassign_mentor_drafts(batch, faculty):
    """Give the incoming Mentor access to open work as soon as responsibility changes (BR-181)."""
    Evaluation.objects.filter(batch=batch, kind=Evaluation.Kind.MENTOR, status__in=[E.DRAFT, E.REOPENED]).update(
        evaluator=faculty
    )


def members(batch):
    """The Batch's students by roll number; loaded once per Batch object and reused by every caller."""
    if not hasattr(batch, "_members"):
        if "members" in getattr(batch, "_prefetched_objects_cache", {}):  # already loaded by the caller
            batch._members = sorted(batch.members.all(), key=lambda m: m.enrollment.student.roll_number)
        else:
            batch._members = list(
                batch.members.select_related("enrollment__student__user").order_by("enrollment__student__roll_number")
            )
    return batch._members


def _validate_mark(criterion, value):
    if value in (None, ""):
        return None
    text = str(value).strip()
    if (
        not text.isascii() or not text.isdigit()
    ):  # the same rule as the form: digits only, so "07" is 7, "+5" is refused
        raise ActionNotAllowed(f"{criterion.name}: whole numbers from 0 only.")  # BR-158..BR-160
    number = int(text)
    if number > criterion.max_marks:
        raise ActionNotAllowed(f"{criterion.name}: the maximum is {criterion.max_marks}.")  # BR-161
    return number


@transaction.atomic
def save_draft(actor, evaluation, marks, absent_ids, remarks=""):
    """Save marks so far (BR-171, BR-172).

    marks: {(criterion_id, member_id or None): value}; blank values clear a mark.
    absent_ids: member ids marked AB; their Individual marks are discarded.
    """
    semester = lock_semester(evaluation.review.semester_id)
    evaluation.refresh_from_db()
    evaluation.review.semester = semester
    require(actor, "evaluation.edit", evaluation)
    criteria = {c.pk: (c, s.kind) for s in evaluation.rubric.sections.all() for c in s.criteria.all()}
    member_ids = {m.pk for m in assessment_members(evaluation)}
    absent_ids = {int(m) for m in absent_ids if int(m) in member_ids}
    # A student who already left keeps the marks recorded on this evaluation.
    kept_marks = list(evaluation.marks.filter(member_id__isnull=False).exclude(member_id__in=member_ids))
    kept_absences = list(evaluation.absences.exclude(member_id__in=member_ids).values_list("member_id", flat=True))
    keep = []
    for (crit_id, member_id), value in marks.items():
        if crit_id not in criteria:
            continue
        criterion, kind = criteria[crit_id]
        if kind == RubricSection.Kind.GROUP:
            member_id = None
        elif member_id not in member_ids or member_id in absent_ids:
            continue
        number = _validate_mark(criterion, value)
        if number is not None:
            keep.append(EvaluationMark(evaluation=evaluation, criterion=criterion, member_id=member_id, score=number))
    keep.extend(
        EvaluationMark(evaluation=evaluation, criterion_id=old.criterion_id, member_id=old.member_id, score=old.score)
        for old in kept_marks
    )
    evaluation.marks.all().delete()
    EvaluationMark.objects.bulk_create(keep)
    evaluation.absences.all().delete()
    Absence.objects.bulk_create(
        Absence(evaluation=evaluation, member_id=m) for m in set(absent_ids) | set(kept_absences)
    )
    evaluation.remarks = remarks.strip()[:4000]
    evaluation.save(update_fields=["remarks", "updated_at"])
    return evaluation


def saved_marks(evaluation):
    """The evaluation's marks; none while it is not started."""
    return list(evaluation.marks.all()) if evaluation.pk else []


def absent_ids(evaluation):
    """Members the evaluator marked AB; none while it is not started."""
    return {a.member_id for a in evaluation.absences.all()} if evaluation.pk else set()


def missing_marks(evaluation):
    """Count of required marks still empty (BR-163, BR-173)."""
    have = {(m.criterion_id, m.member_id) for m in saved_marks(evaluation)}
    absent = absent_ids(evaluation)
    present = [m.pk for m in assessment_members(evaluation) if m.pk not in absent]
    count = 0
    for section in evaluation.rubric.sections.all():
        for c in section.criteria.all():
            if section.kind == RubricSection.Kind.GROUP:
                count += (c.pk, None) not in have
            else:
                count += sum((c.pk, m) not in have for m in present)
    return count


@transaction.atomic
def submit(actor, evaluation, marks, absent_ids, remarks=""):
    """Validate, lock and record the files assessed (BR-173..BR-175, BR-152)."""
    save_draft(actor, evaluation, marks, absent_ids, remarks)
    missing = missing_marks(evaluation)
    if missing:
        raise ActionNotAllowed(f"{missing} required mark{'s are' if missing > 1 else ' is'} missing.")
    resubmitting = evaluation.status == E.REOPENED
    if hasattr(evaluation.batch, "_members"):
        del evaluation.batch._members
    # Capture the roster before status flips, so a draft still uses the live assessment set.
    roster = score_roster(evaluation) if _seats_affect(evaluation) else members(evaluation.batch)
    evaluation.status, evaluation.submitted_by, evaluation.submitted_at = E.SUBMITTED, actor, timezone.now()
    evaluation.reopened_until = None
    evaluation.save()
    # Who was assessed at this submit. A later move must not change it.
    evaluation.roster.set(roster)
    evaluation.evaluated_files.all().delete()
    for _, submission, current in submissions_for(evaluation.review, evaluation.batch):
        if current is not None:
            EvaluatedFile.objects.create(evaluation=evaluation, submission=submission, version=current)
    record(
        actor,
        "evaluation.resubmit" if resubmitting else "evaluation.submit",
        evaluation,
        new={
            "students": {
                str(r.member.enrollment.student.roll_number): str(r.scaled) for r in student_scores(evaluation)
            }
        },
    )
    return evaluation


@transaction.atomic
def reopen(actor, evaluation, until_date):
    """Head lets the evaluator correct a submitted evaluation; the Head never edits marks (BR-176..BR-178)."""
    semester = lock_semester(evaluation.review.semester_id)
    SectionOffering.objects.select_for_update(no_key=True).get(pk=evaluation.batch.offering_id)
    evaluation.refresh_from_db()
    evaluation.review.semester = semester
    require(actor, "evaluation.reopen", evaluation)
    until = end_of_day(until_date)
    if until < timezone.now():
        raise ActionNotAllowed("Choose a correction deadline in the future.")
    evaluation.status, evaluation.reopened_until = E.REOPENED, until
    current = current_evaluator(evaluation.review, evaluation.batch, evaluation.kind)
    evaluation.evaluator = current or evaluation.evaluator
    evaluation.save(update_fields=["status", "reopened_until", "evaluator", "updated_at"])
    record(actor, "evaluation.reopen", evaluation, new={"until": until_date.isoformat()})
    notify(
        [evaluation.evaluator.user],
        "evaluation.reopened",
        f"{evaluation} reopened for correction until {until_date:%d %b %Y}",
        link=reverse("evaluations:form", args=[evaluation.review_id, evaluation.batch_id, evaluation.kind.lower()]),
    )
    return evaluation


@transaction.atomic
def extend_deadline(actor, review, new_date):
    """Head sets a new evaluation deadline so pending evaluations can be submitted (BR-193)."""
    review.semester = lock_semester(review.semester_id)
    require(actor, "review.extend_evaluation", review)
    if review.semester.is_closed:
        raise ActionNotAllowed("The semester is closed and read-only.")
    old = review.evaluation_deadline
    review.evaluation_deadline = end_of_day(new_date)
    review.save(update_fields=["evaluation_deadline"])
    record(
        actor,
        "review.evaluation_deadline",
        review,
        old={"deadline": old.isoformat() if old else None},
        new={"deadline": new_date.isoformat()},
    )


def absent_at_review(review, batch):
    """Students the Reviewer marked AB (draft or submitted). Shown to the Mentor as information only;
    the Mentor decides attendance in their own evaluation."""
    reviewer_eval = Evaluation.objects.filter(review=review, batch=batch, kind="REVIEWER").first()
    return set(reviewer_eval.absences.values_list("member_id", flat=True)) if reviewer_eval else set()


def block_reviewer_change_after_submission(review, batch):
    """reviews.scheduling hook: a submitted Reviewer evaluation fixes the Reviewer."""
    if Evaluation.objects.filter(review=review, batch=batch, kind="REVIEWER", status=E.SUBMITTED).exists():
        raise ActionNotAllowed(f"The Reviewer of Batch {batch.number} has already submitted {review}.")


# ----------------------------------------------------------------- scores


@dataclass
class StudentScore:
    member: object
    absent: bool
    total: object
    total_max: object
    scaled: object
    by_section: dict = field(default_factory=dict)


def _locked_members(evaluation):
    cached = getattr(evaluation, "_prefetched_objects_cache", {})
    if "roster" in cached:
        rows = list(evaluation.roster.all())
    else:
        rows = list(evaluation.roster.select_related("enrollment__student__user"))
    rows.sort(key=lambda member: member.enrollment.student.roll_number)
    return rows


def assessment_members(evaluation):
    """Students this evaluation marks now: current members, adjusted for an Admin review seat."""
    from .seats import seat_split

    current = list(members(evaluation.batch))
    here, away = seat_split(evaluation.review_id, evaluation.batch_id, {member.pk for member in current}, evaluation)
    kept = [member for member in current if member.pk not in away]
    have = {member.pk for member in kept}
    return kept + [member for member in here if member.pk not in have]


def _seats_affect(evaluation):
    from .seats import seat_split

    current = members(evaluation.batch)
    here, away = seat_split(evaluation.review_id, evaluation.batch_id, {member.pk for member in current}, evaluation)
    return bool(here or away)


def _with_seats(current, here):
    have = {member.pk for member in current}
    return current + [member for member in here if member.pk not in have]


def score_roster(evaluation, mark_rows=None, absent=None):
    """Who this evaluation counts.

    A submit records the roster. Stored marks alone do not put a student who had
    already left back onto a later submission's group score. With no snapshot, a
    leaver counts only when they left after the submission, and a student who
    has come back counts when this evaluation already has their mark or absence.
    An Admin move can keep a student on this Batch for a review whose session
    has started, or keep them off it when another Batch owns that review.
    """
    from .seats import seat_split

    current = list(members(evaluation.batch))
    here, away = seat_split(evaluation.review_id, evaluation.batch_id, {member.pk for member in current}, evaluation)
    current = [member for member in current if member.pk not in away]
    if not evaluation.pk or evaluation.status == E.DRAFT or not evaluation.submitted_at:
        return _with_seats(current, here)
    locked = _locked_members(evaluation)
    if locked:
        kept = [member for member in locked if member.pk not in away]
        if evaluation.status != E.REOPENED:
            return _with_seats(kept, here)
        have = {member.pk for member in kept}
        return _with_seats(kept + [member for member in current if member.pk not in have], here)
    submitted = evaluation.submitted_at
    if mark_rows is None:
        mark_rows = saved_marks(evaluation)
    if absent is None:
        absent = absent_ids(evaluation)
    marked_ids = {row.member_id for row in mark_rows if row.member_id}
    marked_ids.update(member_id for member_id in absent if member_id)
    stayed = [member for member in current if member.joined_at <= submitted or member.pk in marked_ids]
    current_ids = {member.pk for member in current}
    extra_ids = marked_ids - current_ids
    if not extra_ids:
        return _with_seats(stayed, here)
    departed = list(
        BatchMember.objects.filter(pk__in=extra_ids, joined_at__gt=submitted).select_related(
            "enrollment__student__user"
        )
    )
    departed.sort(key=lambda member: member.enrollment.student.roll_number)
    return _with_seats(stayed + departed, here)


def student_scores(evaluation, saved=None, absent=None):
    """Per student: weighted total and evaluator score (see reviews.services.score).

    The form passes the marks (saved_marks) and AB set (absent_ids) it has already loaded.
    """
    prefetch_related_objects([evaluation.rubric], "sections__criteria")  # no-op when already loaded
    mark_rows = list(saved_marks(evaluation) if saved is None else saved)
    marks = {}
    for m in mark_rows:
        marks.setdefault(m.member_id, {})[m.criterion_id] = m.score
    absent = absent_ids(evaluation) if absent is None else absent
    group = marks.get(None, {})
    out = []
    for member in score_roster(evaluation, mark_rows, absent):
        mine = {**group, **marks.get(member.pk, {})}
        s = review_services.score(
            evaluation.rubric,
            evaluation.scale_max,
            mine,
            absent=member.pk in absent,
            places=evaluation.review.score_decimals,
        )
        sections = {
            sec.code: sum(mine.get(c.pk, 0) for c in sec.criteria.all())
            for sec in evaluation.rubric.sections.all()
            if not (member.pk in absent and sec.kind == RubricSection.Kind.INDIVIDUAL)
        }
        out.append(StudentScore(member, member.pk in absent, s.total, s.total_max, s.scaled, sections))
    return out


# ------------------------------------------------- earlier reviews and progress register


def earlier_remarks(review, batch, kind):
    """Remarks from this Batch's submitted evaluations in earlier reviews of the semester.

    Both evaluators read the Reviewer's remarks; the Mentor also reads the Mentor's own. Never marks.
    """
    kinds = [Evaluation.Kind.REVIEWER] + ([Evaluation.Kind.MENTOR] if kind == Evaluation.Kind.MENTOR else [])
    return list(
        Evaluation.objects.filter(
            batch=batch,
            review__semester_id=review.semester_id,
            review__number__lt=review.number,
            kind__in=kinds,
            status=Evaluation.Status.SUBMITTED,
        )
        .exclude(remarks="")
        .select_related("review", "evaluator__user")
        .order_by("review__number", "-kind")
    )


NO_BLOCKER = {"", "none", "nil", "na", "n/a", "-", "no"}


def _previous_review_day(previous, batch):
    """The day this Batch sat the previous review: its latest session held so far, else when it was evaluated."""
    from apps.reviews.models import ReviewSession

    day = (
        ReviewSession.objects.filter(
            review=previous, batches=batch, date__lte=timezone.localdate()
        )  # held, not planned
        .exclude(status=ReviewSession.Status.CANCELLED)
        .order_by("-date")
        .values_list("date", flat=True)
        .first()
    )
    if day is None:
        submitted = (
            Evaluation.objects.filter(review=previous, batch=batch, kind=Evaluation.Kind.REVIEWER)
            .exclude(submitted_at=None)
            .values_list("submitted_at", flat=True)
            .first()
        )
        day = timezone.localdate(submitted) if submitted else None
    return day


def progress_register(review, batch, project):
    """The Batch's project-hour entries split at the previous review: those since it in full, a count of the rest."""
    from django.db.models import Count

    previous = review.semester.reviews.filter(number__lt=review.number).order_by("-number").first()
    since = _previous_review_day(previous, batch) if previous else None
    logs = list(
        project.progress_logs.visible()
        .select_related("mentor__user")
        .annotate(comment_count=Count("comments"))
        .order_by("-created_at", "-id")  # a grouped query drops Meta.ordering
    )
    recent = [log for log in logs if since is None or timezone.localdate(log.created_at) > since]
    for log in logs:  # an empty Issues / blockers is saved as "None" (BR-107)
        log.has_blocker = log.issues_blockers.strip().lower().strip(".") not in NO_BLOCKER
    return {
        "previous": previous if since else None,
        "since": since,
        "recent": recent,
        "older": len(logs) - len(recent),
        "total": len(logs),
        "latest": logs[0] if logs else None,
        "blocker": bool(recent and recent[0].has_blocker),
    }


# --------------------------------------------------------------- worklists


def deadline_for(review, evaluation):
    """The date the evaluator works to: the reopen date for a reopened evaluation, else the review's deadline."""
    if evaluation is not None and evaluation.status == "REOPENED":
        return evaluation.reopened_until
    return review.evaluation_deadline


def my_worklist(user, review=None):
    """Evaluations this faculty member must do in published reviews of the active year; one review when given."""
    rows = []
    reviews = (
        Review.objects.filter(semester__academic_year__status="ACTIVE", semester__status="ACTIVE")
        .exclude(status__in=[Review.Status.CONFIGURATION, Review.Status.COMPLETED])
        .select_related("semester")
    )
    if review is not None:
        reviews = reviews.filter(pk=review.pk)
    for review in reviews:
        if review.mentor_evaluates:
            from apps.batches.models import Batch

            for batch in Batch.objects.filter(
                offering__semester=review.semester,
                mentor_assignment__active=True,
                mentor_assignment__faculty__user=user,
            ).select_related("offering__year", "offering__branch", "offering__section"):
                rows.append((review, batch, "MENTOR"))
        for a in review.reviewer_assignments.filter(reviewer__user=user).select_related(
            "batch__offering__year", "batch__offering__branch", "batch__offering__section"
        ):
            rows.append((review, a.batch, "REVIEWER"))
    published = set(
        SectionPublication.objects.filter(review__in={r for r, _, _ in rows}).values_list("review_id", "offering_id")
    )
    rows = [(r, b, k) for r, b, k in rows if (r.pk, b.offering_id) in published]  # D-06
    found = {
        (e.review_id, e.batch_id, e.kind): e
        for e in Evaluation.objects.filter(review__in=[r for r, _, _ in rows], batch__in=[b for _, b, _ in rows])
    }
    return [{"review": r, "batch": b, "kind": k, "evaluation": found.get((r.pk, b.pk, k))} for r, b, k in rows]


def next_to_evaluate(user, review, batch, kind):
    """The evaluator's next open, unsubmitted evaluation after this one, wrapping round; None when done (T-08)."""
    from apps.reviews.scheduling import marking_closed

    rows = [r for r in my_worklist(user) if r["kind"] == kind]  # stay with Mentor or Reviewer work, like the worklist
    here = next(
        (n for n, r in enumerate(rows) if (r["review"].pk, r["batch"].pk, r["kind"]) == (review.pk, batch.pk, kind)),
        -1,
    )
    for r in rows[here + 1 :] + rows[: max(here, 0)]:
        done = r["evaluation"] and r["evaluation"].status == E.SUBMITTED
        if not done and not marking_closed(r["review"], r["batch"]):
            return r
    return None


def batch_navigation(user, review, batch, kind):
    """Prev / Next and the Batch dropdown: the viewer's Batches for this Review and kind, else the Section's."""
    from apps.batches.models import Batch

    order = ("offering__year__year_number", "offering__branch__code", "offering__section__code", "number")
    rows = {r["batch"].pk: r["evaluation"] for r in my_worklist(user, review) if r["kind"] == kind}
    batches = Batch.objects.select_related("offering__year", "offering__branch", "offering__section", "project")
    if batch.pk in rows:
        mine = list(batches.filter(pk__in=rows).order_by(*order))
    else:  # someone else's evaluation: only the Head and Admin may browse the whole Section
        wide = bool({roles.HEAD, roles.ADMIN} & set(user.role_codes()))
        mine = list(
            (batches.filter(offering=batch.offering_id) if wide else batches.filter(pk=batch.pk)).order_by(*order)
        )
        rows = {e.batch_id: e for e in Evaluation.objects.filter(review=review, kind=kind, batch__in=mine)}
    status = {pk: e.get_status_display() for pk, e in rows.items() if e}
    items = [{"batch": b, "status": status.get(b.pk, "Not started"), "current": b.pk == batch.pk} for b in mine]
    groups = []
    for item in items:
        if not groups or groups[-1][0].pk != item["batch"].offering_id:
            groups.append((item["batch"].offering, []))
        groups[-1][1].append(item)
    here = next((n for n, i in enumerate(items) if i["current"]), None)
    return {
        "groups": groups,
        "prev": items[here - 1] if here else None,
        "next": items[here + 1] if here is not None and here + 1 < len(items) else None,
    }


def review_progress(review, batches=None):
    """For the Head: every Batch with its Mentor and Reviewer evaluation status (BR-194).

    `batches` (a Batch queryset or list) limits the rows, e.g. to one page of the progress list.
    """
    from apps.batches.models import Batch

    if batches is None:
        batches = Batch.objects.filter(offering__semester=review.semester).select_related(
            "offering__year", "offering__branch", "offering__section", "mentor_assignment__faculty__user"
        )
    batches = list(batches)
    evaluations = {
        (e.batch_id, e.kind): e for e in review.evaluations.filter(batch__in=batches).select_related("evaluator__user")
    }
    rows = []
    for batch in batches:
        rows.append(
            {
                "batch": batch,
                "mentor": evaluations.get((batch.pk, "MENTOR")) if review.mentor_evaluates else None,
                "reviewer": evaluations.get((batch.pk, "REVIEWER")) if review.reviewer_evaluates else None,
                "reviewer_name": (current_evaluator(review, batch, "REVIEWER") or None),
            }
        )
    return rows


# ------------------------------------------------------------- reminders


def _due_within_a_day(deadline, now):
    return deadline is not None and now < deadline <= now + datetime.timedelta(days=1)


@dataclass
class LateMark:
    """One person who still owes marks after the deadline."""

    recipient: object
    task_key: str
    title: str
    link: str
    about: str
    duplicate: bool = False

    @property
    def token(self):
        return f"{self.recipient.pk}|{self.task_key}"


def late_marks(review, batches, now=None):
    """Mentor and Reviewer evaluations that are late in `batches`.

    A sheet counts when the Section is published, the sitting has started, and the effective
    deadline has passed. Submitted sheets are omitted. A missing Reviewer is omitted.
    The Pending chip is not consulted: the caller passes the Batches the filters already chose.
    """
    from apps.reviews.scheduling import started_batches

    now = now or timezone.now()
    batches = list(batches)
    if not batches:
        return []
    from apps.reviews.models import ReviewerAssignment

    batch_ids = [b.pk for b in batches]
    published = set(review.publications.values_list("offering_id", flat=True))
    started = started_batches(review, batch_ids, now)
    existing = {(e.batch_id, e.kind): e for e in review.evaluations.filter(batch__in=batches)}
    reviewers = {
        a.batch_id: a.reviewer
        for a in ReviewerAssignment.objects.filter(review=review, batch_id__in=batch_ids).select_related(
            "reviewer__user"
        )
    }
    found = []
    for batch in batches:
        if batch.offering_id not in published or batch.pk not in started:
            continue
        for kind, label in (("MENTOR", "Mentor"), ("REVIEWER", "Reviewer")):
            if kind == "MENTOR" and not review.mentor_evaluates:
                continue
            if kind == "REVIEWER" and not review.reviewer_evaluates:
                continue
            if kind == "MENTOR":
                duty = batch.mentor_assignment
                who = duty.faculty if duty.active else None
            else:
                who = reviewers.get(batch.pk)
            evaluation = existing.get((batch.pk, kind))
            if who is None or (evaluation and evaluation.status == E.SUBMITTED):
                continue
            reopened = evaluation and evaluation.status == E.REOPENED and evaluation.reopened_until
            deadline = evaluation.reopened_until if reopened else review.evaluation_deadline
            if not deadline or deadline >= now:
                continue
            found.append(
                LateMark(
                    who.user,
                    reminders.evaluation_key(review.pk, batch.pk, kind),
                    f"Reminder: {review} evaluation is past its deadline",
                    reverse("evaluations:form", args=[review.pk, batch.pk, kind.lower()]),
                    f"{label} · {batch.offering} · Batch {batch.number}",
                )
            )
    return found


def mark_late_duplicates(marks, now=None):
    seen = reminders.recent([m.recipient.pk for m in marks], [m.task_key for m in marks], now)
    for mark in marks:
        mark.duplicate = (mark.recipient.pk, mark.task_key) in seen
    return marks


def send_late_marks(actor, review, marks, tokens):
    """Send the confirmed reminders. Returns (sent, skipped, gone)."""
    current = {m.token: m for m in marks}
    sent, skipped, gone = [], [], []
    for token in dict.fromkeys(tokens):
        mark = current.get(token)
        if mark is None:
            gone.append(token)
            continue
        delivered = reminders.deliver(
            mark.recipient,
            mark.task_key,
            "evaluation.reminder",
            mark.title,
            f"{actor.full_name} sent this.",
            related=review,
            link=mark.link,
        )
        (sent if delivered else skipped).append(mark)
    return sent, skipped, gone


def send_evaluation_reminders(now=None):
    """A day before the evaluation deadline, remind each evaluator still to submit (BR-290)."""
    from apps.batches.models import Batch

    now = now or timezone.now()
    sent = 0
    reviews = Review.objects.filter(semester__academic_year__status="ACTIVE").exclude(
        status__in=[Review.Status.CONFIGURATION, Review.Status.COMPLETED]
    )
    for review in reviews:
        existing = {(e.batch_id, e.kind): e for e in review.evaluations.all()}
        published = review.publications.values("offering")
        for batch in Batch.objects.filter(offering__in=published).select_related("offering__section"):
            for kind in ("MENTOR", "REVIEWER"):
                who = current_evaluator(review, batch, kind)
                evaluation = existing.get((batch.pk, kind))
                if who is None or (evaluation and evaluation.status == E.SUBMITTED):
                    continue
                reopened = evaluation and evaluation.status == E.REOPENED and evaluation.reopened_until
                deadline = evaluation.reopened_until if reopened else review.evaluation_deadline
                if not _due_within_a_day(deadline, now):
                    continue
                key = f"evaluation:{review.pk}:{batch.pk}:{kind}:{deadline:%Y%m%d%H%M}"
                title = f"Due tomorrow: {review} evaluation of Batch {batch.number}, {batch.offering}"
                link = reverse("evaluations:form", args=[review.pk, batch.pk, kind.lower()])
                sent += remind_once(key, [who.user], "evaluation.reminder", title, related=review, link=link)
    return sent
