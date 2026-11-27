"""Section readiness reads every Section's Batches, sessions and Reviewers in a fixed number of queries."""

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.batches import services as batches
from apps.reviews import scheduling
from conftest import enrollment_ids


def _count(review):
    with CaptureQueriesContext(connection) as q:
        rows = scheduling.section_readiness(review)
    return len(q.captured_queries), rows


def _second_section(review_world, master, make_student, make_faculty):
    w = review_world
    make_student("22EC001", branch="ece", section="I")
    make_student("22EC002", branch="ece", section="I")
    iyer = make_faculty("EMP3001")
    a = batches.assign_mentor(
        w["head"], w["semester"], master["years"][4], master["ece"], master["sections"]["I"], iyer
    )
    o = a.offering
    batches.sync_enrollments(o)
    ids = enrollment_ids(o, "22EC001", "22EC002")
    batches.create_batch(iyer.user, o, 1, ids, ids[0])


def test_readiness_queries_do_not_grow_with_sections(review_world, master, make_student, make_faculty):
    review = review_world["r1"]
    one, rows = _count(review)
    _second_section(review_world, master, make_student, make_faculty)
    two, rows2 = _count(review)
    assert len(rows2) == len(rows) + 1
    assert two <= one, f"1 Section: {one} queries, 2 Sections: {two}"
    assert two <= 5


def test_review_page_computes_readiness_once(client, review_world, monkeypatch):
    from apps.reviews import section_row

    # The lone Section opens by itself; its own sessions list is a separate read, not the page's readiness.
    monkeypatch.setattr(section_row, "scheduled_detail", lambda *a, **k: {"sessions": [], "reviewers": []})
    w = review_world
    client.force_login(w["head"])
    with CaptureQueriesContext(connection) as q:
        client.get(reverse("reviews:detail", args=[w["r1"].pk]))
    batch_reads = [x for x in q.captured_queries if ' FROM "batches_batch"' in x["sql"]]
    assert len(batch_reads) == 1  # readiness is worked out once per page
