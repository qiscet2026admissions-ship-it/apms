from apps.core import permissions, roles

permissions.register("results.release", [roles.ADMIN, roles.HEAD])
