"""A Prime section is one cohort for every branch, and one Batch may mix those branches."""

import pytest
from django.urls import reverse

from apps.academics.models import Section
from apps.batches import services
from apps.batches.models import SectionOffering
from apps.core.permissions import ActionNotAllowed


def test_prime_section_mixes_branches_in_one_batch(semester, master, make_student, make_faculty, head):
    prime = Section.objects.get(code="PI")
    master["sections"]["PI"] = prime
    make_student("22CS201", section="PI", branch="cse")
    make_student("22CS202", section="PI", branch="cse")
    make_student("22EC201", section="PI", branch="ece")
    year = master["years"][4]

    assert [c for c in services.cohorts(semester) if c[2] == prime.pk] == [(year, None, prime.pk, 3)]
    with pytest.raises(ActionNotAllowed, match="Choose a Branch"):
        services.assign_mentor(head, semester, year, None, master["sections"]["II"], make_faculty("EMP3000"))

    mentor = make_faculty("EMP3001")
    offering = services.assign_mentor(head, semester, year, master["cse"], prime, mentor).offering
    assert offering.branch_id is None and str(offering) == "IV Year · Prime I"
    assert services.offering_for(semester, year, master["ece"], prime).pk == offering.pk
    services.sync_enrollments(offering)
    ids = list(offering.enrollments.order_by("student__roll_number").values_list("pk", flat=True))
    assert [e.student.roll_number for e in offering.enrollments.order_by("student__roll_number")] == [
        "22CS201",
        "22CS202",
        "22EC201",
    ]
    batch = services.create_batch(mentor.user, offering, 1, ids, ids[0])
    assert batch.members.count() == 3 and SectionOffering.objects.filter(section=prime).count() == 1


def test_prime_section_is_one_row_on_the_mentors_page(client, semester, master, make_student, make_faculty, head):
    prime = Section.objects.get(code="PI")
    master["sections"]["PI"] = prime
    make_student("22CS201", section="PI", branch="cse")
    make_student("22EC201", section="PI", branch="ece")
    mentor = make_faculty("EMP3001")
    client.force_login(head)
    page = client.get(reverse("batches:mentor_assignment"))
    html = page.content.decode()
    assert page.status_code == 200 and "IV Year · Prime I" in html and "Section PI" not in html

    client.post(
        reverse("batches:mentor_assignment"),
        {"action": "assign", "year": master["years"][4].pk, "branch": "", "section": prime.pk, "faculty": mentor.pk},
    )
    board = client.get(reverse("batches:formation"), follow=True)
    assert board.status_code == 200 and "Prime I" in board.content.decode()
    assert SectionOffering.objects.get(section=prime).branch_id is None
