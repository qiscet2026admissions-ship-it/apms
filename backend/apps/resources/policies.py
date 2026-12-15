from apps.core import permissions, roles

permissions.register("resource.create", [roles.ADMIN, roles.HEAD])
permissions.register("resource.edit", [roles.ADMIN, roles.HEAD])
