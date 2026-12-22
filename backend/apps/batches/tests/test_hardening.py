"""Form Batches against real-world edge cases: empty Sections, semesters not started, odd input."""

import pytest
from django.urls import reverse

from apps.batches import services
from apps.batches.models import SectionOffering
from apps.core.permissions import ActionNotAllowed
from conftest import enrollment_ids


@pytest.fixture
def semester_two(head, semester, master, make_faculty, make_student):
    """IV CSE Section II in Semester II (not started): Mentor assigned in advance, students still in semester 7."""
    sem2 = semester.academic_year.semesters.get(semester_no=2)
    make_student("22CS001")
    make_student("22CS002")
    rao = make_faculty("EMP3005")
    assignment = services.assign_mentor(head, sem2, master["years"][4], master["cse"], master["sections"]["II"], rao)
    return {"sem2": sem2, "o": assignment.offering, "mentor": rao.user, "master": master}


# ------------------------------------------------------- an empty Section


def test_empty_section_cannot_be_confirmed(semester, head, master, make_faculty):
    rao = make_faculty("EMP3005")
    offering = services.assign_mentor(
        head, semester, master["years"][4], master["ece"], master["sections"]["I"], rao
    ).offering  # no ECE students at all
    assert "No students are in this Section yet." in services.summary(offering).problems
    with pytest.raises(ActionNotAllowed, match="No students are in this Section yet."):
        services.confirm_formation(rao.user, offering)
    offering.refresh_from_db()
    assert offering.formation_status == SectionOffering.Status.OPEN


# ------------------------------------------ a semester that has not started


def test_no_batches_before_the_semester_starts(semester_two):
    s = semester_two
    assert s["sem2"].status == "CONFIGURATION"
    with pytest.raises(ActionNotAllowed, match="Batch formation opens when Semester II starts."):
        services.confirm_formation(s["mentor"], s["o"])
    s["o"].refresh_from_db()
    assert s["o"].formation_status == SectionOffering.Status.OPEN


def test_board_of_a_semester_not_started_says_when_it_opens(client, semester_two):
    s = semester_two
    client.force_login(s["mentor"])
    html = client.get(reverse("batches:board", args=[s["o"].pk])).content.decode()
    assert "Batch formation opens when Semester II starts." in html
    assert 'class="card" data-picker' not in html and "Confirm Batches</button>" not in html


def test_list_marks_sections_of_a_semester_not_started(client, semester_two, semester, head):
    s = semester_two
    m = s["master"]
    rao = s["mentor"].faculty
    services.assign_mentor(head, semester, m["years"][4], m["cse"], m["sections"]["II"], rao)  # a second Section
    client.force_login(s["mentor"])
    html = client.get(reverse("batches:formation")).content.decode()
    assert "Semester II · Not started" in html and html.count("Not started") == 1


def test_once_the_semester_starts_students_join_and_formation_opens(semester_two):
    s = semester_two
    from apps.academics.models import Student

    s["sem2"].status = "ACTIVE"
    s["sem2"].save()
    Student.objects.filter(roll_number__in=["22CS001", "22CS002"]).update(current_semester_no=8)  # promoted
    services.sync_enrollments(s["o"])
    ids = enrollment_ids(s["o"], "22CS001", "22CS002")
    services.create_batch(s["mentor"], s["o"], 1, ids, ids[0])
    assert services.confirm_formation(s["mentor"], s["o"])


# ------------------------------------------------------------- the board


def test_filter_with_no_match_says_so(client, section):
    client.force_login(section["kumar"])
    html = client.get(reverse("batches:board", args=[section["offering"].pk])).content.decode()
    assert "data-filter-empty>No matches." in html


def test_leader_choice_is_hidden_only_once_the_script_runs(client, section):
    with open("static/css/app.css") as f:
        css = f.read()
    assert ".is-enhanced .pick-row:not(.is-picked) .pick-leader { visibility: hidden; }" in css
    # The picker remains usable in browsers without :has(). Other components can use it.
    assert all(":has(" not in rule for rule in css.split("}") if ".pick-leader" in rule)
    with open("static/js/batch-picker.js") as f:
        assert "classList.add('is-enhanced')" in f.read()


def test_long_names_wrap_without_pushing_the_leader_choice_out(client, section, make_student):
    make_student("22CS050").user.__class__.objects.filter(login_id="22CS050").update(
        full_name="Venkata Satya Sai Lakshmi Narasimha Subrahmanya Varaprasad Chowdary"
    )
    client.force_login(section["kumar"])
    html = client.get(reverse("batches:board", args=[section["offering"].pk])).content.decode()
    assert 'class="pick-name flex-fill d-flex align-items-center gap-2 text-break"' in html
    assert "pick-leader text-nowrap" in html


# ------------------------------------------------------------- Edit Batch


def test_edit_flags_a_member_who_is_no_longer_eligible(client, section):
    o = section["offering"]
    ids = enrollment_ids(o, "22CS001", "22CS002", "22CS003")
    batch = services.create_batch(section["kumar"], o, 1, ids, ids[0])
    section["students"][1].status = "DETAINED"  # 22CS002
    section["students"][1].save()
    services.sync_enrollments(o)
    client.force_login(section["kumar"])
    html = client.get(reverse("batches:edit", args=[batch.pk])).content.decode()
    assert "Ineligible</span>" in html
