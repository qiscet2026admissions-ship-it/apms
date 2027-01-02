from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.formats import date_format
from django.views.decorators.http import require_POST

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.submissions.services import has_final_uploads

from . import closure, services
from .access import visible_semesters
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

TABS = [
    ("milestones", "Milestones"),
    ("workspace", "Workspace"),
    ("submission", "Final Submission"),
    ("ranking", "Ranking"),
    ("trl", "TRL"),
]


def _visible_years(user):
    if roles.is_viewer(user):
        raise ActionNotAllowed("Your role does not allow this action.")
    years = AcademicYear.objects.all()
    if not can(user, "academic_year.view_draft"):
        semesters = visible_semesters(
            user, SemesterProject.objects.exclude(academic_year__status=AcademicYear.Status.DRAFT)
        )
        years = years.filter(pk__in=semesters.values("academic_year_id"))
    return years


def _get_year(user, pk):
    return get_object_or_404(_visible_years(user), pk=pk)


@login_required
def year_list(request):
    may_manage = can(request.user, "academic_year.manage")
    years = _visible_years(request.user).prefetch_related("semesters")
    form = None
    if may_manage and (request.method == "POST" or not years.filter(status=AcademicYear.Status.DRAFT).exists()):
        source = services.previous_year()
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
    return render(request, "years/list.html", {"years": years, "form": form})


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


