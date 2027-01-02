import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.academics.services import optional_project_year
from apps.batches import changes as batch_changes
from apps.batches import services as batch_services
from apps.batches.models import BatchChangeRequest, BatchMember
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.reviews.models import ReviewSession, Venue
from apps.saved import controls as saved
from apps.years.models import MilestoneDefinition

from . import (
    deliverables,
    finder,
    overview_documents,
    overview_next,
    problem_page,
    problem_views,
    services,
    similarity_panel,
    workspace,
    workspace_hour,
    workspace_page,
)
from .forms import ExtensionForm, ProfileForm, ProjectHourDatesForm
from .models import PROFILE_FIELDS, MilestoneProgress, ProgressComment, ProgressLog, Project
from .policies import is_assigned_mentor, is_member, is_own_mentor

TABS = [
    ("overview", "Overview"),
    ("problem", "Problem"),
    ("workspace", "Workspace"),
    ("milestones", "Milestones"),
    ("trl", "TRL"),
    ("progress", "Progress"),
    ("discussion", "Discussion"),
]
TAB_PERMISSION = {"progress": "progress.view", "discussion": "discussion.view", "workspace": "workspace.view"}
PROGRESS_MUTATIONS = {
    "add_progress": "progress.create",
    "edit_progress": "progress.edit",
    "correct_attendance": "progress.correct_attendance",
    "withdraw_progress": "progress.withdraw",
}

# Other modules add tabs: key -> {"label", "permission", "after", "view": fn(request, project) -> context
# or HttpResponse}. The tab's template is "<app>/project_tab_<key>.html".
TAB_PROVIDERS = {}

# Short status notes shown under the project title: fn(user, project) -> {"label", "status", "link"} or None.
PROJECT_NOTES = []


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _attendance_fields(roster, data=None):
    selected = set(data.getlist("present")) if data is not None else None
    return [
        {"student": student, "present": present if selected is None else str(student.pk) in selected}
        for student, present in roster
    ]


def _progress_form(choices, members, hour, *, log=None, data=None, admin_edit=False):
    """`hour` is what the Batch's work puts into the form: workspace_hour.fill, or .saved for an entry (`log`)."""
    roster = (
        [(row.student, row.present) for row in log.attendance_rows]
        if log is not None
        else [(student, True) for student in members]
    )
    link_groups = [_progress_link_group(name, label, options, log, data) for name, label, options in choices if options]
    attendance = [] if admin_edit else _attendance_fields(roster, data)
    return {
        "hour": hour,
        "values": hour["values"],
        "attendance": attendance,
        "students": workspace_hour.students(attendance, hour["work"]),
        "link_groups": link_groups,
        "links_open": any(option["checked"] for group in link_groups for option in group["options"]),
        "notify_batch": data is None or data.get("notify_batch", "1") == "1",
    }


def _progress_link_group(name, label, options, log, data):
    if data is not None:
        selected = set(data.getlist(name))
    elif log is not None:
        selected = {str(item.pk) for item in getattr(log, name).all()}
    else:
        selected = set()
    return {
        "name": name,
        "label": label,
        "options": [{**option, "checked": str(option["pk"]) in selected} for option in options],
    }


