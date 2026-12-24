"""The Sections behind the Batches page and the Admin dashboard: right counts from one cheap query."""

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.academics.models import Student
from apps.batches import changes, services, workspace
from apps.batches.models import BatchMember
from conftest import enrollment_ids


def _batch(section, mentor, number, *rolls):
    ids = enrollment_ids(section["offering"], *rolls)
    return services.create_batch(section[mentor], section["offering"], number, ids, ids[0])


def _only(user):
    (offering,) = [o for o in workspace.offerings_for(user)[0] if o.pk is not None]
    return offering


def test_sections_are_counted_without_joining_every_member(section, head):
    """That join repeated the other counts once per Batch member: 4.5 to 9.4 seconds on live."""
    _batch(section, "kumar", 1, "22CS001", "22CS002", "22CS003")
    with CaptureQueriesContext(connection) as queries:
        workspace.offerings_for(head)
    (sections,) = [q["sql"] for q in queries if '"invalid_batches"' in q["sql"]]
    assert 'LEFT OUTER JOIN "batches_batchmember" ON' not in sections


def test_section_counts_match_a_count_by_hand(section, head):
    empty = _only(head)
    assert (empty.batch_count, empty.member_count, empty.placed, empty.removed) == (0, 0, 0, 0)
    assert not empty.invalid_batches and empty.unassigned == 6 and empty.mentor_count == 2

    one = _batch(section, "kumar", 1, "22CS001", "22CS002", "22CS003")
    two = _batch(section, "menon", 2, "22CS004", "22CS005", "22CS006")
    full = _only(head)
    assert (full.batch_count, full.member_count, full.placed, full.removed) == (2, 6, 6, 0)
    assert not full.invalid_batches and full.tile.key == "awaiting"

    # Removed as detained while the student record still says Active: neither placed nor waiting for a Batch.
    changes.request_removal(head, one, enrollment_ids(section["offering"], "22CS002")[0], "DETAINED")
    removed = _only(head)
    assert (removed.member_count, removed.placed, removed.removed, removed.unassigned) == (5, 5, 1, 0)
    assert removed.tile.key == "awaiting"

    # A member whose record moved on is counted as a member but not as placed.
    Student.objects.filter(roll_number="22CS005").update(status="DETAINED")
    moved = _only(head)
    assert (moved.member_count, moved.placed) == (5, 4) and moved.tile.reason == "Check the Batches"

    # A Batch left with one student is not a valid Batch.
    Student.objects.filter(roll_number="22CS005").update(status="ACTIVE")
    BatchMember.objects.filter(batch=two).exclude(enrollment__student__roll_number="22CS004").delete()
    short = _only(head)
    assert short.invalid_batches and (short.batch_count, short.member_count, short.unassigned) == (2, 3, 2)
