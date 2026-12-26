from apps.core import permissions, roles
from apps.core.permissions import deny

from .models import Note, Report

OPEN_FOR_COMMENT = (
    Report.Status.OPEN,
    Report.Status.ACKNOWLEDGED,
    Report.Status.NEEDS_INFO,
    Report.Status.ACCEPTED,
)


def _view_owner(user, report):
    if report.submitted_by_id != user.pk:
        return deny("You cannot open this feedback.")
    return None


def _comment_owner(user, report):
    if report.submitted_by_id != user.pk:
        return deny("You can reply only on your own feedback.")
    return None


def _comment_open(user, report):
    if report.status not in OPEN_FOR_COMMENT:
        return deny("This feedback is closed. Send a new one if you still need to.")
    return None


def _withdrawable(user, report):
    # A state check binds Admin too, since Admin skips scope checks.
    if report.submitted_by_id != user.pk:
        return deny("You can withdraw only your own feedback.")
    if report.status not in (Report.Status.OPEN, Report.Status.ACKNOWLEDGED):
        return deny("You can withdraw feedback only before it is accepted or closed.")
    if report.notes.filter(visibility=Note.Visibility.PUBLIC).exclude(author_id=user.pk).exists():
        return deny("An admin has already replied, so this cannot be withdrawn.")
    return None


permissions.register("feedback.submit", roles.EXCEPT_CHAIRMAN)
permissions.register("feedback.view", roles.EXCEPT_CHAIRMAN, scope=[_view_owner])
permissions.register("feedback.comment", roles.EXCEPT_CHAIRMAN, scope=[_comment_owner], state=[_comment_open])
permissions.register("feedback.withdraw", roles.EXCEPT_CHAIRMAN, state=[_withdrawable])
permissions.register("feedback.triage", [roles.ADMIN])
permissions.register("feedback.redact", [roles.ADMIN])