def _progress_context(request, project, ctx, milestones, bound):
    available_milestones = project.milestones.filter(definition__active=True).select_related("definition")
    available_reviews = services.progress_reviews(project)
    logs = list(
        services.prepare_attendance(
            project.progress_logs.visible()
            .select_related("mentor__user")
            .prefetch_related(
                "comments__author",
                "attendance__student__user",
                Prefetch("milestones", queryset=available_milestones),
                Prefetch("reviews", queryset=available_reviews),
            ),
            project.batch.leader_id,
        )
    )
    action = bound.get("action") if bound is not None else None
    bound_id = _int(bound.get("log")) if bound is not None else None
    editing_id = bound_id if action == "edit_progress" else _int(request.GET.get("edit"))
    editing_comment = _int(request.GET.get("edit_comment")) if ctx["may"]["comment"] else None
    admin = ctx["may"]["admin_progress"]
    editing = None
    for log in logs:
        log.may_edit = can(request.user, "progress.edit", log)
        log.editing_comment = editing_comment is not None and any(
            c.pk == editing_comment and c.author_id == request.user.pk for c in log.comments.all()
        )
        log.show_entry = log.pk == bound_id or log.editing_comment
        if log.may_edit and log.pk == editing_id:
            editing = log
            log.show_entry = True
        if admin:
            corrected = bound if action == "correct_attendance" and bound_id == log.pk else None
            log.correction_open = corrected is not None
            log.correction_fields = _attendance_fields(
                [(row.student, row.present) for row in log.attendance_rows], corrected
            )
            log.withdrawal_open = action == "withdraw_progress" and bound_id == log.pk
            log.admin_reason = bound.get("reason", "") if log.correction_open or log.withdrawal_open else ""
    if can(request.user, "workspace.view", project):
        workspace_hour.handed_in(logs)
    today = timezone.localdate()
    ctx.update(
        logs=logs,
        hour_work=True,
        today=today,
        today_hours=[log for log in logs if timezone.localdate(log.created_at) == today],
        editing_log=editing,
        editing_comment=editing_comment,
    )
    if ctx["may"]["add_progress"] or editing:
        current = ctx["progress"]["current"]
        upcoming, completed = services.progress_review_suggestions(project)
        choices = (
            (
                "milestones",
                "Milestones",
                [
                    {
                        "pk": row.pk,
                        "label": str(row.definition),
                        "suggestion": "Current Milestone" if current and row.pk == current.pk else "",
                    }
                    for row in milestones
                ],
            ),
            (
                "reviews",
                "Reviews",
                [
                    {
                        "pk": review.pk,
                        "label": review.name,
                        "suggestion": "Next scheduled Review"
                        if review.pk == upcoming
                        else "Most recent completed Review"
                        if review.pk == completed
                        else "",
                    }
                    for review in available_reviews
                ],
            ),
        )
        if ctx["may"]["add_progress"]:
            data = bound if action == "add_progress" else None
            hour = workspace_hour.fill(project, request.user, logs[0] if logs else None, data)
            ctx["add_hour_form"] = _progress_form(choices, ctx["members"], hour, data=data)
            ctx["hour_token"] = (data.get("client_token") if data is not None else "") or uuid.uuid4().hex
        if editing:
            data = bound if action == "edit_progress" else None
            editing.project = project
            ctx["edit_hour_form"] = _progress_form(
                choices, ctx["members"], workspace_hour.saved(editing, data), log=editing, data=data, admin_edit=admin
            )
    ctx["add_hour_open"] = action == "add_progress" or not logs


def _advice_context(project, tab, item, params):
    dates = ProjectHourDatesForm(params if "date_from" in params or "date_to" in params else None)
    logs = project.progress_logs.visible().exclude(next_action="").select_related("mentor__user")
    if dates.is_bound and dates.is_valid():
        if dates.cleaned_data["date_from"]:
            logs = logs.filter(created_at__date__gte=dates.cleaned_data["date_from"])
        if dates.cleaned_data["date_to"]:
            logs = logs.filter(created_at__date__lte=dates.cleaned_data["date_to"])
    linked_ids = set(item.project_hours.values_list("pk", flat=True))
    return {
        "item_id": item.pk,
        "tab": tab,
        "dates": dates,
        "entries": [{"log": log, "linked": log.pk in linked_ids} for log in logs],
    }


