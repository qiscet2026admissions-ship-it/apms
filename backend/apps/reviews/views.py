from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.batches.models import SectionOffering
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.years.access import closed_semesters
from apps.years.models import SemesterProject

from . import rubric_form, section_row, services
from .forms import (
    CriterionFormSet,
    DocumentFormSet,
    FilledCriterionFormSet,
    FilledDocumentFormSet,
    ReviewSettingsForm,
    SectionForm,
    kept,
)
from .models import Review, Rubric, RubricSection
from .policies import coordinator_year_ids, section_ids_for
from .presets import PRESETS
from .sections_tab import sections_tab


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _semester(request):
    source = SemesterProject.objects.filter(academic_year__status__in=["ACTIVE", "DRAFT"])
    if not can(request.user, "academic_year.manage"):
        source = source.exclude(closed_semesters())
    semesters = list(
        source.select_related("academic_year").order_by("-academic_year__start_year", "semester_no")
    )
    chosen = next((s for s in semesters if s.pk == _int(request.GET.get("semester"))), None)
    chosen = (
        chosen or next((s for s in semesters if s.status == "ACTIVE"), None) or (semesters[0] if semesters else None)
    )
    return chosen, semesters


def _scheduled_count(user, review):
    """Sections scheduled that the viewer can see (everything for the Head and Admin)."""
    if review.is_configurable:
        return 0
    visible = section_ids_for(user, review)
    publications = review.publications.all() if visible is None else review.publications.filter(offering_id__in=visible)
    return publications.count()


def _review_badge(user, review, scheduled, total):
    """The review's state as this viewer sees it: once all of their Sections are scheduled and a session date has
    come, it is "Evaluation open" (as each Section's card says), not "Scheduled"."""
    from django.utils import timezone

    if review.status == review.Status.PUBLISHED and total and scheduled >= total:
        visible = section_ids_for(user, review)
        sessions = review.sessions.filter(date__lte=timezone.localdate())
        if visible is not None:
            sessions = sessions.filter(offering_id__in=visible)
        if sessions.exists():
            return "Evaluation open"
    return review.get_status_display()


def _blocker_target(problem):
    """Set-up anchor for a review-level blocker."""
    text = problem.lower()
    if "document" in text:
        return "#documents"
    if "deadline" in text or "some marks" in text:
        return "#scoring"
    return "#rubrics"


def _rubric_title(review, rubric, shared):
    """Name the rubric after who actually marks with it."""
    if rubric.evaluator == Rubric.Evaluator.COMMON or shared:
        who = [n for n, on in (("Mentor", review.mentor_evaluates), ("Reviewer", review.reviewer_evaluates)) if on]
        return "Rubric — " + " and ".join(who) if who else "Rubric"
    return f"{rubric.get_evaluator_display()} rubric"


