"""Project evidence for college outcome discussions; never a readiness certification."""

from django.db.models import Count, Prefetch, Q
from django.urls import reverse
from django.utils import timezone

from apps.achievements.models import Achievement
from apps.core import roles
from apps.core.permissions import can
from apps.disputes.models import Challenge
from apps.projects import finder
from apps.projects.models import MilestoneProgress, ProgressLog, Project

PURPOSES = ("exhibition", "startup", "proposal")
LIMIT = 5


def opportunities(ctx, semester, purpose="exhibition", section="", project=None):
    """Read scoped records in bulk, including projects whose progress rows do not exist yet."""
    from .tools import _section_matches

    qs = finder.scoped(ctx.user, Project.objects.filter(batch__offering__semester=semester))
    if project is not None:
        qs = qs.filter(pk=project.pk)
    elif ctx.role == roles.MENTOR:
        qs = qs.filter(batch__mentor_assignment__active=True, batch__mentor_assignment__faculty__user=ctx.user)
    elif ctx.role == roles.REVIEWER:
        qs = qs.filter(
            batch__reviewer_assignments__review__semester=semester, batch__reviewer_assignments__reviewer__user=ctx.user
        ).distinct()
    elif ctx.role == roles.STUDENT:
        qs = qs.filter(batch__members__enrollment__student__user=ctx.user).distinct()
    if section:
        offerings = semester.offerings.select_related("year", "branch", "section")
        qs = qs.filter(batch__offering__in=[o.pk for o in offerings if _section_matches(o, section)])
    qs = qs.annotate(
        verified_count=Count(
            "achievements", filter=Q(achievements__status="VERIFIED", achievements__scope="PROJECT"), distinct=True
        ),
        approved_count=Count(
            "milestones", filter=Q(milestones__definition__active=True, milestones__status="APPROVED"), distinct=True
        ),
        issue_count=Count("challenges", filter=Q(challenges__status="UNRESOLVED"), distinct=True),
    ).order_by("issue_count", "-current_trl", "-verified_count", "-approved_count", "pk")
    count = qs.count()
    projects = list(
        qs.select_related(
            "batch__offering__year",
            "batch__offering__branch",
            "batch__offering__section",
            "batch__mentor_assignment__faculty__user",
            "final_submission",
        ).prefetch_related(
            Prefetch(
                "achievements",
                queryset=Achievement.objects.filter(status="VERIFIED", scope="PROJECT").order_by("-achieved_on", "-pk")[
                    :3
                ],
                to_attr="outcome_achievements",
            ),
            Prefetch(
                "progress_logs", queryset=ProgressLog.objects.order_by("-created_at", "-pk")[:1], to_attr="outcome_logs"
            ),
            Prefetch("challenges", queryset=Challenge.objects.filter(status="UNRESOLVED"), to_attr="outcome_issues"),
        )[:LIMIT]
    )
    milestone_total = semester.milestones.filter(active=True).count()
    trl_labels = dict(semester.academic_year.trl_levels.values_list("level", "description"))
    rows = [_evidence(ctx, p, milestone_total, trl_labels, purpose, detailed=project is not None) for p in projects]
    return {
        "purpose": purpose,
        "semester": f"{semester.academic_year.name} {semester.label}",
        "scope": "College" if ctx.role in (roles.HEAD, roles.ADMIN) else "Your projects and assignments",
        "projects_in_scope": count,
        "shown": len(rows),
        "more": max(0, count - len(rows)),
        "selection": "Discussion shortlist: fewer unresolved milestone/TRL issues, then higher recorded TRL, "
        "more verified project achievements, and more approved milestones. This is not the academic ranking.",
        "projects": rows,
        "not_recorded": [
            "Live demo availability and exhibition approval",
            "Startup incorporation, customers, revenue and market validation",
            "Government scheme criteria, current calls, eligibility and application deadlines",
            "Proposal budget, delivery timeline and confirmed beneficiaries",
        ],
        "note": "TRL and milestones are recorded academic signals. Verified achievements are evidence of the "
        "stated achievement only. Suggested steps require a discussion with the team; these records do not "
        "certify exhibition readiness, commercial viability or grant eligibility. Personal achievements are "
        "not attributed to a project unless recorded with that project.",
        "link": reverse("projects:list"),
    }


