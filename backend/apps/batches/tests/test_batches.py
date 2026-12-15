import pytest
from django.urls import reverse

from apps.academics import services as academics
from apps.audit.models import AuditLog
from apps.batches import services
from apps.batches.models import Batch, SectionOffering
from apps.core import roles
from apps.core.permissions import ActionNotAllowed


def enr(offering, *rolls):
    return [offering.enrollments.get(student__roll_number=r).pk for r in rolls]


def test_optional_year_is_left_out_of_project_cohorts(semester, master, make_student):
    make_student("25CS001", year=1, semester=1, section="I")
    make_student("24CS001", year=2, semester=3, section="I")
    names = [year.display_name for year, *_rest in services.cohorts(semester)]
    assert names == ["II Year"]
    year = master["years"][1]
    year.project_required = True
    year.save(update_fields=["project_required"])
    names = [year.display_name for year, *_rest in services.cohorts(semester)]
    assert "I Year" in names and "II Year" in names


def test_only_active_students_of_the_cohort_are_eligible(section):
    rolls = set(section["offering"].enrollments.values_list("student__roll_number", flat=True))
    assert rolls == {f"22CS0{n:02d}" for n in range(1, 7)}
    assert section["offering"].student_semester_no == 7


def test_only_active_mentors_can_be_assigned(head, semester, master, make_faculty):
    reviewer_only = make_faculty("EMP1102", roles=[roles.REVIEWER])
    args = (semester, master["years"][4], master["cse"], master["sections"]["I"])
    with pytest.raises(ActionNotAllowed, match="not an active Mentor"):
        services.assign_mentor(head, *args, reviewer_only)
    retired = make_faculty("EMP0900", status="RETIRED")
    with pytest.raises(ActionNotAllowed):
        services.assign_mentor(head, *args, retired)


def test_mentors_cannot_assign_mentors(section, semester, master):
    with pytest.raises(ActionNotAllowed):
        services.assign_mentor(
            section["kumar"],
            semester,
            master["years"][4],
            master["cse"],
            master["sections"]["I"],
            section["kumar"].faculty,
        )


def test_batch_rules(section):
    o, kumar, menon = section["offering"], section["kumar"], section["menon"]
    one = enr(o, "22CS001")
    with pytest.raises(ActionNotAllowed, match="needs at least 2 students"):
        services.create_batch(kumar, o, 1, one, one[0])
    b1 = services.create_batch(kumar, o, 1, enr(o, "22CS001", "22CS002", "22CS003"), enr(o, "22CS001")[0])
    with pytest.raises(ActionNotAllowed, match="Batch 1 already exists in Section II"):
        services.create_batch(menon, o, 1, enr(o, "22CS004", "22CS005"), enr(o, "22CS004")[0])
    with pytest.raises(ActionNotAllowed, match="22CS003 already belongs to Batch 1"):
        services.create_batch(menon, o, 2, enr(o, "22CS003", "22CS004"), enr(o, "22CS004")[0])
    with pytest.raises(ActionNotAllowed, match="Choose a Batch Leader"):
        services.create_batch(menon, o, 2, enr(o, "22CS004", "22CS005"), None)
    with pytest.raises(ActionNotAllowed, match="only your own Batches"):
        services.update_batch(menon, b1, 1, enr(o, "22CS001", "22CS002"), enr(o, "22CS001")[0])
    assert b1.members.count() == 3


def test_non_mentors_cannot_form_batches(section, make_faculty):
    outsider = make_faculty("EMP2000").user
    o = section["offering"]
    with pytest.raises(ActionNotAllowed, match="not a Mentor of this Section"):
        services.create_batch(outsider, o, 1, enr(o, "22CS001", "22CS002"), enr(o, "22CS001")[0])


def form_all(section):
    o = section["offering"]
    services.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002", "22CS003"), enr(o, "22CS001")[0])
    return services.create_batch(section["menon"], o, 2, enr(o, "22CS004", "22CS005", "22CS006"), enr(o, "22CS004")[0])


def test_finalise_needs_everyone_assigned_and_every_mentor(section):
    o = section["offering"]
    services.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002"), enr(o, "22CS001")[0])
    with pytest.raises(ActionNotAllowed, match="4 eligible students are not in a Batch"):
        services.confirm_formation(section["kumar"], o)
    services.create_batch(
        section["menon"], o, 2, enr(o, "22CS003", "22CS004", "22CS005", "22CS006"), enr(o, "22CS003")[0]
    )
    assert services.confirm_formation(section["kumar"], o) is False
    o.refresh_from_db()
    assert o.formation_status == "OPEN"
    assert services.confirm_formation(section["menon"], o) is True
    o.refresh_from_db()
    assert o.formation_status == "FINALISED"
    assert set(o.batches.values_list("formation_status", flat=True)) == {"FINALISED"}
    assert AuditLog.objects.filter(action_code="batch.finalise").exists()


