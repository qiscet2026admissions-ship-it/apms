from apps.core import permissions, roles

permissions.register("ranking.view", roles.ALL_ROLES)  # BR-242
permissions.register("ranking.formula", [roles.ADMIN, roles.HEAD])  # BR-245
permissions.register("ranking.export", [roles.ADMIN, roles.HEAD])  # BR-248
