from apps.core import permissions, roles

from .services import access_rules


def _may_download(user, record):
    # The uploader can always get their own file back; other access is decided
    # by the module that owns the file area. Unknown areas are denied.
    if record.uploaded_by_id == user.pk:
        return None
    rule = access_rules.get(record.area)
    if rule is not None and rule(user, record):
        return None
    return permissions.deny("You cannot open this file.")


permissions.register("file.download", roles.ALL_ROLES, scope=[_may_download])
