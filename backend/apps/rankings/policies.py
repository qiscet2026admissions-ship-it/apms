from apps.core import permissions, roles

# BR-242; rankings stay outside HoD access
permissions.register("ranking.view", [*roles.NON_HOD_ROLES, roles.PRINCIPAL])
permissions.register("ranking.formula", [roles.ADMIN, roles.HEAD])  # BR-245
permissions.register("ranking.export", [roles.ADMIN, roles.HEAD])  # BR-248
