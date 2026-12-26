"""Who sees a saved project's title line, who may save a project, and who sees a shortlist.

Worked out on every request, so a change of Mentor, Section or HoD takes effect at once.
Changes to notes, follows and shortlists never come through here: they are looked up by owner,
because Admin passes the ordinary permission checks and must not pass these.
"""

from django.db.models import Exists, OuterRef, Q

from apps.accounts.services import active_hod_branches
from apps.batches import hod_scope
from apps.batches.models import BatchMember
from apps.core import roles
from apps.core.permissions import can
from apps.projects import finder
from apps.projects.models import Project

from .models import Shortlist

# The roles that read Project Titles; an HoD sees the projects of their branches instead.
TITLE_ROLES = frozenset({*roles.NON_HOD_ROLES, roles.PRINCIPAL})
STAFF_ROLES = frozenset(roles.EXCEPT_CHAIRMAN) - {roles.STUDENT}


def listed_projects(user):
    """Projects whose title line the person may see. A closed semester does not take it away."""
    if user.role_codes() & TITLE_ROLES:
        return Project.objects.all()
    branches = active_hod_branches(user).order_by().values("pk")
    own_member = BatchMember.objects.filter(batch=OuterRef("batch"), enrollment__student__branch__in=branches)
    return Project.objects.filter(
        Q(batch__offering__branch__in=branches) | (Q(batch__offering__branch__isnull=True) & Exists(own_member))
    )


def openable(user, projects):
    """Ids of the projects whose page the person can open, in a fixed number of queries."""
    ids = Project.objects.filter(pk__in=[p.pk for p in projects])
    found = set(finder.scoped(user, ids).values_list("pk", flat=True))
    if roles.is_viewer(user):
        found.update(ids.filter(batch__in=hod_scope.permitted_batches(user)).values_list("pk", flat=True))
    return found


def already_saved(user, project):
    return (
        user.bookmarks.filter(project=project).exists()
        or user.follows.filter(project=project).exists()
        or project.shortlist_entries.filter(shortlist__owner=user).exists()
    )


def may_save(user, project):
    """Bookmark or shortlist it: a project they can open, see in Project Titles, or saved before."""
    if can(user, "project.view", project):
        return True
    if can(user, "report.project_titles") and not project.semester.is_closed:
        return True
    return already_saved(user, project) and listed_projects(user).filter(pk=project.pk).exists()


def may_create_shortlist(user):
    return bool(user.role_codes() & STAFF_ROLES)


def choosable_roles(owner):
    """Whom a list can be shared with by name. The Chairman sees only what the Head of Projects chose (BR-346)."""
    return STAFF_ROLES | {roles.CHAIRMAN} if owner.has_role(roles.HEAD) else STAFF_ROLES


def visible_shortlists(user):
    """Their own shortlists, and those shared with them."""
    S = Shortlist.Sharing
    in_department = Q(department__faculty__user=user)
    if user.has_role(roles.HOD):
        in_department |= Q(department__branches__in=active_hod_branches(user).order_by().values("pk"))
    if user.role_codes() & {roles.ADMIN, roles.HEAD, roles.PRINCIPAL}:
        in_department = Q()
    shared = (
        Q(sharing=S.INSTITUTION) | (Q(sharing=S.DEPARTMENT) & in_department) | Q(sharing=S.PEOPLE, people__user=user)
    )
    if not may_create_shortlist(user):  # a student
        shared = Q(students=True) & (
            Q(sharing=S.INSTITUTION)
            | Q(sharing=S.DEPARTMENT, department__branches__students__user=user)
            | Q(sharing=S.PEOPLE, people__user=user)
        )
    return Shortlist.objects.filter(Q(owner=user) | shared).distinct()
