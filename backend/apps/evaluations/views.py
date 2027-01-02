import datetime
from contextlib import nullcontext
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, prefetch_related_objects
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import branch_choices, offering_sort_key, section_choices
from apps.batches.models import Batch, SectionOffering
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, decide, require
from apps.projects import workspace, workspace_files
from apps.reviews.models import Review, ReviewDocument, ReviewSession
from apps.reviews.policies import coordinator_year_ids
from apps.reviews.scheduling import reviewer_for
from apps.years.services import lock_semester

from . import services
from .models import Evaluation

KINDS = {"mentor": "MENTOR", "reviewer": "REVIEWER"}


def _posted_marks(post):
    """Form fields named m-<criterion>-<member or g> → {(criterion, member or None): value}."""
    marks = {}
    for key, value in post.items():
        if key.startswith("m-"):
            _, crit, who = key.split("-", 2)
            marks[(int(crit), None if who == "g" else int(who))] = value
    return marks


# --------------------------------------------------------- project tab


def project_reviews_tab(request, project):
    """Reviews tab on the project page: schedule, Reviewer and document uploads."""
    batch = project.batch
    if request.method == "POST" and request.POST.get("action") == "upload":
        review = get_object_or_404(Review, pk=request.POST.get("review"), semester=batch.offering.semester)
        document = get_object_or_404(ReviewDocument, pk=request.POST.get("document"), review=review)
        try:
            workspace_files.take(request, project)
            if request.POST.get("source"):
                from apps.projects.deliverable_models import DeliverableSubmissionItem
                from apps.projects.deliverables import use_in_review

                source = get_object_or_404(DeliverableSubmissionItem, pk=request.POST.get("source"))
                version = use_in_review(request.user, review, batch, document, source)
            elif "file" not in request.FILES:
                raise ActionNotAllowed("Choose a file to upload.")
            else:
                version = services.upload(request.user, review, batch, document, request.FILES["file"])
            messages.success(request, f"{document.name} uploaded (version {version.version_no}).")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(f"{reverse('projects:detail', args=[project.pk])}?tab=reviews")
    from apps.results.models import ResultRelease  # the badge says Released once this Section's marks are out

    released = set(ResultRelease.objects.filter(offering=batch.offering).values_list("review_id", flat=True))
    reviews = []
    for review in batch.offering.semester.reviews.filter(publications__offering=batch.offering).order_by("number"):
        session = (
            ReviewSession.objects.filter(review=review, batches=batch)
            .select_related("venue")
            .order_by("status", "date")
            .first()
        )
        rows = services.submissions_for(review, batch)  # versions come prefetched, newest first
        docs = [
            {"doc": doc, "current": current, "history": list(submission.versions.all())[1:] if submission else []}
            for doc, submission, current in rows
        ]
        reviews.append(
            {
                "review": review,
                "released": review.pk in released,
                "session": session,
                "reviewer": reviewer_for(review, batch),
                "docs": docs,
                "missing": [doc.name for doc, _, current in rows if doc.required and current is None],  # BR-149
            }
        )
    may_upload = can(request.user, "submission.upload", project)
    reusable = []
    if may_upload:
        from apps.projects.deliverables import reusable_files

        reusable = reusable_files(project)
    return {
        "reviews": reviews,
        "may_upload": may_upload,
        "has_review_documents": any(item["docs"] for item in reviews),
        "reusable": reusable,
        "from_workspace": workspace_files.of(project) if may_upload else [],
    }


# ------------------------------------------------------------ worklists