def _milestones_context(request, project, ctx, rows):
    """The Milestones tab: the strip of every milestone and the one milestone opened.

    A visit opens the current milestone; ?milestone= (or a Project Hour advice link) opens another.
    The Batch and its assigned Mentor also get the checklist; everyone else sees where it stands.
    """
    user = request.user
    deliverables.annotate_rows(rows)
    approved = [r for r in rows if r.is_approved]
    requested = _int(request.GET.get("milestone")) or _int(request.GET.get("advice_for"))
    selected = deliverables.choose_progress(rows, requested)
    ctx.update(rows=rows, selected=selected, latest_approved=approved[-1].pk if approved else None)  # BR-92
    if selected is None:
        return
    if "workspace" in dict(ctx["tabs"]):
        ctx["linked_sections"] = workspace.sections(project).filter(milestone_id=selected.definition_id)
    member, mentor = is_member(user, project), is_assigned_mentor(user, project)
    work = None
    if member or mentor:
        work = deliverables.student_panel(selected, for_member=member, may_edit=ctx["may"]["note"])
        ctx.update(work=work, can_guide=mentor)
    ctx["status"] = deliverables.status_line(selected, work, member=member, current=ctx["progress"]["current"])
    ctx["approve_now"] = ctx["may"]["approve"] and deliverables.approvable_now(selected)


def _milestone_menu(ctx):
    """What the More menu offers for the open milestone: history, guidance, notes and the exceptional actions."""
    selected, work, may = ctx["selected"], ctx.get("work"), ctx["may"]
    menu = []
    if work and work["history"]:
        menu.append("history")
    if ctx.get("can_guide") and may["approve"]:
        menu.append("guidance")
    if may["note"] and selected.is_current:
        menu.append("note")
    if ctx.get("may_see_advice"):
        menu.append("advice")
    if may["extend"] and not selected.is_approved:
        menu.append("extend")
    if may["approve"] and work and work["can_exception"] and not ctx["approve_now"]:
        menu.append("exception")
    if may["approve"] and selected.pk == ctx["latest_approved"]:
        menu.append("revoke")
    return menu


PROJECTS_PER_PAGE = 50


@login_required
def project_list(request):
    """Projects by Academic Year → Semester → Year → Branch → Section, with search (UC-22)."""
    if roles.current_role(request) == roles.PRINCIPAL:
        from apps.dashboard.chairman_views import principals_projects

        return principals_projects(request)
    if roles.is_viewer(request.user):
        raise ActionNotAllowed("Your role does not allow this action.")
    if request.user.has_role(roles.STUDENT) and not request.user.has_role(roles.MENTOR):
        return redirect("projects:mine")
    ctx = finder.context(request.user, request.GET)
    projects = list(finder.find(request.user, ctx))
    if roles.current_role(request) == roles.REVIEWER:  # "Assigned Batches": the ones this Reviewer reviews
        from apps.reviews.models import ReviewerAssignment

        reviewed = set(
            ReviewerAssignment.objects.filter(reviewer__user=request.user).values_list("batch_id", flat=True)
        )
        for p in projects:
            p.mine = p.batch_id in reviewed
    else:
        for p in projects:
            p.mine = is_own_mentor(request.user, p)

    show = request.GET.get("show", "")
    mine_only = False
    if show != "section" and not finder.sees_everything(request.user) and not ctx.filters.get("q"):
        mine = [p for p in projects if p.mine]
        if mine:
            projects, mine_only = mine, True
    # One page at a time, with every project's milestones summarised in a few queries.
    page = Paginator(projects, PROJECTS_PER_PAGE).get_page(request.GET.get("page"))
    summaries = services.progress_summaries(page.object_list)
    for p in page.object_list:
        p.progress = summaries.get(p.pk)
    query = request.GET.copy()
    query.pop("show", None)
    paging = request.GET.copy()
    paging.pop("page", None)
    return render(
        request,
        "projects/list.html",
        {
            "projects": page.object_list,
            "page": page,
            "total": len(projects),
            "querystring": paging.urlencode(),
            "show": show,
            "mine_only": mine_only,
            # Status lists exceptions only: the column appears when a project on this page is not Active.
            "show_status": any(p.status != "ACTIVE" for p in page.object_list),
            # A search looks past the viewer's own Batches; the page says so (UC-22).
            "search_widened": bool(ctx.filters.get("q")) and not finder.sees_everything(request.user),
            "ctx": ctx,
            "saved": saved.states(request.user, page.object_list),
            "archived": ctx.year is not None and ctx.year.status == "ARCHIVED",
            "query": query.urlencode(),
        },
    )


