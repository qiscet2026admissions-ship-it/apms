from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.permissions import ActionNotAllowed, can, require

from . import services
from .forms import (
    ChecklistFormSet,
    CreateYearForm,
    MilestoneFormSet,
    RankingForm,
    SubmissionDeadlineForm,
    TRLFormSet,
    kept_rows,
)
from .models import AcademicYear, SemesterProject

TABS = [("milestones", "Milestones"), ("submission", "Final Submission"), ("ranking", "Ranking"), ("trl", "TRL")]


def _students_in(semester):
    """Active students placed in this semester's course semesters (Semester II → VIII, VI …)."""
    from apps.academics.models import Student

    return (
        Student.objects.filter(status="ACTIVE", current_semester_no__isnull=False)
        .filter(current_semester_no__in=[n for n in range(1, 21) if (n - semester.semester_no) % 2 == 0])
        .count()
    )


def _visible_years(user):
    years = AcademicYear.objects.all()
    if not can(user, "academic_year.view_draft"):
        years = years.exclude(status=AcademicYear.Status.DRAFT)
    return years


def _get_year(user, pk):
    year = get_object_or_404(AcademicYear, pk=pk)
    if year.status == AcademicYear.Status.DRAFT and not can(user, "academic_year.view_draft"):
        raise Http404
    return year


@login_required
def year_list(request):
    may_manage = can(request.user, "academic_year.manage")
    source = services.previous_year()
    form = None
    if may_manage:
        latest = AcademicYear.objects.order_by("-start_year").first()
        initial = {
            "start_year": latest.start_year + 1 if latest else timezone.localdate().year,
            "copy": list(services.copy_choices()),
        }
        form = CreateYearForm(
            request.POST or None, initial=initial, copy_choices=services.copy_choices() if source else {}, source=source
        )
        if request.method == "POST" and form.is_valid():
            try:
                year = services.create_year(request.user, form.cleaned_data["start_year"], form.cleaned_data["copy"])
            except ActionNotAllowed as exc:
                form.add_error(None, exc.reason)
            else:
                messages.success(request, f"Academic year {year.name} created as a Draft.")
                return redirect("years:detail", year.pk)
    years = _visible_years(request.user).prefetch_related("semesters")
    return render(request, "years/list.html", {"years": years, "form": form, "may_manage": may_manage})


def _linked(problems, semesters):
    """Problems as {"text", "url", "lead", "link", "rest"}: in "Review N results not released …" the words
    "Review N results" link to Release Results for that review, so no separate link repeats on every line."""
    releases = {}
    for semester in semesters:
        for review in semester.reviews.all():
            url = f"{reverse('results:release')}?review={review.pk}&year=all"
            releases[f"{review} results not released"] = ("", f"{review} results", url)
            releases[f"{semester.label}: {review} results not released"] = (
                f"{semester.label}: ",
                f"{review} results",
                url,
            )
    out = []
    for text in problems:
        match = next((v for prefix, v in releases.items() if text.startswith(prefix)), None)
        if match is None:
            out.append({"text": text, "url": None})
            continue
        lead, link, url = match
        out.append({"text": text, "url": url, "lead": lead, "link": link, "rest": text[len(lead) + len(link) :]})
    return out


def _fold_releases(items):
    """Several "Review N results not released for …" lines become one item: "Results not released: Review 1
    (198 of 200 Sections) · Review 2 (…)", each review linking to its Release Results page."""
    releases = [i for i in items if i["url"] and not i["lead"] and i["rest"].startswith(" not released for ")]
    if len(releases) < 2:
        return items
    folded = {
        "releases": [
            {
                "link": i["link"].removesuffix(" results"),
                "url": i["url"],
                "where": i["rest"].removeprefix(" not released for ").rstrip("."),
            }
            for i in releases
        ]
    }
    out = [i for i in items if i not in releases]
    out.insert(items.index(releases[0]), folded)
    return out