@login_required
def worklist(request):
    if not (request.user.has_role(roles.MENTOR) or request.user.has_role(roles.REVIEWER)):
        raise Http404
    rows = services.my_worklist(request.user)
    role = roles.current_role(request)
    other = None  # the other role's waiting work, named when the selected role has none
    if role in (roles.MENTOR, roles.REVIEWER):  # faculty holding both roles see the selected role's work
        hidden = [r for r in rows if r["kind"] != role]
        rows = [r for r in rows if r["kind"] == role]
        if hidden and not rows:
            code = hidden[0]["kind"]
            waiting = [r for r in hidden if not (r["evaluation"] and r["evaluation"].status == "SUBMITTED")]
            other = {"code": code, "label": roles.LABELS[code], "count": len(waiting), "total": len(hidden)}
    for r, missing in zip(rows, services.missing_documents_bulk(rows), strict=True):
        r["missing"] = missing
        r["reopened"] = bool(r["evaluation"] and r["evaluation"].status == "REOPENED")
        r["deadline"] = services.deadline_for(r["review"], r["evaluation"])  # the form shows the same date
    # Grouped under "Review · Section" headings, Mentor work before Reviewer work, then Batch order.
    rows.sort(
        key=lambda r: (
            r["review"].semester.semester_no,
            r["review"].number,
            r["batch"].offering_id,
            r["kind"] != "MENTOR",
            r["batch"].number,
        )
    )
    show_as = len({r["kind"] for r in rows}) > 1
    # Documents: when every Batch in a group is the same, the group heading says it and the column goes.
    counts: dict = {}
    for r in rows:
        counts.setdefault((r["review"].pk, r["batch"].offering_id), set()).add(len(r["missing"]))
    show_docs = any(len(c) > 1 for c in counts.values())
    for r in rows:
        r["group_missing"] = next(iter(counts[(r["review"].pk, r["batch"].offering_id)]))
    # One filled button: the first evaluation still to do; the others are plain.
    first = next((r for r in rows if not (r["evaluation"] and r["evaluation"].status == "SUBMITTED")), None)
    if first is not None:
        first["primary"] = True
    return render(
        request,
        "evaluations/worklist.html",
        {
            "rows": rows,
            "role_label": roles.LABELS.get(role, ""),
            "other": other,
            # "As" only while the list mixes Mentor and Reviewer work.
            "show_as": show_as,
            "show_docs": show_docs,
            "columns": 3 + show_as + show_docs,
        },
    )


