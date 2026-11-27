from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.batches import services as batch_services
from apps.batches.models import BatchMember
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.reviews.models import ReviewSession, Venue
from apps.years.models import MilestoneDefinition

from . import finder, services
from .forms import DefinitionForm, ExtensionForm, ProfileForm, ProposalForm
from .models import PROFILE_FIELDS, DefinitionChange, MilestoneProgress, ProgressComment, ProgressLog, Project
from .policies import is_own_mentor

TABS = [
    ("overview", "Overview"),
    ("problem", "Problem"),
    ("milestones", "Milestones"),
    ("trl", "TRL"),
    ("progress", "Progress"),
    ("discussion", "Discussion"),
]
TAB_PERMISSION = {"progress": "progress.view", "discussion": "discussion.view"}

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


PROJECTS_PER_PAGE = 50


@login_required
def project_list(request):
    """Projects by Academic Year → Semester → Year → Branch → Section, with search (UC-22)."""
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
            "archived": ctx.year is not None and ctx.year.status == "ARCHIVED",
            "query": query.urlencode(),
        },
    )


@login_required
def my_project(request):
    member = (
        BatchMember.objects.filter(
            enrollment__student__user=request.user, batch__offering__semester__academic_year__status="ACTIVE"
        )
        .select_related("batch__project")
        .order_by("-batch__offering__semester__semester_no")
        .first()
    )
    if member is None:
        return render(request, "projects/none.html")
    return redirect("projects:detail", member.batch.project.pk)


