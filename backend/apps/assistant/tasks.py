"""Personal work for the assistant, without dashboard display side effects."""

from django.urls import reverse
from django.utils import timezone

from apps.academics.services import optional_project_year
from apps.batches.models import Batch, BatchMember
from apps.core import roles
from apps.core.permissions import decide
from apps.core.updates import _events, tasks
from apps.dashboard.services import active_semester
from apps.evaluations.models import Evaluation
from apps.evaluations.services import deadline_for, missing_documents, my_worklist
from apps.projects.models import Project


def current_tasks(ctx):
    from .tools import _date, _num, _project_line

    if ctx.role == roles.HOD:
        decision = decide(ctx.user, "hod.view")
        if not decision.allowed:
            return {
                "summary": decision.reason,
                "needs_attention": [],
                "attention_count": 0,
                "upcoming_sessions": [],
            }

    semester = active_semester()
    if semester is None:
        return {"summary": "No semester is running."}
    now = timezone.now()
    attention = tasks(ctx.user, ctx.role, semester, now)  # the dashboard's own order
    out = {
        "semester": f"{semester.academic_year.name} {semester.label}",
        "needs_attention": [
            {"item": a["title"], "context": a["detail"], "deadline": _date(a["deadline"]), "link": a["link"]}
            for a in attention[:10]
        ],
        "attention_count": len(attention),
        "upcoming_sessions": [
            {"review": a["title"], "when_and_where": a["detail"], "link": a["link"]}
            for a in _events(ctx.user, ctx.role, semester, now)[:10]
        ],
        "link": reverse("dashboard:home"),
    }
    if ctx.role == roles.STUDENT:
        from apps.results import services as results
        from apps.results.views import reviews_batch
        from apps.reviews.scheduling import batch_session, reviewer_for
        from apps.submissions.models import FinalSubmission

        member = (
            BatchMember.objects.filter(enrollment__student__user=ctx.user, batch__offering__semester=semester)
            .select_related(
                "batch__project",
                "batch__offering__semester",
                "batch__offering__year",
                "batch__offering__branch",
                "batch__offering__section",
                "batch__mentor_assignment__faculty__user",
            )
            .first()
        )
        if member is None:
            year = optional_project_year(ctx.user)
            if year is not None:
                out["summary"] = f"The project is optional in {year}. You do not need a batch."
            else:
                out["summary"] = "You are not in a Batch yet. Your Mentor adds you to one."
            return out
        batch = member.batch
        project = getattr(batch, "project", None)
        out.update(project=_project_line(project) if project else None, reviews=[])
        for review in semester.reviews.filter(publications__offering=batch.offering).order_by("number"):
            session = batch_session(review, batch)
            reviewer = reviewer_for(review, batch)
            released = results.is_released(review, batch.offering)
            marks = "not released"
            if released:
                include_mentor = not (project and reviews_batch(ctx.user, review, project))
                data = results.batch_results(review, batch, member, include_mentor)
                if data["rows"]:
                    maximum = review.total_marks if include_mentor else review.reviewer_score_max
                    marks = f"{_num(data['rows'][0]['total'])} of {_num(maximum)}"
            out["reviews"].append(
                {
                    "review": review.name,
                    "session": f"{_date(session.date)} {session.start_time:%H:%M}, {session.venue}"
                    if session
                    else None,
                    "reviewer": reviewer.user.full_name if reviewer else None,
                    "documents_to_upload": [] if released else missing_documents(review, batch),
                    "marks": marks,
                    "link": reverse("projects:detail", args=[project.pk]) + "?tab=reviews" if project else "",
                }
            )
        final = FinalSubmission.objects.filter(project=project).first() if project else None
        if final:
            out["final_submission"] = final.get_status_display()
            out["mentor_feedback"] = final.mentor_comment
        return out
    if ctx.role in (roles.MENTOR, roles.REVIEWER):
        out["evaluations_to_do"] = []
        for row in my_worklist(ctx.user):
            review, batch, evaluation = row["review"], row["batch"], row["evaluation"]
            if row["kind"] != ctx.role or review.semester_id != semester.pk:
                continue
            if ctx.role == roles.REVIEWER and not review.reviewer_evaluates:
                continue
            if evaluation and evaluation.status == "SUBMITTED":
                continue
            candidate = evaluation or Evaluation(review=review, batch=batch, kind=row["kind"])
            permission = decide(ctx.user, "evaluation.edit", candidate)
            deadline = deadline_for(review, evaluation)
            out["evaluations_to_do"].append(
                {
                    "review": review.name,
                    "batch": batch.number,
                    "section": str(batch.offering),
                    "as": roles.LABELS[ctx.role],
                    "deadline": _date(deadline),
                    "status": evaluation.get_status_display() if evaluation else "Not started",
                    "can_edit_now": permission.allowed,
                    "edit_blocker": permission.reason or None,
                    "documents_missing": missing_documents(review, batch),
                    "link": reverse("evaluations:form", args=[review.pk, batch.pk, row["kind"].lower()]),
                }
            )
        out["evaluation_count"] = len(out["evaluations_to_do"])
        out["evaluations_to_do"] = out["evaluations_to_do"][:25]
    if ctx.role in (roles.HEAD, roles.ADMIN):
        projects = Project.objects.filter(batch__offering__semester=semester)
        out["counts"] = {
            "Batches": Batch.objects.filter(offering__semester=semester).count(),
            "Projects Completed": projects.filter(status="COMPLETED").count(),
        }
    return out