@login_required
def review_list(request):
    require(request.user, "review.view_config")
    semester, semesters = _semester(request)
    if semester is None:
        messages.info(request, "Create an academic year first.")
        return redirect("years:list")
    here = f"{reverse('reviews:list')}?semester={semester.pk}"
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "add":
                source = semester.reviews.filter(pk=_int(request.POST.get("copy_from"))).first()
                review = services.add_review(request.user, semester, copy_from=source)
                messages.success(request, f"{review.name} added.")
                return redirect("reviews:detail", review.pk)
            if action == "preset":
                services.apply_preset(request.user, semester, request.POST.get("preset"))
                messages.success(request, "Preset applied.")
            if action == "remove":
                review = get_object_or_404(Review, pk=request.POST.get("review"), semester=semester)
                services.remove_review(request.user, review)
                messages.success(request, f"{review.name} removed.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(here)

    reviews = list(
        semester.reviews.annotate(scheduled=Count("publications")).prefetch_related("rubrics__sections__criteria")
    )
    for r in reviews:
        # "N to fix" is for the people who can fix it; the others see the status only.
        r.may_fix = r.is_configurable and can(request.user, "review.configure", r)
        r.problems = services.review_problems(r, named=False) if r.may_fix else []
    with_batches = set(
        SectionOffering.objects.filter(semester=semester, batches__isnull=False).values_list("pk", flat=True)
    )
    sections = len(with_batches)
    for r in reviews:
        # Mentors and Reviewers count only the Sections they work in, so "N of M scheduled" compares like with like.
        visible = section_ids_for(request.user, r)
        r.section_total = sections if visible is None else len(visible & with_batches)
        if visible is not None:
            r.scheduled = r.publications.filter(offering_id__in=visible).count()
        r.badge = _review_badge(request.user, r, r.scheduled, r.section_total)
    total = sum((r.total_marks for r in reviews), 0)
    return render(
        request,
        "reviews/list.html",
        {
            "semester": semester,
            "compact_layout": True,
            "semesters": semesters,
            "semesters_span_years": len({s.academic_year_id for s in semesters}) > 1,
            "reviews": reviews,
            "sections": sections,
            "total": total,
            "may_add": can(request.user, "review.add", semester),
            "may_progress": can(request.user, "review.extend_evaluation"),
            "presets": PRESETS,
        },
    )


@login_required
def review_detail(request, pk):
    review = get_object_or_404(Review.objects.select_related("semester__academic_year"), pk=pk)
    require(request.user, "review.view_config")
    if review.semester.is_closed:
        require(request.user, "academic_year.manage")
    may_edit = can(request.user, "review.configure", review)
    edit_section = _int(request.GET.get("section"))
    add_to = _int(request.GET.get("add_section"))
    edit_rubric = _int(request.GET.get("rubric"))
    posted_blocks = None  # (rubric pk, blocks) when a whole-rubric save comes back with errors
    setup_url = reverse("reviews:detail", args=[review.pk]) + "?tab=setup"

    if request.method == "POST" and request.POST.get("action") in section_row.ROW_ACTIONS:
        return redirect(section_row.handle(request, review))  # set up one Section from its row
    if request.method == "POST":
        action = request.POST.get("action")
        back = "#blockers"
        try:
            if action == "settings":
                back = "#scoring"
                form = ReviewSettingsForm(request.POST)
                if not form.is_valid():
                    messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
                else:
                    services.update_settings(request.user, review, **form.cleaned_data)
                    messages.success(request, "Settings saved.")
            elif action == "section":
                rubric = get_object_or_404(Rubric, pk=request.POST.get("rubric"), review=review)
                section = rubric.sections.filter(pk=_int(request.POST.get("section"))).first()
                back = f"#section-{section.pk}" if section else f"#rubric-{rubric.pk}"
                form = SectionForm(request.POST)
                criteria = CriterionFormSet(request.POST, prefix="cr")
                if form.is_valid() and criteria.is_valid():
                    rows = [(c["name"], c["max_marks"]) for c in kept(criteria)]
                    saved = services.save_section(request.user, rubric, section, criteria=rows, **form.cleaned_data)
                    back = f"#section-{saved.pk}" if saved is not None else back
                    messages.success(request, "Part saved.")
                else:
                    messages.error(request, "Check the part: code, name, weight and every criterion need values.")
                    reopen = (
                        f"section={section.pk}#section-{section.pk}"
                        if section
                        else f"add_section={rubric.pk}#rubric-{rubric.pk}-add"
                    )
                    return redirect(f"{setup_url}&{reopen}")
            elif action == "rubric":
                rubric = get_object_or_404(Rubric, pk=request.POST.get("rubric"), review=review)
                back = f"#rubric-{rubric.pk}"
                blocks = rubric_form.blocks_for(rubric, request.POST)
                sections, valid = rubric_form.cleaned(blocks)
                if valid:
                    services.save_rubric(request.user, rubric, sections)
                    messages.success(request, "Rubric saved.")
                else:
                    messages.error(request, "Check the marked fields: each part needs a code, name and weight.")
                    posted_blocks = (rubric.pk, blocks)
            elif action in ("move_up", "move_down"):
                section = get_object_or_404(RubricSection, pk=request.POST.get("section"), rubric__review=review)
                back = f"#section-{section.pk}"
                services.move_section(request.user, section, -1 if action == "move_up" else 1)
            elif action == "delete_section":
                section = get_object_or_404(RubricSection, pk=request.POST.get("section"), rubric__review=review)
                back = f"#rubric-{section.rubric_id}"
                services.delete_section(request.user, section)
                messages.success(request, f"{section.code} removed.")
            elif action == "copy_documents":
                back = "#documents"
                source = get_object_or_404(Review, pk=request.POST.get("source"))
                services.copy_documents(request.user, review, source)
                messages.success(request, f"Document checklist copied from {source.name}.")
            elif action == "documents":
                back = "#documents"
                formset = DocumentFormSet(request.POST, prefix="doc")
                if formset.is_valid():
                    services.save_documents(request.user, review, [(d["name"], d["required"]) for d in kept(formset)])
                    messages.success(request, "Document checklist saved.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        if posted_blocks is None:
            return redirect(setup_url + back)
        edit_rubric = posted_blocks[0]  # show the form again with what was typed

    editing = may_edit and bool(edit_section or add_to or edit_rubric)  # one section form open: the others wait
    rubrics = []
    for rubric in review.rubrics.prefetch_related("sections__criteria"):
        sections = list(rubric.sections.all())
        weight = sum(s.weight_pct for s in sections)
        for s in sections:
            if may_edit and s.pk == edit_section:
                s.other_weight = services.plain(weight - s.weight_pct)
                s.form = SectionForm(
                    initial={"code": s.code, "name": s.name, "kind": s.kind, "weight_pct": services.plain(s.weight_pct)}
                )
                s.criteria_formset = (FilledCriterionFormSet if s.criteria.exists() else CriterionFormSet)(
                    prefix="cr", initial=[{"name": c.name, "max_marks": c.max_marks} for c in s.criteria.all()]
                )
        new = None
        if may_edit and add_to == rubric.pk:
            n = len(sections) + 1
            new = {
                "form": SectionForm(initial={"code": f"M{n}", "kind": "GROUP", "weight_pct": 0}),
                "criteria": CriterionFormSet(prefix="cr"),
                "other_weight": services.plain(weight),
            }
        blocks = None
        if posted_blocks and posted_blocks[0] == rubric.pk:
            blocks = posted_blocks[1]
        elif may_edit and edit_rubric == rubric.pk:
            blocks = rubric_form.blocks_for(rubric)
        rubrics.append(
            {
                "rubric": rubric,
                "sections": sections,
                "blocks": blocks,
                "empty_block": rubric_form.empty_block() if blocks is not None else None,
                "other_weight": services.plain(weight),
                "formula": services.formula(review, rubric),
                "problems": services.rubric_problems(rubric),
                "new": new,
            }
        )
    settings_form = ReviewSettingsForm(
        initial={
            "mentor_score_max": services.plain(review.mentor_score_max),
            "reviewer_score_max": services.plain(review.reviewer_score_max),
            "rubric_mode": review.rubric_mode,
            "score_decimals": review.score_decimals,
            "deadline": services.deadline_date(review),
            "expected_trl": review.expected_trl,
            "ranking_weight": services.plain(review.ranking_weight) if review.ranking_weight is not None else None,
        }
    )
    docs = list(review.documents.all())
    documents = (FilledDocumentFormSet if docs else DocumentFormSet)(
        prefix="doc", initial=[{"name": d.name, "required": d.required} for d in docs]
    )
    # A published review shows its set-up read-only; identical Mentor and Reviewer rubrics are shown once.
    shapes = {
        tuple(
            (s.code, s.name, s.kind, s.weight_pct, tuple((c.name, c.max_marks) for c in s.criteria.all()))
            for s in item["sections"]
        )
        for item in rubrics
    }
    shared_rubric = not review.is_configurable and len(rubrics) > 1 and len(shapes) == 1
    if shared_rubric and all(len(item["formula"]) > 2 for item in rubrics):
        first = rubrics[0]["formula"]  # total, then each evaluator's score line, then rounding
        rubrics[0]["formula"] = [first[0], *(line for item in rubrics for line in item["formula"][1:-1]), first[-1]]
    for item in rubrics:
        item["title"] = _rubric_title(review, item["rubric"], shared_rubric)

    may_publish = can(request.user, "review.publish", review)
    problems = services.review_problems(review, named=False) if review.is_configurable else []
    sections = sections_tab(request, review, may_publish, waiting=bool(problems))
    focus_row = sections["focus_row"]
    if focus_row is not None and may_publish and focus_row["state"] != "scheduled":
        sections["panel"] = section_row.panel(
            request,
            review,
            focus_row,
            may_schedule=can(request.user, "review.schedule", review),
            may_assign=can(request.user, "review.assign_reviewers", review),
        )
    elif focus_row is not None:
        sections["row_note"] = section_row.take_note(request, focus_row["offering"].pk)
        if focus_row["state"] == "scheduled":
            sections["scheduled_detail"] = section_row.scheduled_detail(
                review, focus_row["offering"], may_publish, viewer=request.user, role=roles.current_role(request)
            )
    tab = request.GET.get("tab")
    if editing:
        tab = "setup"
    elif sections["focus"] is not None:
        tab = "sections"
    elif tab not in ("setup", "sections"):
        tab = "setup" if review.is_configurable else "sections"
    scheduled_count = _scheduled_count(request.user, review)
    return render(
        request,
        "reviews/detail.html",
        {
            **sections,
            "compact_layout": True,
            "review": review,
            "tab": tab,
            "may_edit": may_edit,
            "editing": editing,
            "rubrics": rubrics,
            "settings_form": settings_form,
            "documents": documents,
            "problems": problems,
            "blockers": [{"text": p, "target": _blocker_target(p)} for p in problems] if may_edit else [],
            "edit_section": edit_section,
            "may_publish": may_publish,
            "scheduled_count": scheduled_count,
            "review_badge": _review_badge(request.user, review, scheduled_count, sections["summary"]["total"]),
            "docs": docs,
            "may_progress": can(request.user, "review.extend_evaluation", review)
            or bool(coordinator_year_ids(request.user)),
            "shared_rubric": shared_rubric,
            "document_sources": Review.objects.filter(
                semester__academic_year=review.semester.academic_year, documents__isnull=False
            )
            .exclude(pk=review.pk)
            .distinct()
            .select_related("semester")
            .order_by("semester__semester_no", "number"),
        },
    )
