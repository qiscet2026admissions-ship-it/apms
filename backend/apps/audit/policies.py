from apps.core import permissions, roles

permissions.register("audit.view", [roles.ADMIN])  # Permission Matrix §30