@login_required
def my_project(request):
    if roles.is_viewer(request.user):
        raise ActionNotAllowed("Your role does not allow this action.")
    member = (
        BatchMember.objects.filter(
            enrollment__student__user=request.user,
            batch__offering__semester__academic_year__status="ACTIVE",
            batch__offering__semester__status="ACTIVE",
        )
        .select_related("batch__project")
        .order_by("-batch__offering__semester__semester_no")
        .first()
    )
    if member is None:
        year = optional_project_year(request.user)
        return render(
            request,
            "projects/none.html",
            {"project_optional": year is not None, "student_year": year},
        )
    return redirect("projects:detail", member.batch.project.pk)


@login_required
def project_detail(request, pk):
    from apps.dashboard.chairman_views import principals_project
    from apps.submissions.services import opens_after

    if roles.current_role(request) == roles.PRINCIPAL and request.method != "POST":  # one page in place of the tabs
        return principals_project(request, pk)
    project = get_object_or_404(
        Project.objects.select_related(
            "domain",
            "batch__offering__semester__academic_year",
            "batch__offering__year",
            "batch__offering__branch",
            "batch__offering__section",
            "batch__mentor_assignment__faculty__user",
            "batch__leader__user",
        ),
        pk=pk,
    )
    require(request.user, "project.view", project)
    user = request.user
    all_tabs = list(TABS)
    for key, provider in TAB_PROVIDERS.items():
        after = [k for k, _ in all_tabs].index(provider["after"]) + 1
        all_tabs.insert(after, (key, provider["label"]))
    permission = {**TAB_PERMISSION, **{k: p["permission"] for k, p in TAB_PROVIDERS.items()}}
    tabs = [(k, label) for k, label in all_tabs if k not in permission or can(user, permission[k], project)]
    keys = dict(tabs)
    # Released marks sit on the Reviews tab, under the reviews; old ?tab=results links land there.
    merged = {"results": "reviews"} if "results" in keys and "reviews" in keys else {}
    final_opens_after = opens_after(project) if "final" in keys else None
    if final_opens_after is not None and not (
        project.is_closed
        or is_own_mentor(user, project)
        or finder.sees_everything(user)
        or roles.is_viewer(user)  # sees every tab the Head sees
    ):
        merged["final"] = "milestones"
    tabs = [(k, label) for k, label in tabs if k not in merged]
    tab = request.GET.get("tab", "overview")
    tab = merged.get(tab, tab)
    if tab not in dict(tabs):
        tab = "overview"

    if request.method == "POST" and roles.is_viewer(user):  # no form is shown, and none is taken
        messages.error(request, "Read-only access.")
        return redirect(f"{request.path}?tab={tab}")
    if tab == "workspace":
        workspace_ctx = workspace_page.page(request, project)
        if hasattr(workspace_ctx, "status_code"):
            return workspace_ctx
        provider_ctx = None
    elif tab in TAB_PROVIDERS:
        provider = TAB_PROVIDERS[tab]
        result = provider["view"](request, project)
        if hasattr(result, "status_code"):
            return result
        provider_ctx = result
    else:
        provider_ctx = None

    bound_profile_form = None
    bound_progress = None
    bound_problem = None
    if request.method == "POST" and tab != "workspace":
        action = request.POST.get("action")
        submitted_log = None
        opened = ""  # the milestone to open again after the redirect; approvals move on to the current one
        try:
            if action in problem_views.HANDLED:
                opened, bound_problem = problem_views.handle(request, project, action)
                opened = opened or ""
                tab, provider_ctx = "problem", None
            elif action == "profile":
                require(user, "project.edit_profile", project)
                form = ProfileForm(request.POST, project=project)
                if form.is_valid():
                    services.update_profile(user, project, form.cleaned_data)
                    messages.success(request, "Project profile saved.")
                else:
                    bound_profile_form = form
                    tab, provider_ctx = "problem", None  # the errors show on the Problem tab, whatever tab posted
            elif action == "approve_up_to":
                progress = get_object_or_404(MilestoneProgress, pk=request.POST.get("progress"), project=project)
                current = services.progress_summary(project)["current"]
                if current is not None and current.pk == progress.pk:  # one milestone: the single approval
                    services.approve_milestone(user, progress)
                    messages.success(request, f"M{progress.definition.sequence_no} approved.")
                else:
                    first = current.definition.sequence_no if current else progress.definition.sequence_no
                    result = services.approve_milestones_up_to(user, project, progress)
                    last = result.last_sequence or progress.definition.sequence_no
                    if result:
                        text = f"M{first} approved." if result.count == 1 else f"M{first}–M{last} approved."
                        if result.blocker:
                            text = f"{text} {result.blocker}"
                        messages.success(request, text)
            elif action in ("approve_milestone", "revoke_milestone", "note", "extend"):
                progress = get_object_or_404(MilestoneProgress, pk=request.POST.get("progress"), project=project)
                if action == "approve_milestone":
                    services.approve_milestone(
                        user, progress, exception_reason=request.POST.get("exception_reason", "")
                    )
                    messages.success(request, f"M{progress.definition.sequence_no} approved.")
                elif action == "revoke_milestone":
                    services.revoke_milestone(user, progress, request.POST.get("reason", ""))
                    messages.success(request, f"M{progress.definition.sequence_no} returned to Pending.")
                elif action == "note":
                    services.save_note(user, progress, request.POST.get("note", ""))
                    messages.success(request, "Note saved.")
                else:
                    opened = f"&milestone={progress.pk}"
                    form = ExtensionForm(request.POST)
                    if form.is_valid():
                        services.extend_deadline(user, progress.definition, form.cleaned_data["new_deadline"], project)
                        messages.success(
                            request, f"M{progress.definition.sequence_no} deadline extended for this Batch."
                        )
            elif action == "trl":
                services.set_trl(user, project, int(request.POST.get("level", 0)))
                messages.success(request, f"TRL set to {project.current_trl}.")
            elif action == "add_progress":
                log = services.add_progress(user, project, request.POST)
                messages.success(request, "Progress entry added.")
                return redirect(log.get_absolute_url())
            elif action in ("edit_progress", "correct_attendance", "withdraw_progress"):
                submitted_log = get_object_or_404(
                    ProgressLog.objects.visible(), pk=request.POST.get("log"), project=project
                )
                if action == "edit_progress":
                    services.edit_progress(user, submitted_log, request.POST)
                    messages.success(request, "Progress entry saved.")
                elif action == "correct_attendance":
                    services.correct_progress_attendance(user, submitted_log, request.POST)
                    messages.success(request, "Attendance corrected.")
                else:
                    services.withdraw_progress(user, submitted_log, request.POST.get("reason", ""))
                    messages.success(request, "Project Hour withdrawn.")
                    return redirect(services.url(project, "progress"))
                return redirect(submitted_log.get_absolute_url())
            elif action == "comment":
                log = get_object_or_404(ProgressLog.objects.visible(), pk=request.POST.get("log"), project=project)
                services.add_comment(user, log, request.POST.get("text", ""))
                return redirect(log.get_absolute_url())
            elif action in ("edit_comment", "delete_comment"):
                comment = get_object_or_404(
                    ProgressComment,
                    pk=request.POST.get("comment"),
                    log__project=project,
                    log__withdrawn_at__isnull=True,
                )
                if action == "edit_comment":
                    services.edit_comment(user, comment, request.POST.get("text", ""))
                else:
                    services.delete_comment(user, comment)
                return redirect(comment.log.get_absolute_url())
            elif action == "venue":
                chosen = request.POST.get("venue", "").strip()
                venue = Venue.objects.filter(pk=_int(chosen)).first() if chosen else None
                if "venue" not in request.POST or (chosen and venue is None):
                    raise ActionNotAllowed("Choose an active venue.")
                if request.POST.get("scope") == "section":
                    batch_services.set_section_venue(user, project.batch, venue)
                    messages.success(request, "Venue saved for all batches in this section.")
                else:
                    batch_services.set_venue(user, project.batch, venue)
                    messages.success(request, "Venue saved.")
            elif action == "post":
                services.post_message(user, project, request.POST.get("text", ""))
        except (ActionNotAllowed, ValueError) as exc:
            messages.error(request, getattr(exc, "reason", "Enter a valid value."))
            if action in PROGRESS_MUTATIONS and can(user, PROGRESS_MUTATIONS[action], submitted_log or project):
                bound_progress = request.POST
                tab, provider_ctx = "progress", None
        if bound_profile_form is None and bound_progress is None and bound_problem is None:
            return redirect(f"{request.path}?tab={tab}{opened}")

    may_set_venue = can(user, "batch.set_venue", project.batch)
    roster = list(project.batch.members.select_related("enrollment__student__user"))
    for row in roster:
        row.enrollment.student.batch_enrollment = row.enrollment
    members = sorted(  # Batch Leader first, then by Roll Number
        (row.enrollment.student for row in roster),
        key=lambda s: (s.pk != project.batch.leader_id, s.roll_number),
    )
    roster_actions = batch_changes.roster_controls(user, project.batch, [row.enrollment for row in roster])
    incoming = project.batch.offering.change_requests.filter(
        destination=project.batch,
        kind=BatchChangeRequest.Kind.TRANSFER,
        status=BatchChangeRequest.Status.PENDING,
    ).select_related(
        "offering",
        "enrollment__student__user",
        "outgoing__faculty__user",
        "incoming__faculty__user",
        "destination",
    )
    incoming_moves = [(change, True) for change in incoming if can(user, "batch.decide_change", change)]
    milestones = services.milestone_rows(project)
    ctx = {
        "notes": [n for n in (note(user, project) for note in PROJECT_NOTES) if n],
        "project": project,
        "tab": tab,
        "tabs": tabs,
        "members": members,
        "members_have_contacts": any(s.user.phone or s.user.email for s in members),
        "progress": services.summarize_progress(milestones),
        "trl_levels": project.semester.academic_year.trl_levels.all(),
        "may": {
            "define": can(user, "project.define", project),
            "propose": can(user, "project.propose", project),
            "edit_profile": can(user, "project.edit_profile", project),
            "review": can(user, "project.review_proposal", project),
            "approve": can(user, "milestone.approve", project),
            "note": can(user, "milestone.note", project),
            "extend": can(user, "milestone.extend", project),
            "trl": can(user, "trl.update", project),
            "add_progress": can(user, "progress.create", project),
            "admin_progress": can(user, "progress.withdraw", project),
            "comment": can(user, "progress.comment", project),
            "post": can(user, "discussion.post", project),
        },
        "may_set_venue": may_set_venue,
        "may_set_section_venue": (
            tab == "overview"
            and can(user, "batch.set_section_venue", project.batch.offering)
            and (not may_set_venue or project.batch.offering.batches.count() > 1)
        ),
        "may_set_leader": roster_actions["may_set_leader"],
        "move_destinations": roster_actions["destinations"],
        "move_needs_reason": roster_actions["needs_reason"],
        "leader_replacements": roster_actions["replacements"],
        "may_admin_correct": can(user, "batch.correct", project.batch),
        "incoming_moves": incoming_moves,
        "venues": Venue.objects.filter(Q(active=True) | Q(pk=project.batch.venue_id)).order_by("name"),
    }
    if tab == "overview":
        if is_member(user, project) and not (user.has_role(roles.HEAD) or user.has_role(roles.ADMIN)):
            from apps.evaluations.seats import student_next_session

            ctx["next_session"] = student_next_session(project, user)
        else:
            ctx["next_session"] = (
                ReviewSession.objects.filter(
                    batches=project.batch,
                    review__publications__offering=project.batch.offering,
                    status=ReviewSession.Status.SCHEDULED,
                    date__gte=timezone.localdate(),
                )
                .exclude(  # results already out for that review: nothing left to attend
                    review__releases__offering=project.batch.offering
                )
                .select_related("review", "venue")
                .order_by("date", "start_time")
                .first()
            )
        ctx["show_latest_log"] = "progress" in dict(tabs)
        if ctx["show_latest_log"]:
            ctx.update(services.latest_project_hour(project))
        ctx["next_step"] = overview_next.step(user, project)
        ctx["brief"] = problem_page.brief(project)
        ctx["has_profile"] = any(getattr(project, f) for f in PROFILE_FIELDS if f != "keywords")
        ctx["technologies"] = [name.strip() for name in project.technologies.split(",") if name.strip()]
        ctx["documents"] = overview_documents.groups(user, project)
    if tab == "workspace":
        ctx.update(workspace_ctx)
        section = ctx["section"]
        if section and section.milestone_id:
            ctx["linked_progress"] = next(
                (row for row in milestones if row.definition_id == section.milestone_id), None
            )
    if tab == "problem":
        ctx["profile_form"] = (
            bound_profile_form
            if bound_profile_form is not None
            else ProfileForm(
                initial={
                    **{f: getattr(project, f) for f in PROFILE_FIELDS if f != "domain"},
                    "domain": project.domain_id,
                },
                project=project,
            )
        )
        ctx["profile_has_details"] = any(getattr(project, f) for f in PROFILE_FIELDS)
        ctx["pd"] = problem_page.context(request, project, bound=bound_problem)
        ctx["similar"] = similarity_panel.for_page(request, project, ctx["pd"])
    if tab == "milestones":
        _milestones_context(request, project, ctx, milestones)
    own_mentor = project.batch.mentor_assignment.faculty.user_id == user.pk
    if own_mentor or user.has_role(roles.HEAD) or user.has_role(roles.ADMIN):
        ctx["prev_project"], ctx["next_project"], choices = services.batch_navigation(user, project)
        if own_mentor and roles.current_role(request) == roles.MENTOR and len(choices) > 1:
            ctx["batch_choices"] = choices
    if roles.current_role(request) in roles.VIEWERS:  # back to the Section page, with this Batch open
        batch = project.batch
        section = reverse("dashboard:hod_section", args=[batch.offering_id])
        ctx["hod_back"] = {"url": f"{section}?batch={batch.pk}#batch-{batch.pk}", "label": str(batch.offering)}
    if tab == "progress":
        counts = services.attendance_counts(project, members)
        for student in members:
            student.project_hour_attendance = counts.get(student.pk)
        ctx["has_attendance_totals"] = bool(counts)
        _progress_context(request, project, ctx, milestones, bound_progress)
    if tab == "discussion":
        ctx["posts"] = project.discussion.select_related("author")
    ctx["final_opens_after"] = final_opens_after
    if provider_ctx is not None:
        ctx.update(provider_ctx)
        ctx["provider_template"] = TAB_PROVIDERS[tab]["template"]
    if tab == "reviews" and "results" in merged and request.method == "GET":
        ctx.update(TAB_PROVIDERS["results"]["view"](request, project))
        ctx["results_template"] = TAB_PROVIDERS["results"]["template"]
    if tab in ("milestones", "reviews") and "progress" in keys:
        ctx["may_see_advice"] = True
        advice_for = _int(request.GET.get("advice_for"))
        items = milestones if tab == "milestones" else [row["review"] for row in ctx.get("reviews", [])]
        item = next((item for item in items if item.pk == advice_for), None)
        if item is not None:
            ctx["hour_advice"] = _advice_context(project, tab, item, request.GET)
    if ctx.get("selected") is not None:
        ctx["milestone_menu"] = _milestone_menu(ctx)
    # The summary card does not name the viewer as Mentor of their own Batch.
    ctx["viewer_is_mentor"] = own_mentor
    ctx["saved_state"] = saved.states(user, [project])[project.pk]
    return render(request, "projects/detail.html", ctx)


@login_required
def global_extension(request, pk):
    """Head extends one milestone's deadline for every Batch in the semester (BR-97)."""
    definition = get_object_or_404(MilestoneDefinition.objects.select_related("semester__academic_year"), pk=pk)
    require(request.user, "milestone.extend", definition)
    form = ExtensionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.extend_deadline(request.user, definition, form.cleaned_data["new_deadline"])
        messages.success(request, f"M{definition.sequence_no} deadline extended for every Batch.")
        return redirect("years:semester", definition.semester_id, "milestones")
    return render(request, "projects/extend.html", {"definition": definition, "form": form})
