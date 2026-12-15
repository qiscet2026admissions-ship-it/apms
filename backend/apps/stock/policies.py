"""Project-room stock. Reviewers and students have no stock actions."""

from apps.core import permissions, roles

permissions.register("stock.view", [roles.MENTOR, roles.HEAD, roles.ADMIN])
permissions.register("stock.edit", [roles.MENTOR, roles.HEAD, roles.ADMIN])
permissions.register("stock.manage", [roles.HEAD, roles.ADMIN])