@login_required
def year_detail(request, pk):
    year = _get_year(request.user, pk)
    semesters = []
    for s in visible_semesters(request.user, year.semesters.all()):
        semesters.append(
            {
                "s": s,
                "readiness": services.year_activation_problems(s)
                if s.status == SemesterProject.Status.CONFIGURATION
                else [],
                "setup": services.readiness(s) if s.status == SemesterProject.Status.ACTIVE else [],  # BR-262
                "completion": _fold_releases(_linked(services.completion_problems(s), [s]))
                if s.status == SemesterProject.Status.ACTIVE
                else [],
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
            "may_start_two": can(request.user, "semester.start_two", year),
            "may_manage": can(request.user, "academic_year.manage"),
            "may_archive": can(request.user, "academic_year.archive", year),
            "may_unarchive": can(request.user, "academic_year.unarchive", year),
            "archive_problems": services.archive_problems(year) if year.status == "ACTIVE" else [],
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
                "Semester II is active. Its Mentors were carried forward and Batch formation can start.",
            )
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
def semester_closure(request, pk):
    require(request.user, "academic_year.manage")
    semester = get_object_or_404(SemesterProject.objects.select_related("academic_year"), pk=pk)
    if request.method == "POST":
        try:
            if request.POST.get("confirm") != "yes":
                raise ActionNotAllowed("Confirm permanent closure.")
            services.complete_semester(
                request.user, semester, confirmed_warnings=request.POST.get("confirm_warnings") == "yes"
            )
            messages.success(request, f"{semester.label} is closed.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect("years:closure", pk)
    return render(
        request,
        "years/closure.html",
        {
            "semester": semester,
            "may_close": can(request.user, "semester.complete", semester),
            **closure.dashboard(semester, request.GET),
        },
    )


@login_required
@require_POST
def year_activate(request, pk):
    year = _get_year(request.user, pk)
    semester_no = {"1": 1, "2": 2}.get(request.POST.get("semester_no", "1"))
    try:
        services.activate_year(request.user, year, semester_no=semester_no)
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        semester = year.semesters.get(semester_no=semester_no)
        messages.success(request, f"{year.name} and its {semester.label} are now active.")
    return redirect("years:detail", year.pk)


@login_required
def semester_setup(request):
    """Open the semester being run, otherwise the draft year's Semester I."""
    if roles.is_viewer(request.user):
        raise ActionNotAllowed("Your role does not allow this action.")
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


def _clock_inputs(post):
    posted_start = post.get("milestone_clock_start", "").strip()
    posted_lead = post.get("milestone_lead_days", "").strip()
    try:
        start = parse_date(posted_start) if posted_start else None
    except ValueError:
        start = None
    if posted_start and start is None:
        raise ActionNotAllowed("Enter a valid semester start date.")
    try:
        lead = int(posted_lead) if posted_lead else None
    except ValueError:
        raise ActionNotAllowed("Enter a whole number for the M1 lead time.") from None
    return start, lead


def _milestones_saved_message(semester, previous_dates):
    old_clock = (semester.milestone_clock_start, semester.milestone_lead_days)
    semester.refresh_from_db(fields=["milestone_clock_start", "milestone_lead_days"])
    start, lead = semester.milestone_clock_start, semester.milestone_lead_days
    if (start, lead) == old_clock or start is None:
        return "Milestones saved."

    dates = [(m.pk, m.sequence_no, timezone.localdate(m.default_deadline)) for m in semester.milestones.all()]
    if not any(previous_dates.get(pk) != due for pk, _, due in dates):
        return "Milestones saved."
    dues = ", ".join(f"M{number} due {date_format(due, 'j M Y')}" for _, number, due in dates)
    return f"Semester start {date_format(start, 'j M Y')} saved with an M1 lead of {lead} days. {dues}."


@login_required
def semester_config(request, pk, tab):
    semester = get_object_or_404(SemesterProject.objects.select_related("academic_year"), pk=pk)
    year = _get_year(request.user, semester.academic_year_id)
    if semester.is_closed and not can(request.user, "academic_year.manage"):
        raise Http404
    if tab not in dict(TABS):
        raise Http404
    may_edit = can(request.user, "semester.configure", semester)
    ctx = {
        "semester": semester,
        "year": year,
        "tabs": TABS,
        "tab": tab,
        "may_edit": may_edit,
        "problems": services.year_activation_problems(semester) if semester.status == "CONFIGURATION" else [],
    }
    post = request.POST if request.method == "POST" else None

    try:
        if tab == "workspace":
            from apps.projects import workspace_page

            result = workspace_page.setup(request, semester)
            if hasattr(result, "status_code"):
                return result
            ctx.update(result)
        elif tab == "milestones":
            ctx["may_edit"] = can(request.user, "semester.configure_milestones", semester)
            stored_clock = {
                "milestone_clock_start": (
                    semester.milestone_clock_start.isoformat() if semester.milestone_clock_start is not None else ""
                ),
                "milestone_lead_days": semester.milestone_lead_days,
            }
            ctx["stored_clock"] = stored_clock
            ctx["clock_fields"] = (
                stored_clock if post is None else {name: post.get(name, value) for name, value in stored_clock.items()}
            )
            milestones = list(semester.milestones.all())
            checklists = _checklist_summaries(milestones)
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
                    # Display only: what the milestone's deliverable checklist asks for.
                    "checklist": checklists.get(m.pk),
                }
                for m in milestones
            ]
            if not initial and request.GET.get("template"):
                initial = [{"name": n} for n in services.STANDARD_MILESTONES]
            formset = MilestoneFormSet(post, initial=initial, prefix="m")
            if post is not None and formset.is_valid():
                require(request.user, "semester.configure_milestones", semester)
                start, lead = _clock_inputs(post)
                services.save_milestones(request.user, semester, kept_rows(formset), start=start, lead=lead)
                previous_dates = {m.pk: timezone.localdate(m.default_deadline) for m in milestones}
                messages.success(request, _milestones_saved_message(semester, previous_dates))
                return redirect("years:semester", pk, tab)
            ctx["formset"] = formset
            ctx["protected"] = services.protected_milestones(semester)
            ctx["fixed_schedule"] = semester.milestone_clock_start is not None and any(
                m.active and m.offset_days is None for m in milestones
            )
            if semester.milestone_clock_start is not None:
                now = timezone.now()
                ctx["past_milestones"] = [m.sequence_no for m in milestones if m.active and m.default_deadline < now]
            r = getattr(semester, "ranking", None)
            ctx["milestones_weighted"] = bool(r and r.milestone_method == "WEIGHTED")

        elif tab == "submission":
            deadline = semester.final_submission_deadline
            form = SubmissionDeadlineForm(
                post,
                initial={
                    "deadline": timezone.localtime(deadline).date() if deadline else None,
                    "no_reviews_planned": semester.no_reviews_planned,
                },
            )
            plan_locked = has_final_uploads(semester)
            form.fields["no_reviews_planned"].disabled = plan_locked
            form.fields["deadline"].required = semester.offerings.filter(batches__isnull=False).exists()
            initial = [
                {"id": i.pk, "item_name": i.item_name, "required": i.required} for i in semester.checklist_items.all()
            ]
            formset = ChecklistFormSet(post, initial=initial, prefix="c")
            if post is not None and form.is_valid() and formset.is_valid():
                services.save_final_submission(
                    request.user,
                    semester,
                    form.cleaned_data["deadline"],
                    kept_rows(formset),
                    no_reviews_planned=form.cleaned_data["no_reviews_planned"],
                )
                messages.success(request, "Final submission settings saved.")
                return redirect("years:semester", pk, tab)
            ctx.update(form=form, formset=formset, plan_locked=plan_locked)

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
            ctx["may_edit"] = may_edit
            initial = [
                {"description": t.description, "expected_evidence": t.expected_evidence} for t in year.trl_levels.all()
            ]
            formset = TRLFormSet(post, initial=initial, prefix="t")
            if post is not None and ctx["may_edit"] and formset.is_valid():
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


