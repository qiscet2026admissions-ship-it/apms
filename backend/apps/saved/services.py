"""Changes to a person's own bookmarks, follows and shortlists."""

from django.db import IntegrityError, transaction

from apps.audit.services import record
from apps.core.permissions import ActionNotAllowed, can

from . import access, following
from .models import (
    NOTE_MAX,
    REMARK_MAX,
    Bookmark,
    Follow,
    FollowDefaults,
    Shortlist,
    ShortlistEntry,
    ShortlistPerson,
)

NAME_MAX = Shortlist._meta.get_field("name").max_length


def clean_text(text, limit, what):
    text = (text or "").replace("\r\n", "\n").strip()
    if len(text) > limit:
        raise ActionNotAllowed(f"A {what} can have up to {limit:,} characters. This one has {len(text):,}.")
    return text


def set_bookmark(user, project, on):
    """Bookmark the project, or remove the bookmark and its note. Repeating either changes nothing."""
    if not on:
        Bookmark.objects.filter(user=user, project=project).delete()
        return False
    if not access.may_save(user, project):
        raise ActionNotAllowed("You cannot bookmark this project.")
    Bookmark.objects.get_or_create(user=user, project=project)
    return True


def save_note(user, project, text):
    bookmark = Bookmark.objects.get(user=user, project=project)
    bookmark.note = clean_text(text, NOTE_MAX, "note")
    bookmark.save(update_fields=["note"])
    return bookmark


def set_follow(user, project, on):
    """Follow the project, or stop. Repeating either changes nothing."""
    if not on:
        Follow.objects.filter(user=user, project=project).delete()
        return False
    if not can(user, "project.view", project):
        raise ActionNotAllowed("You can follow only projects you can open.")
    Follow.objects.get_or_create(user=user, project=project)
    return True


def _categories(keys):
    if set(keys) - set(following.CATEGORIES):
        raise ActionNotAllowed("Choose updates from the list.")
    return [key for key in following.CATEGORIES if key in keys]


def save_defaults(user, keys):
    FollowDefaults.objects.update_or_create(user=user, defaults={"categories": _categories(keys)})


def save_categories(user, project, keys):
    """This project's own updates; None goes back to the person's defaults."""
    follow = Follow.objects.get(user=user, project=project)
    follow.categories = None if keys is None else _categories(keys)
    follow.save(update_fields=["categories"])


# ------------------------------------------------------------------ shortlists


def _require_owner(user, shortlist):
    """Only the creator changes a shortlist. Admin is no exception, so this is not an ordinary permission."""
    if shortlist.owner_id != user.pk:
        raise ActionNotAllowed("Only its creator can change a shortlist.")


def _sharing(shortlist):
    """For the audit log. Admin reads that log but not every shortlist, so it holds no name and no remark."""
    return {
        "sharing": shortlist.sharing,
        "department": shortlist.department.code if shortlist.department else None,
        "students": shortlist.students,
        "people": shortlist.people.count(),
    }


@transaction.atomic
def save_shortlist(owner, shortlist, *, name, sharing, department=None, students=False, people=()):
    """Create a shortlist (None) or change its name and who sees it."""
    if not access.may_create_shortlist(owner):
        raise ActionNotAllowed("Your role does not allow this action.")
    S = Shortlist.Sharing
    name = " ".join((name or "").split())
    people = {p.pk: p for p in people if p.pk != owner.pk}
    if not name:
        raise ActionNotAllowed("Enter a name.")
    if len(name) > NAME_MAX:
        raise ActionNotAllowed(f"A shortlist name can have up to {NAME_MAX} characters.")
    if sharing not in S.values:
        raise ActionNotAllowed("Choose who can see it.")
    if sharing == S.DEPARTMENT and department is None:
        raise ActionNotAllowed("Choose a department.")
    if sharing == S.PEOPLE and not people:
        raise ActionNotAllowed("Choose at least one person.")
    created = shortlist is None
    if created:
        shortlist, before = Shortlist(owner=owner), None
    else:
        _require_owner(owner, shortlist)
        before = _sharing(shortlist)
    shortlist.name, shortlist.sharing = name, sharing
    shortlist.department = department if sharing == S.DEPARTMENT else None
    shortlist.students = bool(students) and sharing != S.PRIVATE
    try:
        with transaction.atomic():
            shortlist.save()
    except IntegrityError as exc:
        raise ActionNotAllowed("You already have a shortlist with this name.") from exc
    chosen = set(people) if sharing == S.PEOPLE else set()
    shortlist.people.exclude(user__in=chosen).delete()
    ShortlistPerson.objects.bulk_create(
        [ShortlistPerson(shortlist=shortlist, user_id=pk) for pk in chosen], ignore_conflicts=True
    )
    after = _sharing(shortlist)
    if created:
        record(owner, "shortlist.create", shortlist, new=after)
    elif before != after:
        record(owner, "shortlist.share", shortlist, old=before, new=after)
    return shortlist


@transaction.atomic
def delete_shortlist(owner, shortlist):
    _require_owner(owner, shortlist)
    record(owner, "shortlist.delete", shortlist, old={**_sharing(shortlist), "projects": shortlist.entries.count()})
    shortlist.delete()


@transaction.atomic
def set_shortlists(owner, project, ids, was=None):
    """Put the project in exactly these of the person's own shortlists. Remarks stay where it already was.

    `was` is what the person's page showed as ticked; only their changes to it are made, so a page
    opened earlier does not undo what they did since.
    """
    ids = set(ids)
    own = set(owner.shortlists.values_list("pk", flat=True))
    if ids - own:
        raise ActionNotAllowed("Only its creator can change a shortlist.")
    now_in = set(project.shortlist_entries.filter(shortlist__in=own).values_list("shortlist_id", flat=True))
    if was is not None:
        ids = (now_in - (set(was) - ids)) | (ids - set(was))
    if ids - now_in and not access.may_save(owner, project):
        raise ActionNotAllowed("You cannot add this project to a shortlist.")
    project.shortlist_entries.filter(shortlist__in=now_in - ids).delete()
    ShortlistEntry.objects.bulk_create(
        [ShortlistEntry(shortlist_id=pk, project=project) for pk in ids - now_in], ignore_conflicts=True
    )


def save_remark(owner, entry, text):
    _require_owner(owner, entry.shortlist)
    entry.remark = clean_text(text, REMARK_MAX, "remark")
    entry.save(update_fields=["remark"])


def remove_entry(owner, entry):
    _require_owner(owner, entry.shortlist)
    entry.delete()
