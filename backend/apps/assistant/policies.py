from apps.core import permissions, roles
from apps.core.permissions import deny

from .models import AssistantSettings


def _switched_on(user, obj=None):
    return None if AssistantSettings.current().enabled else deny("The assistant is switched off.")


# Decision D-08: every role that works in APMS may ask; only the Admin manages the switch, limits and feedback.
permissions.register("assistant.use", roles.EXCEPT_LEADERS, state=[_switched_on])
permissions.register("assistant.manage", [roles.ADMIN])
