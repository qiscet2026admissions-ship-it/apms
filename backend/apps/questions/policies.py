"""Who may use the engineering board.

Vote score does not grant or remove anything. Admin still cannot rewrite someone else's
words: editing is limited to the author, and that check is a state check.
"""

from apps.core import permissions, roles
from apps.core.permissions import deny


def _not_author(user, post):
    if post is None or post.author_id == user.pk:
        return deny("You cannot upvote your own post.")
    return None


def _author_only(user, post):
    if post is None or post.author_id != user.pk:
        return deny("You can edit only your own post.")
    return None


def _asker(user, answer):
    question = getattr(answer, "question", None)
    if question is None or question.author_id != user.pk:
        return deny("Only the asker can accept an answer.")
    return None


permissions.register("question.view", roles.NON_HOD_ROLES)
permissions.register("question.ask", roles.NON_HOD_ROLES)
permissions.register("question.answer", roles.NON_HOD_ROLES)
permissions.register("question.vote", roles.NON_HOD_ROLES, state=[_not_author])
permissions.register("question.accept", roles.NON_HOD_ROLES, state=[_asker])
permissions.register("question.edit", roles.NON_HOD_ROLES, state=[_author_only])
permissions.register("question.delete", [roles.MENTOR, roles.HEAD, roles.ADMIN])
permissions.register("question.moderate", [roles.MENTOR, roles.HEAD, roles.ADMIN])
