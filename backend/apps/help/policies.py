"""Help articles. Readers see published pages for the role they are using. Head and Admin write."""

from apps.core import permissions, roles

permissions.register("help.view", roles.EXCEPT_CHAIRMAN)
permissions.register("help.manage", [roles.HEAD, roles.ADMIN])