def _evidence(ctx, project, milestone_total, trl_labels, purpose, *, detailed):
    link = reverse("projects:detail", args=[project.pk])
    assignment = project.batch.mentor_assignment
    final = getattr(project, "final_submission", None)
    log = project.outcome_logs[0] if project.outcome_logs and can(ctx.user, "progress.view", project) else None
    achievements = [a for a in project.outcome_achievements if can(ctx.user, "achievement.view", a)]
    gaps = []
    for field, label in (
        ("title", "Problem title"),
        ("description", "Problem description"),
        ("objectives", "Objectives"),
        ("scope", "Scope"),
    ):
        if not getattr(project, field).strip():
            gaps.append(f"{label} is not recorded.")
    if project.issue_count:
        gaps.append("Milestone/TRL is disputed; resolve the issue before using these signals in a shortlist.")
    if not achievements:
        gaps.append("No verified project achievement is recorded; this does not mean the project has no outcomes.")
    if log and log.issues_blockers.strip():
        gaps.append(f"Latest mentor-reported blocker: {log.issues_blockers[:250]}")
    if not log:
        gaps.append("No accessible mentor progress entry is recorded.")
    suggestions = {
        "exhibition": [
            "Ask the team to demonstrate the current prototype and confirm what works.",
            "Prepare a short demo story with the problem, beneficiaries and measured results.",
        ],
        "startup": [
            "Discuss the intended customer, existing alternatives and evidence of customer interest.",
            "Review prototype validation and IP ownership with the mentor before an incubation discussion.",
        ],
        "proposal": [
            "Identify the specific call and obtain its eligibility criteria and required documents.",
            "Draft a concept note using the recorded problem, objectives, evidence, budget and delivery plan; "
            "confirm missing information with the team.",
        ],
    }[purpose]
    actions = []
    for issue in project.outcome_issues:
        if can(ctx.user, "dispute.view", issue):
            actions.append(
                {"action": "Review unresolved milestone/TRL issue", "link": reverse("disputes:detail", args=[issue.pk])}
            )
    if gaps and any("is not recorded" in gap for gap in gaps):
        actions.append({"action": "Review the missing project definition", "link": link + "?tab=problem"})
    if log and log.next_action.strip():
        actions.append(
            {
                "action": log.next_action[:300],
                "source": "Latest mentor progress entry",
                "recorded_on": timezone.localtime(log.created_at).strftime("%d %b %Y"),
                "link": link + "?tab=progress",
            }
        )
    out = {
        "project_id": project.pk,
        "problem": project.title or "Problem title not recorded",
        "problem_summary": project.description[:220],
        "objectives": project.objectives[:220],
        "batch": project.batch.number,
        "section": str(project.batch.offering),
        "mentor": assignment.faculty.user.full_name if assignment.active else "No active mentor",
        "recorded_trl": {"level": project.current_trl, "description": trl_labels.get(project.current_trl, "")},
        "milestones": {"approved": project.approved_count, "configured": milestone_total},
        "final_submission": final.get_status_display() if final else "Not submitted",
        "verified_project_achievements": [
            {
                "title": a.title[:180],
                "kind": a.get_kind_display(),
                "outcome": a.badge,
                "date": str(a.achieved_on),
                "link": reverse("achievements:detail", args=[a.pk]),
            }
            for a in achievements
        ],
        "verified_project_achievement_count": project.verified_count,
        "more_verified_project_achievements": max(0, project.verified_count - len(achievements)),
        "gaps": gaps,
        "recorded_next_actions": actions,
        "suggested_next_steps": suggestions,
        "link": link,
    }
    if detailed:
        out["project_definition"] = {
            field: getattr(project, field)[:800] for field in ("description", "objectives", "scope")
        }
        out["latest_progress"] = (
            {
                "date": timezone.localtime(log.created_at).strftime("%d %b %Y"),
                "work_completed": log.work_completed[:600],
                "pending_work": log.pending_work[:600],
            }
            if log
            else None
        )
        approved = MilestoneProgress.objects.filter(project=project, definition__active=True, status="APPROVED")
        out["approved_milestones"] = list(approved.values_list("definition__name", flat=True))
    return out
