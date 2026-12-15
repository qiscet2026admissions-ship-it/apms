from apps.core import permissions, roles
from apps.core.permissions import deny

MANAGERS = [roles.ADMIN, roles.HEAD]


def _semester_editable(user, obj):
    semester = getattr(obj, "semester", obj)
    if semester.academic_year.status == "ARCHIVED":
        return deny("Archived academic years are read-only.")
    if semester.status not in ("CONFIGURATION", "ACTIVE"):
        return deny(f"{semester.label} can no longer be changed.")
    return None


def _review_in_configuration(user, review):
    if review.is_configurable:
        return None
    return deny(f"{review.name} is {review.get_status_display()}; its scoring and rubric are fixed.")


def _reviews_planned(user, semester):
    if semester.no_reviews_planned:
        return deny("Clear No reviews planned in Final Submission setup before adding reviews.")
    return None


# Permission Matrix §9 and §17.
permissions.register("review.add", MANAGERS, state=[_semester_editable, _reviews_planned])
permissions.register("review.configure", MANAGERS, state=[_semester_editable, _review_in_configuration])
permissions.register("review.view_config", [roles.ADMIN, roles.HEAD, roles.MENTOR, roles.REVIEWER])


def section_ids_for(user, review):
    """Ids of the Sections of `review` a user works in, or None when they see every Section (Head, Admin).

    A Mentor works in Sections they actively mentor; a Reviewer in Sections where they review a Batch.
    """
    if user.has_role(roles.HEAD) or user.has_role(roles.ADMIN):
        return None
    from apps.batches.models import SectionOffering

    mentored = SectionOffering.objects.filter(
        semester=review.semester_id, mentor_assignments__active=True, mentor_assignments__faculty__user=user
    ).values_list("pk", flat=True)
    reviewed = review.reviewer_assignments.filter(reviewer__user=user).values_list("batch__offering_id", flat=True)
    return set(mentored) | set(reviewed)


def _works_in_section(user, target):
    review, offering = target
    ids = section_ids_for(user, review)
    return None if ids is None or offering.pk in ids else deny("You do not work in this Section.")


# A review's Sections and sessions: the Head and Admin see all; Mentors and Reviewers only their own.
permissions.register(
    "review.view_section", [roles.ADMIN, roles.HEAD, roles.MENTOR, roles.REVIEWER], scope=[_works_in_section]
)


def _review_not_completed(user, review):
    return deny(f"{review.name} is completed.") if review.status == "COMPLETED" else None


permissions.register("venue.manage", MANAGERS)
permissions.register("review.schedule", MANAGERS, state=[_semester_editable, _review_not_completed])
permissions.register("review.assign_reviewers", MANAGERS, state=[_semester_editable, _review_not_completed])
permissions.register("review.publish", MANAGERS, state=[_semester_editable, _review_not_completed])  # per Section
