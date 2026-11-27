from apps.core import permissions, roles

# Permission Matrix §28: everyone reads; Head and Admin publish; no replies.
# BR-299: the Head may edit or delete announcements, including those of a previous Head.
permissions.register("announcement.create", [roles.ADMIN, roles.HEAD])
permissions.register("announcement.edit", [roles.ADMIN, roles.HEAD])