def _checklist_summaries(milestones):
    """{definition pk: {"items", "required", "locked"}} for the milestone rows, in one query."""
    from django.db.models import Count, Q

    from .models import DeliverableRequirement

    counts = (
        DeliverableRequirement.objects.filter(definition__in=milestones)
        .values("definition_id")
        .annotate(items=Count("id"), required=Count("id", filter=Q(required=True)))
    )
    locked = {m.pk for m in milestones if m.requirements_locked}
    return {
        row["definition_id"]: {
            "items": row["items"],
            "required": row["required"],
            "locked": row["definition_id"] in locked,
        }
        for row in counts
    }


@login_required
def milestone_deliverables(request, pk, definition_id):
    """Head checklist for one milestone. A locked checklist accepts instruction clarifications only."""
    from apps.projects.deliverables import affected_batches, save_requirements

    semester = get_object_or_404(SemesterProject.objects.select_related("academic_year"), pk=pk)
    _get_year(request.user, semester.academic_year_id)
    definition = get_object_or_404(semester.milestones, pk=definition_id)
    may_edit = can(request.user, "semester.configure_milestones", semester)
    if request.method == "POST":
        try:
            rows = _requirement_rows(request)
            warn = request.POST.get("warn_mb", "").strip()
            save_requirements(
                request.user,
                definition,
                rows,
                max_bytes=int(request.POST.get("max_mb") or "20") * 1024 * 1024,
                warn_bytes=int(warn) * 1024 * 1024 if warn else None,
                allow_empty=request.POST.get("confirm_empty") == "1",
            )
        except (ActionNotAllowed, ValueError) as exc:
            messages.error(request, getattr(exc, "reason", "Enter a valid size."))
        else:
            messages.success(request, f"M{definition.sequence_no} deliverables saved.")
            return redirect("years:deliverables", semester.pk, definition.pk)
    pending, approved = affected_batches(definition)
    items = list(definition.requirements.order_by("sequence_no"))
    for item in items:
        item.max_mb = item.max_bytes // (1024 * 1024) if item.max_bytes else ""
    spare = 0 if definition.requirements_locked or not may_edit else 1
    siblings = list(semester.milestones.filter(active=True).order_by("sequence_no"))
    place = next((i for i, m in enumerate(siblings) if m.pk == definition.pk), None)
    return render(
        request,
        "years/deliverables.html",
        {
            "semester": semester,
            "definition": definition,
            "previous_definition": siblings[place - 1] if place else None,
            "next_definition": siblings[place + 1] if place is not None and place + 1 < len(siblings) else None,
            "required_count": sum(1 for item in items if item.required),
            "items": items,
            "blank_rows": range(len(items), len(items) + spare),
            "row_count": len(items) + spare,
            "may_edit": may_edit,
            "pending_batches": pending,
            "approved_batches": approved,
            "max_mb": max(1, semester.deliverable_max_bytes // (1024 * 1024)),
            "warn_mb": (semester.storage_warn_bytes // (1024 * 1024)) if semester.storage_warn_bytes else "",
        },
    )


def _requirement_rows(request):
    count = int(request.POST.get("rows") or 0)
    rows = []
    for index in range(count):
        prefix = f"r{index}-"
        if request.POST.get(prefix + "remove") == "1":
            continue
        name = request.POST.get(prefix + "name", "")
        if not name.strip() and not request.POST.get(prefix + "id"):
            continue
        own = request.POST.get(prefix + "max_mb", "").strip()
        rows.append(
            {
                "id": int(request.POST[prefix + "id"]) if request.POST.get(prefix + "id") else None,
                "name": name,
                "instructions": request.POST.get(prefix + "instructions", ""),
                "kind": request.POST.get(prefix + "kind") or "EITHER",
                "formats": request.POST.get(prefix + "formats", ""),
                "max_bytes": int(own) * 1024 * 1024 if own else None,
                "required": request.POST.get(prefix + "required") == "1",
                "template": request.FILES.get(prefix + "template"),
                "clear_template": request.POST.get(prefix + "clear") == "1",
            }
        )
    return rows
