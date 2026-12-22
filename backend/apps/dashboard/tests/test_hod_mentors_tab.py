"""HoD Sections plan, task 5: the Mentors tab, one row per Mentor with a tile for each of their Sections."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.batches.tests.test_hod_phase3_scope import prime_world  # noqa: F401  (fixture)
from apps.core import roles
from apps.dashboard.tests.hod_fixtures import cse_hod  # noqa: F401  (fixture)
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.dashboard.tests.test_hod_sections import _clear

pytestmark = pytest.mark.usefixtures("file_root")


def _people(response):
    return [
        (p["faculty"].employee_id, p["attention"], [(t.label, t.batches, t.attention) for t in p["tiles"]])
        for p in response.context["people"]
    ]


def test_mentors_tab_orders_by_attention_then_name_with_section_tiles(client, run, cse_hod):  # noqa: F811
    kumar = run["kumar"]
    kumar.phone, kumar.email = "+91 98450 12345", "kumar@example.edu"
    kumar.save(update_fields=["phone", "email"])
    _clear(run["b1"], kumar)  # Kumar's Batch is through; Menon's waits for the M1 check
    page(client, cse_hod, roles.HOD)
    response = client.get(reverse("dashboard:hod_mentors"))
    assert _people(response) == [("EMP1090", 1, [("IV · II", 1, 1)]), ("EMP1088", 0, [("IV · II", 1, 0)])]
    html = response.content.decode()
    assert '<h1 class="page-title">Dashboard</h1>' in html and 'aria-current="page" href="/hod/mentors/' in html
    assert "2 Mentors · 1 Batch needs attention" in html
    menon = run["menon"].faculty
    section = reverse("dashboard:hod_section", args=[run["o"].pk])
    assert f'id="mentor-{menon.pk}"' in html and f'href="{section}#mentor-{menon.pk}"' in html
    assert 'href="tel:+91 98450 12345"' in html and "No phone or email recorded" in html


def test_mentor_tiles_count_only_permitted_batches(client, prime_world):  # noqa: F811
    w = prime_world
    page(client, w["hod_a"].user, roles.HOD)
    response = client.get(reverse("dashboard:hod_mentors"))
    # Two branches: tiles name the branch, or Prime. The ME-only Mentor mentors nothing this HoD may see.
    assert _people(response) == [("EMP5001", 2, [("IV Prime I", 2, 2)])]


def test_mentors_tab_has_no_export(client, run, cse_hod):  # noqa: F811
    page(client, cse_hod, roles.HOD)
    response = client.get(reverse("dashboard:hod_mentors"), {"format": "xlsx"})
    assert response.status_code == 200 and response["Content-Type"].startswith("text/html")
    assert not AuditLog.objects.filter(action_code="hod.export").exists()
    assert "format=xlsx" not in response.content.decode()


def test_mentors_tab_queries_do_not_grow_with_batches(client, section, batch, make_student, cse_hod):  # noqa: F811
    from conftest import enrollment_ids

    offering = section["offering"]
    page(client, cse_hod, roles.HOD)
    url = reverse("dashboard:hod_mentors")

    def count():
        with CaptureQueriesContext(connection) as ctx:
            assert client.get(url).status_code == 200
        return len(ctx)

    small = count()
    rolls = [f"22CS0{n}" for n in range(70, 76)]
    for roll in rolls:
        make_student(roll)
    batches.sync_enrollments(offering)
    for n, pair in enumerate((rolls[0:2], rolls[2:4], rolls[4:6]), 2):
        ids = enrollment_ids(offering, *pair)
        batches.create_batch(section["menon"], offering, n, ids, ids[0])
    assert count() <= small + 2