def _archive_summary(year):
    """Archive card lines: an unfinished semester is one line pointing at its own card, whose
    blockers it would otherwise repeat; the full list still drives the button (BR-272)."""
    problems = services.archive_problems(year)
    out = []
    for sem in year.semesters.all():
        own = [p for p in problems if p.startswith(f"{sem.label}:") or p == f"{sem.label} is not completed."]
        if not own:
            continue
        if sem.status not in (SemesterProject.Status.COMPLETED, SemesterProject.Status.READ_ONLY):
            text = f"{sem.label} is not completed."
            out.append(
                {"text": text, "url": f"#sem-{sem.pk}", "lead": "", "link": sem.label, "rest": " is not completed."}
            )
        else:
            out.extend(_linked(own, [sem]))
    return out


@login_required
def year_detail(request, pk):
    year = _get_year(request.user, pk)
    semesters = []
    for s in year.semesters.all():
        semesters.append(
            {
                "s": s,
                "readiness": services.readiness(s) if s.status == SemesterProject.Status.CONFIGURATION else [],
                "setup": services.readiness(s) if s.status == SemesterProject.Status.ACTIVE else [],  # BR-262
                "completion": _fold_releases(_linked(services.completion_problems(s), [s]))
                if s.status == SemesterProject.Status.ACTIVE
                else [],
                "students": _students_in(s),
                "empty": not (s.milestones.exists() or s.checklist_items.exists() or s.reviews.exists()),
            }
        )
    return render(
        request,
        "years/detail.html",
        {
            "year": year,
            "semesters": semesters,
            "may_activate": can(request.user, "academic_year.activate", year),
            "may_discard": can(request.user, "academic_year.discard", year),
            "may_complete": {x["s"].semester_no: can(request.user, "semester.complete", x["s"]) for x in semesters},
            "may_manage": can(request.user, "academic_year.manage"),
            "may_archive": can(request.user, "academic_year.archive", year),
            "may_unarchive": can(request.user, "academic_year.unarchive", year),
            "archive_problems": _archive_summary(year) if year.status == "ACTIVE" else [],
            "active_year": services.active_year(),
        },
    )


@login_required
@require_POST
def year_action(request, pk):
    """Semester transition and archiving (UC-18, UC-19)."""
    year = _get_year(request.user, pk)
    action = request.POST.get("action")
    try:
        if action == "start_two":
            services.start_semester_two(request.user, year)
            messages.success(
                request,
                "Semester I is complete and read-only. Semester II is active; its Mentors were "
                "carried forward and Batch formation can start.",
            )
        elif action == "complete_two":
            services.complete_semester(request.user, year.semesters.get(semester_no=2))
            messages.success(request, "Semester II is complete.")
        elif action == "archive":
            services.archive_year(request.user, year)
            messages.success(request, f"{year.name} is archived and read-only.")
        elif action == "unarchive":
            services.unarchive_year(request.user, year)
            messages.success(request, f"{year.name} is active again. Its records stay read-only.")
        elif action == "discard":
            name = services.discard_draft(request.user, year)
            messages.success(request, f"Draft {name} discarded.")
            return redirect("years:list")
        elif action == "copy_settings":
            services.copy_semester_settings(
                request.user, year.semesters.get(semester_no=1), year.semesters.get(semester_no=2)
            )
            messages.success(request, "Semester I settings copied to Semester II. Check the dates.")
            return redirect("years:semester", year.semesters.get(semester_no=2).pk, "milestones")
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    return redirect("years:detail", year.pk)


@login_required
@require_POST
def year_activate(request, pk):
    year = _get_year(request.user, pk)
    try:
        services.activate_year(request.user, year)
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        messages.success(request, f"{year.name} and its Semester I are now active.")
    return redirect("years:detail", year.pk)


@login_required
def semester_setup(request):
    """Open the semester being run, otherwise the draft year's Semester I."""
    semester = (
        SemesterProject.objects.filter(academic_year__status="ACTIVE", status="ACTIVE").first()
        or SemesterProject.objects.filter(academic_year__status="ACTIVE", status="CONFIGURATION").first()
    )
    if semester is None and can(request.user, "academic_year.view_draft"):
        semester = SemesterProject.objects.filter(academic_year__status="DRAFT", semester_no=1).first()
    if semester is None:
        messages.info(request, "Create an academic year first.")
        return redirect("years:list")
    return redirect("years:semester", semester.pk, "milestones")


