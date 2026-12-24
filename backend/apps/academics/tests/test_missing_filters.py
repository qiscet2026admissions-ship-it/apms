"""Students and Faculty can be narrowed to records that lack something."""

from urllib.parse import quote

import pytest
from django.urls import reverse

from apps.academics.models import Student
from apps.accounts.models import User
from apps.batches import changes
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.core import roles
from apps.files.models import FileRecord
from conftest import enrollment_ids

STUDENTS, FACULTY = "academics:student_list", "academics:faculty_list"


@pytest.fixture
def admin(client, make_user):
    client.force_login(make_user("EMP0001", roles=[roles.ADMIN]))
    return client


def _rolls(admin, **params):
    page = admin.get(reverse(STUDENTS), {"year": "", "status": "ACTIVE", **params}).context["page"]
    return [s.roll_number for s in page]


def _faculty(admin, **params):
    page = admin.get(reverse(FACULTY), {"status": "ACTIVE", **params}).context["page"]
    return [f.employee_id for f in page]


def test_students_whose_record_lacks_something(admin, make_student):
    done, bare = make_student("22CS001"), make_student("22CS002")
    photo = FileRecord.objects.create(
        area="profile-photos",
        original_file_name="a.jpg",
        stored_file_name="a",
        file_size_bytes=1,
        uploaded_by=done.user,
    )
    User.objects.filter(pk=done.user_id).update(phone="9000000001", email="a@college.edu")
    Student.objects.filter(pk=done.pk).update(photo=photo)
    Student.objects.filter(pk=bare.pk).update(current_section=None)
    make_student("22CS003", status="DETAINED")
    for missing in ("phone", "email", "photo", "section"):
        assert _rolls(admin, missing=missing) == ["22CS002"], missing
    assert _rolls(admin, missing="nonsense") == ["22CS001", "22CS002"]


def test_a_student_without_a_year_counts_as_not_placed(admin, make_student):
    Student.objects.filter(pk=make_student("22CS002").pk).update(current_year=None)
    assert _rolls(admin, missing="section") == ["22CS002"]


def test_faculty_whose_record_lacks_something(admin, make_faculty):
    make_faculty("EMP1001", phone="9000000001", email="a@college.edu")
    make_faculty("EMP1002")
    make_faculty("EMP1003", status="INACTIVE")
    assert _faculty(admin, missing="phone") == ["EMP1002"] == _faculty(admin, missing="email")
    assert _faculty(admin, missing="photo") == ["EMP1001", "EMP1002"]  # faculty have no photo to miss


def test_the_filter_stays_chosen_and_on_the_page_links(admin, make_student, make_faculty):
    make_student("22CS002")
    make_faculty("EMP1002")
    for url in (STUDENTS, FACULTY):
        response = admin.get(reverse(url), {"year": "", "missing": "phone"})
        assert '<option value="phone" selected>No phone number</option>' in response.content.decode()
        assert "missing=phone" in response.context["querystring"]


def test_a_filled_in_record_returns_to_the_same_list(admin, make_student, make_faculty):
    """Fifteen phone numbers are typed one after another, not found again each time."""
    for url, edit, person in (
        (STUDENTS, "academics:student_edit", make_student("22CS002")),
        (FACULTY, "academics:faculty_edit", make_faculty("EMP1002")),
    ):
        listed = f"{reverse(url)}?year=&missing=phone"
        html = admin.get(listed).content.decode()
        link = f"{reverse(edit, args=[person.pk])}?next={quote(listed)}"
        assert f'href="{link}"' in html
        form = admin.get(link).context["form"]
        data = {name: form[name].value() or "" for name in form.fields} | {"phone": "9000000002"}
        response = admin.post(link, data)
        assert response.status_code == 302 and response.url == listed


@pytest.fixture
def finalised(section):
    offering = section["offering"]
    for mentor, number in (("kumar", 1), ("menon", 2)):
        ids = enrollment_ids(offering, *(f"22CS00{n}" for n in range(3 * number - 2, 3 * number + 1)))
        batches.create_batch(section[mentor], offering, number, ids, ids[0])
    for mentor in ("kumar", "menon"):
        batches.confirm_formation(section[mentor], offering)
    offering.refresh_from_db()
    assert offering.formation_status == "FINALISED"
    return offering


def test_students_left_out_of_a_finalised_section(admin, finalised, make_student):
    make_student("22CS050")  # joined after the Batches were finalised
    make_student("22CS051", status="DETAINED")
    make_student("22CS052", section="III")  # no Batches there at all
    make_student("23CS050", year=3, semester=5)
    response = admin.get(reverse(STUDENTS), {"year": "", "status": "ACTIVE", "missing": "batch"})
    assert [s.roll_number for s in response.context["page"]] == ["22CS050"]  # 22CS091 waits in an open Section
    assert f'href="{reverse("batches:board", args=[finalised.pk])}"' in response.content.decode()


def test_a_prime_section_takes_students_of_every_branch(admin, finalised, make_student):
    SectionOffering.objects.filter(pk=finalised.pk).update(branch=None)
    make_student("22EC050", branch="ece")
    assert _rolls(admin, missing="batch") == ["22EC050"]


def test_a_student_removed_as_detained_is_not_left_out(admin, head, finalised):
    """The Batch side already knows why they are out, even while their record still says Active."""
    first, second = finalised.batches.order_by("number")
    changes.request_removal(head, first, enrollment_ids(finalised, "22CS003")[0], "OTHER", "Changed groups")
    changes.request_removal(head, second, enrollment_ids(finalised, "22CS006")[0], "DETAINED")
    assert _rolls(admin, missing="batch") == ["22CS003"]
