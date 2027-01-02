from apps.core import permissions, roles

from .services import access_rules


def _may_download(user, record):
    # Semester files follow the project's access even for the original uploader.
    semester_areas = {
        "review-files",
        "final-submissions",
        "achievement-proofs",
        "milestone-files",
        "milestone-templates",
        "workspace-files",
    }
    if record.uploaded_by_id == user.pk and record.area not in semester_areas:
        return None
    rule = access_rules.get(record.area)
    if rule is not None and rule(user, record):
        return None
    return permissions.deny("You cannot open this file.")


permissions.register("file.download", roles.ALL_ROLES, scope=[_may_download])
