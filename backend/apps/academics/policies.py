from apps.core import permissions, roles

# Academic master data (Permission Matrix §7): everyone views, only Admin changes.
permissions.register("masterdata.manage", [roles.ADMIN])
# Students, faculty, import, promotion (Permission Matrix §6): Admin only.
permissions.register("student.manage", [roles.ADMIN])
permissions.register("student.correct", [roles.ADMIN])
permissions.register("faculty.manage", [roles.ADMIN])
permissions.register("faculty.correct", [roles.ADMIN])
permissions.register("users.import", [roles.ADMIN])
permissions.register("student.promote", [roles.ADMIN])
