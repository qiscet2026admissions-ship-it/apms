"""Help articles. Readers see published pages for the role they are using. Head and Admin write."""

from apps.core import permissions, roles

permissions.register("help.view", roles.ALL_ROLES)
permissions.register("help.manage", [roles.HEAD, roles.ADMIN])
