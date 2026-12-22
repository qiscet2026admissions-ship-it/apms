from django.utils import timezone

from apps.core import permissions, roles
from apps.core.permissions import deny
from apps.projects.policies import historical_access, is_member, is_own_mentor, is_section_mentor, project_open


def current_evaluator(review, batch, kind):
    """The faculty member who evaluates this Batch for this review now (follows replacements)."""
    if kind == "MENTOR":
        a = batch.mentor_assignment
        return a.faculty if review.mentor_evaluates and a.active else None
    if not review.reviewer_evaluates:
        return None
    a = review.reviewer_assignments.filter(batch=batch).select_related("reviewer__user").first()
    return a.reviewer if a else None


def is_assigned_reviewer(user, review, batch):
    return review.reviewer_assignments.filter(batch=batch, reviewer__user=user).exists()


def _is_current_evaluator(user, evaluation):
    who = current_evaluator(evaluation.review, evaluation.batch, evaluation.kind)
    return None if who and who.user_id == user.pk else deny("You are not the evaluator for this Batch.")


def _review_running(user, evaluation):
    if evaluation.review.semester.is_closed:
        return deny("The semester is closed and read-only.")
    status = evaluation.review.status
    if not evaluation.review.is_published_for(evaluation.batch.offering_id):
        return deny(f"{evaluation.review} is not scheduled for this Section yet.")
    if status == "COMPLETED":
        return deny(f"{evaluation.review} is completed.")
    return None


def _session_started(user, evaluation):
    """Marks open only when the Batch's session for the review has started (T-01)."""
    from apps.reviews.scheduling import marking_closed

    reason = marking_closed(evaluation.review, evaluation.batch)
    return deny(reason) if reason else None


def _editable(user, evaluation):
    if evaluation.status == "SUBMITTED":
        return deny("This evaluation is submitted and locked. Ask the Head of Projects to reopen it.")
    now = timezone.now()
    if evaluation.status == "REOPENED" and evaluation.reopened_until and evaluation.reopened_until >= now:
        return None
    deadline = evaluation.review.evaluation_deadline
    if deadline and deadline < now:
        return deny(f"The evaluation deadline for {evaluation.review} has passed.")  # BR-192
    return None


def _may_view(user, evaluation):
    """Reviewers never see Mentor marks; Mentors see the Reviewer's once submitted (BR-184..BR-189)."""
    if evaluation.review.semester.is_closed:
        return historical_access(user, evaluation.batch.project)
    if user.has_role(roles.HEAD):
        return None
    if evaluation.evaluator.user_id == user.pk:
        return None
    project = evaluation.batch.project
    submitted = evaluation.status == "SUBMITTED"
    if submitted and is_own_mentor(user, project):
        return None
    if evaluation.kind == "MENTOR" and is_assigned_reviewer(user, evaluation.review, evaluation.batch):
        return deny("Reviewers do not see the Mentor's marks.")
    if submitted and is_section_mentor(user, project):
        return None
    return deny("You cannot see this evaluation.")


def _section_not_released(user, evaluation):
    from apps.results.models import ResultRelease

    if ResultRelease.objects.filter(review=evaluation.review, offering=evaluation.batch.offering_id).exists():
        return deny(f"{evaluation.review} results are released for this Section; its evaluations are final.")
    return None


def _submitted(user, evaluation):
    return None if evaluation.status == "SUBMITTED" else deny("Only a submitted evaluation can be reopened.")


def _uploads_open(user, project):
    if project.semester.is_closed:
        return deny("The semester is closed and read-only.")
    return project_open(user, project)


def _member(user, project):
    return None if is_member(user, project) else deny("Only members of this Batch can upload its files.")


permissions.register(
    "evaluation.edit",
    [roles.ADMIN, roles.MENTOR, roles.REVIEWER],
    scope=[_is_current_evaluator],
    state=[_review_running, _session_started, _editable],
)
permissions.register("evaluation.view", roles.NON_HOD_ROLES, scope=[_may_view])
permissions.register(
    "evaluation.reopen", [roles.ADMIN, roles.HEAD], state=[_review_running, _section_not_released, _submitted]
)
permissions.register("review.extend_evaluation", [roles.ADMIN, roles.HEAD])
permissions.register("submission.upload", [roles.ADMIN, roles.STUDENT], scope=[_member], state=[_uploads_open])
