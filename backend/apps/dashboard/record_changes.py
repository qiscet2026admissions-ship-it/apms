"""Recent changes to people's records, for the Admin dashboard. Project work stays in the Audit log."""

from itertools import count, groupby, islice

from django.utils import timezone

from apps.academics.models import Faculty, Student
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.batches.models import BatchMember, MentorAssignment

from . import viz

STUDENTS, FACULTY = ("student", "students"), ("faculty member", "faculty")
MENTORS, PEOPLE = ("Mentor", "Mentors"), ("person", "people")

# Audit code: what changed, and how to count the people when several share a line.
CHANGES = {
    "student.create": ("Account added", STUDENTS),
    "student.import": ("Accounts imported", STUDENTS),
    "student.promote": ("Promoted", STUDENTS),
    "student.placement_change": ("Year or Section changed", STUDENTS),
    "student.status_change": ("Status changed", STUDENTS),
    "student.reverse_status": ("Status changed", STUDENTS),
    "student.correct_roll": ("Roll number corrected", STUDENTS),
    "student.correct_branch": ("Branch corrected", STUDENTS),
    "faculty.create": ("Account added", FACULTY),
    "faculty.import": ("Accounts imported", FACULTY),
    "faculty.status_change": ("Status changed", FACULTY),
    "faculty.reverse_status": ("Status changed", FACULTY),
    "faculty.correct_id": ("Employee ID corrected", FACULTY),
    "user.password_reset": ("Password reset", PEOPLE),
    "user.roles_change": ("Roles changed", PEOPLE),
    "user.head_assign": ("Made Head of Projects", PEOPLE),
    "hod.appoint": ("Appointed HoD", PEOPLE),
    "hod.branches_change": ("HoD branches changed", PEOPLE),
    "hod.restore": ("HoD sign-in restored", PEOPLE),
    "leader.give": ("Made Principal or Chairman", PEOPLE),
    "leader.end": ("No longer Principal or Chairman", PEOPLE),
    "mentor.assign": ("Assigned to a Section", MENTORS),
    "mentor.remove": ("Removed from a Section", MENTORS),
    "mentor.replace": ("Replaced a Mentor", MENTORS),
    "coordinator.assign": ("Made Year coordinator", MENTORS),
    "coordinator.remove": ("No longer Year coordinator", MENTORS),
    "batch.student_transfer": ("Moved to another Batch", STUDENTS),
    "batch.admin_move": ("Moved to another Batch", STUDENTS),
    "batch.allocate": ("Added to a Batch", STUDENTS),
    "batch.member_add": ("Added to a Batch", STUDENTS),
    "batch.member_remove": ("Removed from a Batch", STUDENTS),
    "batch.reassign": ("Took over a Batch", MENTORS),
    "batch.admin_reassign": ("Took over a Batch", MENTORS),
}

# The ID each kind of record is known by.
IDS = {
    "academics.student": (Student, "roll_number"),
    "academics.faculty": (Faculty, "employee_id"),
    "accounts.user": (User, "login_id"),
    "batches.batchmember": (BatchMember, "enrollment__student__roll_number"),
    "batches.mentorassignment": (MentorAssignment, "faculty__employee_id"),
}
PAGE = 100


def recent(limit=4, now=None):
    """[{what, whose, who, at, when}], newest first.

    The same change made several times in a row by one person on one day shares a line.
    """
    entries = ((entry, _people(entry)) for entry in _entries())
    runs = groupby((pair for pair in entries if pair[1]), key=_line)
    lines = [(change, list(run)) for (change, *_), run in islice(runs, limit)]
    ids = _ids({person for _, run in lines for _, people in run for person in people})
    return [_row(change, run, ids, now) for change, run in lines]


def _entries():
    """A page at a time: a few lines rarely need more than the first."""
    changes = AuditLog.objects.filter(action_code__in=CHANGES).select_related("user")
    for start in count(0, PAGE):
        page = changes[start : start + PAGE]
        yield from page
        if len(page) < PAGE:
            return


def _line(pair):
    entry, _ = pair
    return CHANGES[entry.action_code], entry.user_id, timezone.localdate(entry.created_at)


def _people(entry):
    """Who an entry is about: the IDs it holds, a (record type, pk) to look up, or None for people it only counts."""
    old, new = entry.old_value or {}, entry.new_value or {}
    match entry.action_code:
        case "student.import" | "faculty.import":
            return [None] * new.get("count", 0)
        case "student.promote":
            return new.get("promoted", []) + new.get("passed_out", [])
        case "batch.allocate":
            return new.get("students", [])
        case "batch.member_add":
            return [new.get("student")]
        case "batch.member_remove":
            return [old.get("student")]
        case "mentor.assign" | "mentor.replace" | "coordinator.assign":
            return [new.get("faculty")]
        case "coordinator.remove":
            return [old.get("faculty")]
        case "hod.appoint" | "hod.branches_change" | "hod.restore":
            return [new.get("login_id")]
        case "batch.reassign" | "batch.admin_reassign":
            return [("batches.mentorassignment", new.get("mentor"))]
    return [(entry.entity_type, entry.entity_id)]


def _ids(people):
    """{(record type, pk): ID} with one query per type; a deleted record has none."""
    wanted = {}
    for person in people:
        if isinstance(person, tuple):
            wanted.setdefault(person[0], set()).add(person[1])
    return {
        (kind, pk): name
        for kind, pks in wanted.items()
        for pk, name in IDS[kind][0].objects.filter(pk__in=pks).order_by().values_list("pk", IDS[kind][1])
    }


def _row(change, run, ids, now):
    (what, (one, many)), (newest, _) = change, run[0]
    people = [ids.get(person, person) for _, found in run for person in found]
    known = {person for person in people if person is not None}
    n = len(known) + people.count(None)
    if n > 1:
        whose = f"{n:,} {many}"
    elif known:
        (person,) = known
        whose = person if isinstance(person, str) else ""
    else:
        whose = f"1 {one}"
    day = viz.day(newest.created_at, now)
    return {
        "what": what,
        "whose": whose,
        "who": newest.user.full_name if newest.user else "System",
        "at": newest.created_at,
        "when": f"{timezone.localtime(newest.created_at):%H:%M}" if day == "today" else day,
    }