@login_required
def progress(request, review_id):
    review = get_object_or_404(Review.objects.select_related("semester__academic_year"), pk=review_id)
    may_extend = can(request.user, "review.extend_evaluation", review)
    if not may_extend and not coordinator_year_ids(request.user):
        require(request.user, "review.extend_evaluation", review)
    if request.method == "POST":
        require(request.user, "review.extend_evaluation", review)
        try:
            date = datetime.date.fromisoformat(request.POST.get("date", ""))
        except ValueError:
            messages.error(request, "Choose a date.")
            return redirect("evaluations:progress", review.pk)
        try:
            if request.POST.get("action") == "reopen":
                evaluation = get_object_or_404(Evaluation, pk=request.POST.get("evaluation"), review=review)
                services.reopen(request.user, evaluation, date)
                messages.success(request, f"{evaluation} reopened until {date:%d %b %Y}.")
            else:
                services.extend_deadline(request.user, review, date)
                messages.success(request, f"Evaluation deadline set to {date:%d %b %Y}.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect("evaluations:progress", review.pk)
    batches = Batch.objects.filter(offering__semester=review.semester).select_related(
        "offering__year", "offering__branch", "offering__section", "mentor_assignment__faculty__user"
    )
    if not may_extend:
        batches = batches.filter(offering__year_id__in=coordinator_year_ids(request.user))
    offerings = list(
        SectionOffering.objects.filter(batches__in=batches).distinct().select_related("year", "branch", "section")
    )
    offerings.sort(key=offering_sort_key)
    published = set(review.publications.values_list("offering_id", flat=True))
    keep = _section_filters(request, offerings, published)
    for key, field in FILTER_FIELDS:
        if keep[key] not in ("", "all"):
            batches = batches.filter(**{f"offering__{field}": keep[key]})
    batches = batches.order_by(
        "offering__year__year_number", "offering__branch__code", "offering__section__code", "number"
    )
    # Pending over every Batch the filters show in a scheduled Section, not only this page: one count per kind.
    kinds = [k for k, on in (("MENTOR", review.mentor_evaluates), ("REVIEWER", review.reviewer_evaluates)) if on]
    scheduled = batches.filter(offering_id__in=published)
    submitted = dict(
        Evaluation.objects.filter(review=review, batch__in=scheduled, status=Evaluation.Status.SUBMITTED)
        .values_list("kind")
        .annotate(n=Count("pk"))
        .order_by()
    )
    total = batches.count()
    expected = scheduled.count() * len(kinds)  # evaluations due in the scheduled Sections the filters show
    pending = expected - sum(submitted.get(k, 0) for k in kinds)
    # Every chip counts the Batches it lists, as "All" does.
    done_all = Count(
        "evaluations",
        filter=Q(
            evaluations__review=review, evaluations__status=Evaluation.Status.SUBMITTED, evaluations__kind__in=kinds
        ),
    )
    n_scheduled = scheduled.count()
    n_submitted = scheduled.annotate(done=done_all).filter(done__gte=len(kinds)).count()
    chip_counts = {"pending": n_scheduled - n_submitted, "submitted": n_submitted, "unscheduled": total - n_scheduled}
    state = request.GET.get("state", "")
    if state not in PROGRESS_STATES and state != "all":
        state = "pending" if pending else "all"  # opens on the work still to do, not every Batch
    # A Section the review is not scheduled for has no evaluations yet: it shows as its group line only.
    in_scope = [o for o in offerings if all(keep[k] in ("", "all", str(getattr(o, f))) for k, f in FILTER_FIELDS)]
    collapsed = [o for o in in_scope if o.pk not in published] if state in ("all", "unscheduled") else []
    if state in ("all", "unscheduled"):
        batches = scheduled if state == "all" else batches.none()
    elif state in ("pending", "submitted"):
        done = Count(
            "evaluations",
            filter=Q(
                evaluations__review=review, evaluations__status=Evaluation.Status.SUBMITTED, evaluations__kind__in=kinds
            ),
        )
        batches = scheduled.annotate(done=done)
        batches = batches.filter(done__lt=len(kinds)) if state == "pending" else batches.filter(done__gte=len(kinds))
    page = Paginator(batches, PROGRESS_PER_PAGE).get_page(request.GET.get("page"))
    in_year = [o for o in offerings if keep["year"] in ("", "all", str(o.year_id))]
    query = urlencode({k: v for k, v in {**keep, "state": state}.items() if v})
    year = next((o.year for o in offerings if str(o.year_id) == keep["year"]), None)
    rows = [
        {**r, "off": r["batch"].offering_id not in published}
        for r in services.review_progress(review, page.object_list)
    ]
    return render(
        request,
        "evaluations/progress.html",
        {
            "review": review,
            "rows": rows,
            "may_extend": may_extend,
            "overdue_count": 0 if may_extend else len(services.late_marks(review, scheduled)),
            # Reopening is explained only when a submitted evaluation (with its Reopen button) is listed.
            "may_reopen_any": any(
                ev and ev.status == Evaluation.Status.SUBMITTED for r in rows for ev in (r["mentor"], r["reviewer"])
            ),
            "pending": pending,
            "pending_batches": chip_counts["pending"],  # the title leads with Batches, as the chips count them
            "overdue": bool(review.evaluation_deadline and review.evaluation_deadline < timezone.now()),
            "expected": expected,
            "total": total,
            "page": page,
            "filters": keep,
            "state": state,
            "states": [(key, label, chip_counts[key]) for key, label in PROGRESS_STATES.items()],
            "collapsed": collapsed if not page.has_next() else [],  # after the last page of Batches
            "none_scheduled_in": year,
            "filter_query": urlencode({k: v for k, v in keep.items() if v}),
            "querystring": query,
            "years": list(dict.fromkeys(o.year for o in offerings)),
            "branches": branch_choices(o.branch for o in in_year),
            "sections": section_choices(o.section for o in in_year),
        },
    )


PROGRESS_PER_PAGE = 50
FILTER_FIELDS = (("year", "year_id"), ("branch", "branch_id"), ("sec", "section_id"))
PROGRESS_STATES = {"pending": "Pending", "submitted": "Submitted", "unscheduled": "Not scheduled"}


def _section_filters(request, offerings, published=()):
    """Year / Branch / Section as on Release Results: opens on the first Year the review is scheduled in
    (else the first Year); "all" shows every Year."""
    keep = {k: request.GET.get(k, "") for k in ("year", "branch", "sec")}
    if "year" not in request.GET:
        first = next((o for o in offerings if o.pk in published), offerings[0] if offerings else None)
        keep["year"] = str(first.year_id) if first else "all"
    in_year = [o for o in offerings if keep["year"] in ("", "all", str(o.year_id))]
    if keep["branch"] not in {"", *(str(o.branch_id) for o in in_year)}:
        keep["branch"] = ""  # not in this Year: show "All Branches" and mean it
    in_branch = [o for o in in_year if keep["branch"] in ("", str(o.branch_id))]
    if keep["sec"] not in {"", *(str(o.section_id) for o in in_branch)}:
        keep["sec"] = ""
    if keep["year"] not in {"", "all", *(str(o.year_id) for o in offerings)}:
        keep["year"] = "all"
    return keep


# ------------------------------------------------------------ the form


def _save_evaluation(request, evaluation):
    marks, absent = _posted_marks(request.POST), request.POST.getlist("absent")
    remarks = request.POST.get("remarks", "")
    autosave = request.headers.get("X-Autosave") == "1"
    try:
        if request.POST.get("action") == "submit":
            services.submit(request.user, evaluation, marks, absent, remarks)
            admin_only = request.user.has_role(roles.ADMIN) and not (
                request.user.has_role(roles.MENTOR) or request.user.has_role(roles.REVIEWER)
            )
            if admin_only:
                messages.success(request, "Evaluation submitted and locked.")
                return redirect("evaluations:progress", evaluation.review_id)
            nxt = services.next_to_evaluate(request.user, evaluation.review, evaluation.batch, evaluation.kind)
            if nxt is None:
                messages.success(request, "Evaluation submitted and locked.")
                return redirect("evaluations:list")
            messages.success(
                request,
                f"Evaluation submitted and locked. Next: {nxt['review']} · Batch {nxt['batch'].number} "
                f"({nxt['kind'].title()}).",
            )
            return redirect(
                "evaluations:form",
                nxt["review"].pk,
                nxt["batch"].pk,
                {"MENTOR": "mentor", "REVIEWER": "reviewer"}[nxt["kind"]],
            )
        services.save_draft(request.user, evaluation, marks, absent, remarks)
        if autosave:
            return JsonResponse({"ok": True, "missing": services.missing_marks(evaluation)})
        messages.success(request, "Draft saved.")
    except ActionNotAllowed as exc:
        if autosave:
            return JsonResponse({"ok": False, "error": exc.reason}, status=400)
        messages.error(request, exc.reason)
    return redirect(request.path)


def _marksheet(evaluation, saved, scores):
    marks = {(mark.criterion_id, mark.member_id): mark.score for mark in saved}
    current = {member.pk for member in services.members(evaluation.batch)}
    assessed = {member.pk for member in services.assessment_members(evaluation)}
    students = [
        {
            "score": score,
            "member": score.member,
            "left": score.member.pk not in current and score.member.pk not in assessed,
            "missing": 0,
        }
        for score in scores
    ]
    sections = []
    first_individual = first_group = None
    group_missing = 0
    for section in evaluation.rubric.sections.all():
        criteria = list(section.criteria.all())
        rows = []
        group_marks = []
        if section.kind == "GROUP":
            first_group = first_group or section.pk
            group_marks = [{"criterion": c, "value": marks.get((c.pk, None), "")} for c in criteria]
            group_missing += sum(cell["value"] == "" for cell in group_marks)
        else:
            first_individual = first_individual or section.pk
            for student in students:
                cells = [{"criterion": c, "value": marks.get((c.pk, student["member"].pk), "")} for c in criteria]
                if not student["score"].absent:
                    student["missing"] += sum(cell["value"] == "" for cell in cells)
                rows.append({"student": student, "cells": cells})
        sections.append(
            {
                "section": section,
                "criteria": criteria,
                "rows": rows,
                "group_marks": group_marks,
                "weight_hundredths": int(section.weight_pct * 100),
            }
        )
    return {
        "sections": sections,
        "students": students,
        "first_individual": first_individual,
        "first_group": first_group,
        "group_missing": group_missing,
        "scoring": {
            "weighted_max": int(evaluation.rubric.total_max * 10_000),
            "scale_hundredths": int(evaluation.scale_max * 100),
            "places": evaluation.review.score_decimals,
        },
    }


@login_required
def evaluation_form(request, review_id, batch_id, kind):
    if kind not in KINDS:
        raise Http404
    review = get_object_or_404(Review.objects.select_related("semester__academic_year"), pk=review_id)
    batch = get_object_or_404(
        Batch.objects.select_related("offering", "project", "mentor_assignment__faculty__user", "leader__user"),
        pk=batch_id,
        offering__semester=review.semester,
    )
    batch.offering.semester = review.semester
    kind = KINDS[kind]
    saving = request.method == "POST"
    with transaction.atomic() if saving else nullcontext():
        if saving:
            review.semester = lock_semester(review.semester_id)
            batch.offering.semester = review.semester
            if review.semester.is_closed:
                raise ActionNotAllowed("The semester is closed and read-only.")
            SectionOffering.objects.select_for_update(no_key=True).get(pk=batch.offering_id)
            batch.refresh_from_db(fields=["mentor_assignment"])
        if review.semester.is_closed:
            require(request.user, "project.view", batch.project)
        evaluation = Evaluation.objects.filter(review=review, batch=batch, kind=kind).first()
        if evaluation is not None:
            evaluation.review, evaluation.batch = review, batch
        if evaluation is None or can(request.user, "evaluation.edit", evaluation) or saving:
            start = services.get_or_start if saving else services.find_or_new
            try:
                evaluation = start(request.user, review, batch, kind)
            except ActionNotAllowed:
                if evaluation is None:
                    raise
        evaluation.review, evaluation.batch = review, batch
        require(request.user, "evaluation.view", evaluation)
        if saving:
            return _save_evaluation(request, evaluation)

    editing = decide(request.user, "evaluation.edit", evaluation)

    if evaluation.pk:  # marks, absences and the rubric load once for every helper below
        prefetch_related_objects([evaluation], "marks", "absences", "rubric__sections__criteria")
    saved = services.saved_marks(evaluation)
    absent = services.absent_ids(evaluation)
    scores = services.student_scores(evaluation, saved, absent)
    other = None
    reviewer_absent = services.absent_at_review(review, batch) if kind == "MENTOR" else set()
    if kind == "MENTOR":
        other = Evaluation.objects.filter(review=review, batch=batch, kind="REVIEWER", status="SUBMITTED").first()
        if other and not can(request.user, "evaluation.view", other):
            other = None
    project = getattr(batch, "project", None)
    progress = None
    if project is not None:  # milestones and TRL next to the marks (approved and set on the project page)
        from apps.disputes.models import Challenge
        from apps.projects import services as projects

        milestones = projects.milestone_rows(project)
        from apps.projects.deliverables import reviewer_evidence

        evidence = {row["progress"].pk: row["items"] for row in reviewer_evidence(project)}
        for milestone in milestones:
            milestone.reviewer_items = evidence.get(milestone.pk, [])
        challenge = Challenge.objects.filter(review=review, project=project, status=Challenge.Status.UNRESOLVED).first()
        progress = {
            "project": project,
            "milestones": milestones,
            "approved": sum(1 for m in milestones if m.is_approved),
            "current": next((m for m in milestones if m.is_current), None),
            "trl": project.current_trl,
            "expected": review.expected_trl,
            "below": bool(review.expected_trl and project.current_trl < review.expected_trl),
            "overdue_count": sum(1 for m in milestones if m.is_overdue),
            "challenge": challenge,
            # The link shows only to whoever the raise page lets in: this Batch's Reviewer for an open review.
            "may_challenge": challenge is None
            and kind == "REVIEWER"
            and not project.is_closed
            and not review.semester.is_closed
            and review.status != Review.Status.COMPLETED
            and review.is_published_for(batch.offering_id)
            and review.reviewer_assignments.filter(batch=batch, reviewer__user=request.user).exists()
            and not review.challenges.filter(project=project).exists(),
        }
    files = services.submissions_for(review, batch)  # the Files card and the missing-documents warning
    show_workspace = kind == "MENTOR" and project is not None and can(request.user, "workspace.view", project)
    register = None
    hour_attendance = None
    if project is not None and can(request.user, "progress.view", project):
        register = services.progress_register(review, batch, project)
        if kind == "REVIEWER":
            from apps.projects.services import attendance_counts

            students = [score.member.enrollment.student for score in scores]
            counts = attendance_counts(project, students)
            if counts:
                hour_attendance = [
                    {"name": student.user.full_name, "roll": student.roll_number, "attendance": counts.get(student.pk)}
                    for student in students
                ]
    return render(
        request,
        "evaluations/form.html",
        {
            "progress": progress,
            "register": register,
            "hour_attendance": hour_attendance,
            "show_workspace": show_workspace and workspace.stream(project).exists(),
            "earlier": services.earlier_remarks(review, batch, kind),
            "review": review,
            "batch": batch,
            "evaluation": evaluation,
            "nav": services.batch_navigation(request.user, review, batch, kind),
            "kind_slug": kind.lower(),
            "may_edit": editing.allowed,
            "read_only_reason": "This evaluation is submitted and locked."
            if evaluation.status == Evaluation.Status.SUBMITTED
            else editing.reason,
            "scores": scores,
            "missing": services.missing_marks(evaluation),
            "missing_docs": services.missing_documents(review, batch, files),
            "files": files,
            "evaluated": evaluation.evaluated_files.select_related("version__file", "submission__document")
            if evaluation.pk
            else [],
            "other": other,
            "reviewer_absent": reviewer_absent,
            "other_scores": services.student_scores(other) if other else None,
            "deadline": services.deadline_for(review, evaluation),
            **_marksheet(evaluation, saved, scores),
        },
    )


def _remind_batches(review, years, data):
    batches = Batch.objects.filter(offering__semester=review.semester, offering__year_id__in=years).select_related(
        "offering__year", "offering__branch", "offering__section", "mentor_assignment__faculty__user"
    )
    year = data.get("year") or ""
    if year.isdigit():
        if int(year) not in years:
            return batches.none()
        batches = batches.filter(offering__year_id=int(year))
    if (data.get("branch") or "").isdigit():
        batches = batches.filter(offering__branch_id=int(data["branch"]))
    if (data.get("sec") or "").isdigit():
        batches = batches.filter(offering__section_id=int(data["sec"]))
    return batches


@login_required
def remind_overdue(request, review_id):
    """Preview, then remind every late Mentor and Reviewer in the coordinator's current filters."""
    from apps.reviews.policies import _review_not_completed, _semester_editable

    review = get_object_or_404(Review.objects.select_related("semester__academic_year"), pk=review_id)
    years = coordinator_year_ids(request.user)
    if not years:
        raise ActionNotAllowed("Your role does not allow this action.")
    for check in (_semester_editable, _review_not_completed):
        result = check(request.user, review)
        if result is not None:
            raise ActionNotAllowed(result.reason)
    data = request.POST if request.method == "POST" else request.GET
    kept = {key: data.get(key, "") for key in ("year", "branch", "sec")}
    marks = services.mark_late_duplicates(services.late_marks(review, _remind_batches(review, years, kept)))
    back = reverse("evaluations:progress", args=[review.pk])
    query = urlencode({k: v for k, v in kept.items() if v})
    if query:
        back = f"{back}?{query}"
    ctx = {"review": review, "plan": marks, "back": back, "kept": kept}
    if request.method == "POST":
        sent, skipped, gone = services.send_late_marks(request.user, review, marks, request.POST.getlist("task"))
        ctx.update(done=True, sent=sent, skipped=skipped, gone=gone)
    ctx["sendable"] = sum(1 for mark in marks if not mark.duplicate)
    ctx["recipients"] = len({mark.recipient.pk for mark in marks if not mark.duplicate})
    return render(request, "evaluations/remind.html", ctx)