@login_required
def semester_config(request, pk, tab):
    semester = get_object_or_404(SemesterProject.objects.select_related("academic_year"), pk=pk)
    year = _get_year(request.user, semester.academic_year_id)
    if tab not in dict(TABS):
        raise Http404
    may_edit = can(request.user, "semester.configure", semester)
    ctx = {
        "semester": semester,
        "year": year,
        "tabs": TABS,
        "tab": tab,
        "may_edit": may_edit,
        "problems": services.readiness(semester) if semester.status == "CONFIGURATION" else [],
    }
    post = request.POST if request.method == "POST" else None

    try:
        if tab == "milestones":
            ctx["may_edit"] = can(request.user, "semester.configure_milestones", semester)
            initial = [
                {
                    "id": m.pk,
                    "order": m.sequence_no,
                    "name": m.name,
                    "deadline": timezone.localtime(m.default_deadline).date(),
                    "description": m.description,
                    "ranking_weight": m.ranking_weight,
                    # Display only: the date Batches see after "Extend for everyone" (the latest such extension).
                    "extended_to": m.extensions.filter(project__isnull=True)
                    .values_list("new_deadline", flat=True)
                    .first(),
                }
                for m in semester.milestones.all()
            ]
            if not initial and request.GET.get("template"):
                initial = [{"name": n} for n in services.STANDARD_MILESTONES]
            formset = MilestoneFormSet(post, initial=initial, prefix="m")
            if post is not None and formset.is_valid():
                services.save_milestones(request.user, semester, kept_rows(formset))
                messages.success(request, "Milestones saved.")
                return redirect("years:semester", pk, tab)
            ctx["formset"] = formset
            ctx["protected"] = services.protected_milestones(semester)
            r = getattr(semester, "ranking", None)
            ctx["milestones_weighted"] = bool(r and r.milestone_method == "WEIGHTED")

        elif tab == "submission":
            deadline = semester.final_submission_deadline
            form = SubmissionDeadlineForm(
                post, initial={"deadline": timezone.localtime(deadline).date() if deadline else None}
            )
            initial = [
                {"id": i.pk, "item_name": i.item_name, "required": i.required} for i in semester.checklist_items.all()
            ]
            formset = ChecklistFormSet(post, initial=initial, prefix="c")
            if post is not None and form.is_valid() and formset.is_valid():
                services.save_final_submission(
                    request.user, semester, form.cleaned_data["deadline"], kept_rows(formset)
                )
                messages.success(request, "Final submission settings saved.")
                return redirect("years:semester", pk, tab)
            ctx.update(form=form, formset=formset)

        elif tab == "ranking":
            r = getattr(semester, "ranking", None)
            initial = {f: getattr(r, f) for f in RankingForm.base_fields} if r else {}
            form = RankingForm(post, initial=initial)
            if post is not None and form.is_valid():
                d = form.cleaned_data
                services.set_ranking_weights(
                    request.user, semester, d["review_weight"], d["trl_weight"], d["milestone_weight"], **form.options()
                )
                messages.success(request, "Ranking settings saved.")
                return redirect("years:semester", pk, tab)
            ctx["form"] = form
            ctx["ranking_problems"] = services.ranking_problems(semester) if r else []
            ctx["reviews_for_weights"] = list(semester.reviews.all()) if hasattr(semester, "reviews") else []

        else:  # trl — shared by both semesters of the year
            ctx["may_edit"] = can(request.user, "academic_year.manage") and year.status != "ARCHIVED"
            initial = [
                {"description": t.description, "expected_evidence": t.expected_evidence} for t in year.trl_levels.all()
            ]
            formset = TRLFormSet(post, initial=initial, prefix="t")
            if post is not None and formset.is_valid():
                rows = [(f.cleaned_data["description"], f.cleaned_data["expected_evidence"]) for f in formset.forms]
                services.save_trl_levels(request.user, year, rows)
                messages.success(request, "TRL descriptions saved.")
                return redirect("years:semester", pk, tab)
            ctx["formset"] = formset
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
        return redirect("years:semester", pk, tab)

    if post is not None and not ctx["may_edit"]:
        require(request.user, "semester.configure", semester)
    return render(request, "years/semester.html", ctx)
