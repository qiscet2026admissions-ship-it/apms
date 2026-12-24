"""What the bookmark, follow and shortlist buttons show for a list of projects."""

from dataclasses import dataclass

from . import access
from .models import Bookmark, Follow, ShortlistEntry


@dataclass(frozen=True)
class State:
    bookmarked: bool
    following: bool
    may_follow: bool
    may_shortlist: bool
    in_shortlists: bool


def states(user, projects):
    """{project pk: State}, in the same number of queries for any number of projects."""
    ids = [p.pk for p in projects]
    bookmarked = set(Bookmark.objects.filter(user=user, project__in=ids).values_list("project_id", flat=True))
    following = set(Follow.objects.filter(user=user, project__in=ids).values_list("project_id", flat=True))
    openable = access.openable(user, projects)
    may_shortlist = access.may_create_shortlist(user)
    listed = set()
    if may_shortlist:
        entries = ShortlistEntry.objects.filter(shortlist__owner=user, project__in=ids)
        listed = set(entries.values_list("project_id", flat=True))
    return {
        pk: State(
            bookmarked=pk in bookmarked,
            following=pk in following,
            may_follow=pk in openable or pk in following,
            may_shortlist=may_shortlist,
            in_shortlists=pk in listed,
        )
        for pk in ids
    }