def test_a_change_clears_earlier_confirmations(section):
    o = section["offering"]
    b2 = form_all(section)
    services.confirm_formation(section["kumar"], o)
    services.update_batch(section["menon"], b2, 2, enr(o, "22CS004", "22CS005", "22CS006"), enr(o, "22CS005")[0])
    assert not o.confirmations.filter(confirmed=True).exists()


def test_reopen_needs_every_mentor_and_stops_at_lock(section, make_user):
    o = section["offering"]
    form_all(section)
    services.confirm_formation(section["kumar"], o)
    services.confirm_formation(section["menon"], o)
    assert services.request_reopen(section["kumar"], o) is False
    o.refresh_from_db()
    assert o.formation_status == "FINALISED"
    with pytest.raises(ActionNotAllowed, match="finalised"):
        services.create_batch(section["kumar"], o, 3, enr(o, "22CS001", "22CS002"), enr(o, "22CS001")[0])
    assert services.request_reopen(section["menon"], o) is True
    o.refresh_from_db()
    assert o.formation_status == "OPEN" and not o.confirmations.filter(confirmed=True).exists()

    services.confirm_formation(section["kumar"], o)
    services.confirm_formation(section["menon"], o)
    services.lock_formation(o)
    o.refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="Review 1 has begun"):
        services.request_reopen(make_user(roles=[roles.ADMIN]), o)


def test_replacing_a_mentor_moves_batches_and_blocks_deactivation(section, head, make_faculty):
    o = section["offering"]
    form_all(section)
    kumar_assignment = o.mentor_assignments.get(faculty__user=section["kumar"])
    admin = section["kumar"].__class__.objects.create_user("EMP0001", "Admin", "x")
    admin.grant_role(roles.ADMIN)
    with pytest.raises(ActionNotAllowed, match="Mentor of IV Year"):
        academics.change_faculty_status(admin, section["kumar"].faculty, "RETIRED")
    with pytest.raises(ActionNotAllowed, match="has Batches"):
        services.remove_mentor(head, kumar_assignment)
    iyer = make_faculty("EMP1200")
    services.replace_mentor(head, kumar_assignment, iyer)
    assert Batch.objects.get(number=1).mentor.employee_id == "EMP1200"
    academics.change_faculty_status(admin, section["kumar"].faculty, "RETIRED")  # no duties left


def test_board_page_flow(client, section):
    o = section["offering"]
    client.force_login(section["kumar"])
    page = client.get(reverse("batches:board", args=[o.pk]))
    assert page.status_code == 200 and "22CS001" in page.content.decode()
    client.post(
        reverse("batches:board", args=[o.pk]),
        {
            "action": "create",
            "number": 4,
            "members": enr(o, "22CS001", "22CS002"),
            "leader": enr(o, "22CS002")[0],
        },
    )
    batch = Batch.objects.get(number=4)
    assert batch.leader.roll_number == "22CS002"
    bad = client.post(
        reverse("batches:board", args=[o.pk]),
        {
            "action": "create",
            "number": 4,
            "members": enr(o, "22CS003", "22CS004"),
            "leader": enr(o, "22CS003")[0],
        },
        follow=True,
    )
    assert "Batch 4 already exists in Section II." in bad.content.decode()


def test_students_and_other_mentors_cannot_open_the_board(client, section, make_faculty):
    o = section["offering"]
    client.force_login(section["students"][0].user)
    assert client.get(reverse("batches:board", args=[o.pk])).status_code == 403
    client.force_login(make_faculty("EMP3000").user)
    assert client.get(reverse("batches:board", args=[o.pk])).status_code == 403


def test_head_assigns_mentors_through_page(client, head, semester, master, make_student, make_faculty):
    make_student("22CS050", section="III")
    das = make_faculty("EMP3001")
    client.force_login(head)
    page = client.get(reverse("batches:mentor_assignment"))
    assert "No Mentor" in page.content.decode()
    client.post(
        reverse("batches:mentor_assignment") + f"?semester={semester.pk}",
        {
            "action": "assign",
            "faculty": das.pk,
            "year": master["years"][4].pk,
            "branch": master["cse"].pk,
            "section": master["sections"]["III"].pk,
        },
    )
    assert SectionOffering.objects.get(section__code="III").mentor_assignments.filter(faculty=das).exists()