@login_required
def project_detail(request, pk):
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
    # Final Submission is a tab only once it opens; until then the Milestones tab states when it opens.
    final_opens_after = _final_opens_after(project) if "final" in keys else None
    if final_opens_after is not None:
        merged["final"] = "milestones"
    tabs = [(k, label) for k, label in tabs if k not in merged]
    tab = request.GET.get("tab", "overview")
    tab = merged.get(tab, tab)
    if tab not in dict(tabs):
        tab = "overview"

    if tab in TAB_PROVIDERS:
        provider = TAB_PROVIDERS[tab]
        result = provider["view"](request, project)
        if hasattr(result, "status_code"):
            return result
        provider_ctx = result
    else:
        provider_ctx = None

    bound_profile_form = None
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "define":
                form = DefinitionForm(request.POST)
                if form.is_valid():
                    services.define(user, project, form.cleaned_data)
                    messages.success(request, "Problem definition saved.")
                else:
                    messages.error(request, "Fill in the title, description and objectives.")
            elif action == "profile":
                require(user, "project.edit_profile", project)
                form = ProfileForm(request.POST, project=project)
                if form.is_valid():
                    services.update_profile(user, project, form.cleaned_data)
                    messages.success(request, "Project profile saved.")
                else:
                    bound_profile_form = form
                    tab, provider_ctx = "problem", None  # the errors show on the Problem tab, whatever tab posted
            elif action == "propose":
                form = ProposalForm(request.POST)
                if form.is_valid():
                    services.propose(
                        user, project, form.cleaned_data["field_name"], form.cleaned_data["proposed_value"]
                    )
                    messages.success(request, "Proposal sent to your Mentor.")
            elif action == "propose_problem":
                form = DefinitionForm(request.POST)
                if form.is_valid():
                    services.propose_problem(user, project, form.cleaned_data)
                    messages.success(request, "Proposal sent to your Mentor.")
                else:
                    messages.error(request, "Fill in the title, description and objectives.")
            elif action in ("approve_all_proposals", "reject_all_proposals"):
                approve = action == "approve_all_proposals"
                if services.decide_all(user, project, approve):
                    messages.success(request, "Proposals approved." if approve else "Proposals rejected.")
            elif action in ("approve_proposal", "reject_proposal"):
                change = get_object_or_404(DefinitionChange, pk=request.POST.get("change"), project=project)
                services.decide_proposal(user, change, action == "approve_proposal")
                messages.success(
                    request, "Proposal approved." if action == "approve_proposal" else "Proposal rejected."
                )
            elif action == "approve_up_to":
                progress = get_object_or_404(MilestoneProgress, pk=request.POST.get("progress"), project=project)
                current = services.progress_summary(project)["current"]
                if current is not None and current.pk == progress.pk:  # one milestone: the single approval
                    services.approve_milestone(user, progress)
                    messages.success(request, f"M{progress.definition.sequence_no} approved.")
                else:
                    first = current.definition.sequence_no if current else progress.definition.sequence_no
                    count = services.approve_milestones_up_to(user, project, progress)
                    last = progress.definition.sequence_no
                    if count:
                        messages.success(
                            request, f"M{first} approved." if count == 1 else f"M{first}–M{last} approved."
                        )
            elif action in ("approve_milestone", "revoke_milestone", "note", "extend"):
                progress = get_object_or_404(MilestoneProgress, pk=request.POST.get("progress"), project=project)
                if action == "approve_milestone":
                    services.approve_milestone(user, progress)
                    messages.success(request, f"M{progress.definition.sequence_no} approved.")
                elif action == "revoke_milestone":
                    services.revoke_milestone(user, progress)
                    messages.success(request, f"M{progress.definition.sequence_no} returned to Pending.")
                elif action == "note":
                    services.save_note(user, progress, request.POST.get("note", ""))
                    messages.success(request, "Note saved.")
                else:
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
                services.add_progress(user, project, request.POST)
                messages.success(request, "Progress entry added.")
            elif action == "edit_progress":
                log = get_object_or_404(ProgressLog, pk=request.POST.get("log"), project=project)
                services.edit_progress(user, log, request.POST)
                messages.success(request, "Progress entry saved.")
            elif action == "comment":
                log = get_object_or_404(ProgressLog, pk=request.POST.get("log"), project=project)
                services.add_comment(user, log, request.POST.get("text", ""))
            elif action in ("edit_comment", "delete_comment"):
                comment = get_object_or_404(ProgressComment, pk=request.POST.get("comment"), log__project=project)
                if action == "edit_comment":
                    services.edit_comment(user, comment, request.POST.get("text", ""))
                else:
                    services.delete_comment(user, comment)
            elif action == "venue":
                chosen = request.POST.get("venue", "").strip()
                venue = Venue.objects.filter(pk=_int(chosen)).first() if chosen else None
                if chosen and venue is None:
                    raise ActionNotAllowed("Choose an active venue.")
                batch_services.set_venue(user, project.batch, venue)
                messages.success(request, "Venue saved.")
            elif action == "post":
                services.post_message(user, project, request.POST.get("text", ""))
        except (ActionNotAllowed, ValueError) as exc:
            messages.error(request, getattr(exc, "reason", "Enter a valid value."))
        if bound_profile_form is None:
            return redirect(f"{request.path}?tab={tab}")

    may_set_venue = can(user, "batch.set_venue", project.batch)
    members = sorted(  # Batch Leader first, then by Roll Number
        (m.enrollment.student for m in project.batch.members.select_related("enrollment__student__user")),
        key=lambda s: (s.pk != project.batch.leader_id, s.roll_number),
    )
    ctx = {
        "notes": [n for n in (note(user, project) for note in PROJECT_NOTES) if n],
        "project": project,
        "tab": tab,
        "tabs": tabs,
        "members": members,
        "members_have_contacts": any(s.user.phone or s.user.email for s in members),
        "progress": services.progress_summary(project),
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
            "edit_progress": can(user, "progress.edit", project),
            "comment": can(user, "progress.comment", project),
            "post": can(user, "discussion.post", project),
        },
        "may_set_venue": may_set_venue,
        "venues": Venue.objects.filter(Q(active=True) | Q(pk=project.batch.venue_id)).order_by("name"),
    }
    if tab == "overview":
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
            ctx["latest_log"] = project.progress_logs.first()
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
        ctx["definition_form"] = DefinitionForm(initial={f: getattr(project, f) for f in DefinitionForm.base_fields})
        ctx["proposal_form"] = ProposalForm()
        # Any required part missing: offer the whole form, prefilled; unchanged parts are not sent (T-12).
        ctx["problem_incomplete"] = not all((project.title, project.description, project.objectives))
        ctx["pending"] = project.definition_changes.filter(decision="PENDING").select_related("proposed_by")
        ctx["history"] = project.definition_changes.exclude(decision="PENDING").select_related(
            "proposed_by", "reviewed_by"
        )[:30]
    if tab == "milestones":
        rows = ctx["rows"] = services.milestone_rows(project)
        approved = [r for r in rows if r.is_approved]
        ctx["latest_approved"] = approved[-1].pk if approved else None  # revoked first (BR-92)
        ctx["approvable"] = [r for r in rows if not r.is_approved and not r.is_last]  # in order, up to any of these
    own_mentor = project.batch.mentor_assignment.faculty.user_id == user.pk
    if own_mentor or user.has_role(roles.HEAD) or user.has_role(roles.ADMIN):
        ctx["prev_project"], ctx["next_project"] = services.sibling_projects(user, project)
    if tab == "progress":
        ctx["logs"] = project.progress_logs.select_related("mentor__user").prefetch_related("comments__author")
        ctx["editing_log"] = _int(request.GET.get("edit"))
        ctx["editing_comment"] = _int(request.GET.get("edit_comment"))
    if tab == "discussion":
        ctx["posts"] = project.discussion.select_related("author")
    ctx["final_opens_after"] = final_opens_after
    if provider_ctx is not None:
        ctx.update(provider_ctx)
        ctx["provider_template"] = TAB_PROVIDERS[tab]["template"]
    if tab == "reviews" and "results" in merged and request.method == "GET":
        ctx.update(TAB_PROVIDERS["results"]["view"](request, project))
        ctx["results_template"] = TAB_PROVIDERS["results"]["template"]
    # The summary card does not name the viewer as Mentor of their own Batch.
    ctx["viewer_is_mentor"] = own_mentor
    return render(request, "projects/detail.html", ctx)


def _final_opens_after(project):
    """The review whose release opens final submission, or None once it is open (display only)."""
    from apps.submissions.services import opens_after

    return opens_after(project)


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
