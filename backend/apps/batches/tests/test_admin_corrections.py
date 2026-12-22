"""Admin corrections: identifiers, status, Head of Department login, Mentor, Leader and moves."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.academics import account_corrections
from apps.academics import services as academics
from apps.academics.models import Faculty, Section, Student
from apps.accounts import services as accounts
from apps.accounts.models import HodAppointment
from apps.audit.models import AuditLog
from apps.batches import admin_corrections, changes, services
from apps.batches.models import BatchChangeRequest, BatchConfirmation, SectionOffering, StudentEnrollment
from apps.core import roles
from apps.core.navigation import menu_for
from apps.core.permissions import ActionNotAllowed
from apps.evaluations import services as evaluations
from apps.evaluations.models import ReviewSeat
from apps.notifications.models import Notification
from apps.results.models import ResultRelease
from conftest import enrollment_ids, full_marks, service_marks


def test_admin_menu_opens_academic_operations_as_one_entry():
    menu = menu_for(roles.ADMIN, "/batches/")
    entry = next(item for item in menu if item["label"] == "Academic operations")
    assert [child["label"] for child in entry["children"]] == [
        "Semester Setup",
        "Mentors",
        "Coordinators",
        "Batches",
        "Projects",
        "Reviews & Rubrics",
        "Sessions",
        "Reviewers",
        "Results",
        "Issues",
        "Rankings",
    ]
    assert [child["group"] for child in entry["children"] if child["label"] == "Batches"] == ["Batches and projects"]
    assert entry["active"]
    assert next(child for child in entry["children"] if child["label"] == "Batches")["current"] == "page"


def test_admin_sidebar_shows_the_groups(client, make_user):
    client.force_login(make_user(roles=[roles.ADMIN], must_change_password=False))
    html = client.get("/").content.decode()
    assert "Academic operations" in html
    assert "Semester Setup" in html and "Batches and projects" in html and "Follow up" in html
    assert 'href="/batches/"' in html and 'href="/rankings/"' in html


def test_roll_number_and_sign_in_change_together(make_user, make_student):
    admin = make_user(roles=[roles.ADMIN])
    student = make_student("22CS041")
    account_corrections.correct_roll(admin, student, "22CS099", "Wrong roll on the admission form", "22CS041")
    student.refresh_from_db()
    student.user.refresh_from_db()
    assert student.roll_number == "22CS099" and student.user.login_id == "22CS099"
    assert student.user.check_password("pass-12345")
    note = Notification.objects.get(user=student.user)
    assert note.title == "Your sign-in ID is now 22CS099."
    assert "admission" not in note.title and "admission" not in note.message
    audit = AuditLog.objects.get(action_code="student.correct_roll")
    assert audit.new_value["reason"] == "Wrong roll on the admission form"
    other = make_student("22CS077")
    with pytest.raises(ActionNotAllowed, match="already matches"):
        account_corrections.correct_roll(admin, student, "22CS077", "Taken", "22CS099")
    other.refresh_from_db()
    assert other.roll_number == "22CS077"


def test_employee_id_leaves_the_head_of_department_login(make_user, make_faculty, master):
    admin = make_user(roles=[roles.ADMIN])
    faculty = make_faculty("EMP2001")
    appointment = accounts.appoint_hod(
        admin, faculty=faculty, login_id="HOD_CSE", initial_password="Init#Hod2026", branches=[master["cse"]]
    )
    account_corrections.correct_employee_id(admin, faculty, "EMP2099", "Joined under the wrong ID", "EMP2001")
    faculty.refresh_from_db()
    appointment.user.refresh_from_db()
    assert faculty.employee_id == "EMP2099" and faculty.user.login_id == "EMP2099"
    assert appointment.user.login_id == "HOD_CSE"


def test_mistaken_final_status_restores_sign_in_without_duties(make_user, make_student, make_faculty):
    admin = make_user(roles=[roles.ADMIN])
    student = make_student("22CS041")
    academics.change_student_status(admin, student, Student.Status.PASSED_OUT)
    student.user.refresh_from_db()
    assert not student.user.is_active
    account_corrections.reverse_student_status(
        admin, student, "Marked Passed Out by mistake", Student.Status.PASSED_OUT
    )
    student.refresh_from_db()
    student.user.refresh_from_db()
    assert student.status == "ACTIVE" and student.user.is_active
    assert student.current_section.code == "II"

    faculty = make_faculty("EMP2001")
    academics.change_faculty_status(admin, faculty, Faculty.Status.RETIRED)
    account_corrections.reverse_faculty_status(admin, faculty, "Retirement was entered for the wrong person", "RETIRED")
    faculty.refresh_from_db()
    faculty.user.refresh_from_db()
    assert faculty.status == "ACTIVE" and faculty.user.is_active


def test_head_of_department_login_is_enabled_without_a_new_account(make_user, make_faculty, master):
    admin = make_user(roles=[roles.ADMIN])
    faculty = make_faculty("EMP2001")
    appointment = accounts.appoint_hod(
        admin, faculty=faculty, login_id="HOD_CSE", initial_password="Init#Hod2026", branches=[master["cse"]]
    )
    appointment.user.is_active = False
    appointment.user.save(update_fields=["is_active"])
    owners = accounts.branch_owner_map([master["cse"]])
    account_corrections.restore_hod_login(admin, faculty, [master["cse"]], owners, "Login stayed disabled after return")
    appointment.user.refresh_from_db()
    assert appointment.user.is_active and appointment.user.login_id == "HOD_CSE"
    assert HodAppointment.objects.filter(faculty=faculty).count() == 1
    assert Notification.objects.filter(
        user=appointment.user, title__startswith="Your Head of Department sign-in"
    ).exists()


def test_preview_rejects_a_stale_roll(client, make_user, make_student):
    admin = make_user(roles=[roles.ADMIN])
    student = make_student("22CS041")
    client.force_login(admin)
    url = reverse("academics:student_roll", args=[student.pk])
    preview = client.post(url, {"roll_number": "22CS099", "reason": "Wrong roll"})
    assert preview.status_code == 200 and "22CS099" in preview.content.decode()
    student.roll_number = "22CS050"
    student.save(update_fields=["roll_number"])
    token = preview.content.decode().split('name="token" value="')[1].split('"')[0]
    again = client.post(url, {"step": "apply", "roll_number": "22CS099", "reason": "Wrong roll", "token": token})
    assert again.status_code == 200 and "This record changed" in again.content.decode()
    student.refresh_from_db()
    assert student.roll_number == "22CS050"


def test_admin_changes_one_batch_mentor_and_leader(section, batch, make_user):
    admin = make_user(roles=[roles.ADMIN])
    offering = section["offering"]
    kumar = offering.mentor_assignments.get(faculty__user=section["kumar"])
    BatchConfirmation.objects.create(
        offering=offering, mentor_assignment=kumar, confirmed=True, confirmed_at=timezone.now()
    )
    menon = offering.mentor_assignments.get(faculty__user=section["menon"])
    admin_corrections.admin_reassign_mentor(admin, batch, menon, "Kumar left this Batch", batch.mentor_assignment_id)
    batch.refresh_from_db()
    assert batch.mentor_assignment_id == menon.pk
    assert offering.confirmations.get(mentor_assignment__faculty__user=section["kumar"]).confirmed
    leader = enrollment_ids(offering, "22CS002")[0]
    admin_corrections.admin_set_leader(admin, batch, leader, "The Leader asked to step down", batch.leader_id)
    batch.refresh_from_db()
    offering.refresh_from_db()
    assert batch.leader.roll_number == "22CS002"
    assert offering.formation_status == "OPEN"
    assert offering.confirmations.get(mentor_assignment__faculty__user=section["kumar"]).confirmed


def test_move_before_a_session_follows_the_destination_and_mentor_moves_do_not_pin(section, batch, make_user):
    admin = make_user(roles=[roles.ADMIN])
    offering = section["offering"]
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["kumar"], offering, 2, members, members[0])
    moved = enrollment_ids(offering, "22CS002")[0]
    admin_corrections.admin_move_student(admin, batch, target, moved, None, "Placed in the wrong Batch")
    assert not ReviewSeat.objects.exists()
    assert target.members.filter(enrollment_id=moved).exists()
    changes.transfer_student(section["kumar"], target, batch, moved, None)
    assert not ReviewSeat.objects.exists()
    assert batch.members.filter(enrollment_id=moved).exists()


def test_move_after_a_session_keeps_the_original_review(
    client, review_world, make_user, make_student, make_faculty, master, semester, head
):
    admin = make_user(roles=[roles.ADMIN])
    world = review_world
    student = world["students"][1]
    enrollment = world["o"].enrollments.get(student=student)
    mentor_ev = evaluations.get_or_start(world["kumar"], world["r1"], world["b1"], "MENTOR")
    reviewer_ev = evaluations.get_or_start(world["shah"].user, world["r1"], world["b1"], "REVIEWER")
    evaluations.submit(world["kumar"], mentor_ev, service_marks(mentor_ev), [])
    evaluations.submit(world["shah"].user, reviewer_ev, service_marks(reviewer_ev), [])
    admin_corrections.admin_move_student(
        admin, world["b1"], world["b2"], enrollment.pk, None, "Section II was the admission section"
    )
    seat = ReviewSeat.objects.get(student=student, review=world["r1"])
    assert seat.batch_id == world["b1"].pk
    mentor_ev.refresh_from_db()
    assert student.pk in {row.member.enrollment.student_id for row in evaluations.student_scores(mentor_ev)}
    dest = evaluations.get_or_start(world["menon"], world["r1"], world["b2"], "MENTOR")
    assert student.pk not in {row.member.enrollment.student_id for row in evaluations.student_scores(dest)}

    others = [make_student(f"22CS3{n}", section="III") for n in (1, 2)]
    mentor = make_faculty("EMP3002")
    services.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["III"], mentor)
    offering = SectionOffering.objects.get(section=master["sections"]["III"], semester=semester)
    services.sync_enrollments(offering)
    ids = enrollment_ids(offering, others[0].roll_number, others[1].roll_number)
    third = services.create_batch(mentor.user, offering, 1, ids, ids[0])
    moved = world["b2"].members.get(enrollment__student=student)
    admin_corrections.admin_move_student(admin, world["b2"], third, moved.enrollment_id, None, "Moved on again")
    seat.refresh_from_db()
    assert seat.batch_id == world["b1"].pk
    ResultRelease.objects.create(review=world["r1"], offering=world["o"], released_by=admin)
    client.force_login(student.user)
    page = client.get(reverse("projects:detail", args=[third.project.pk]) + "?tab=results")
    assert page.status_code == 200
    html = page.content.decode()
    assert "Marked with" in html and "Batch 1" in html


def test_admin_only_submit_returns_to_review_progress(client, review_world, make_user):
    admin = make_user("EMP9001", roles=[roles.ADMIN])
    world = review_world
    ev = evaluations.get_or_start(admin, world["r1"], world["b1"], "MENTOR")
    client.force_login(admin)
    response = client.post(
        reverse("evaluations:form", args=[world["r1"].pk, world["b1"].pk, "mentor"]),
        {"action": "submit", **full_marks(ev)},
        follow=True,
    )
    assert response.request["PATH_INFO"] == reverse("evaluations:progress", args=[world["r1"].pk])
    assert "Evaluation submitted and locked." in response.content.decode()


def test_cross_section_move_updates_section_and_keeps_two_students(
    section, batch, make_user, make_student, make_faculty, master, semester, head
):
    admin = make_user(roles=[roles.ADMIN])
    others = [make_student(f"22CS2{n}", section="III") for n in (1, 2)]
    mentor = make_faculty("EMP3003")
    services.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["III"], mentor)
    offering = SectionOffering.objects.get(section=master["sections"]["III"], semester=semester)
    services.sync_enrollments(offering)
    ids = enrollment_ids(offering, others[0].roll_number, others[1].roll_number)
    target = services.create_batch(mentor.user, offering, 1, ids, ids[0])
    moved = enrollment_ids(section["offering"], "22CS002")[0]
    admin_corrections.admin_move_student(admin, batch, target, moved, None, "Section III is the right class")
    student = Student.objects.get(roll_number="22CS002")
    assert student.current_section_id == master["sections"]["III"].pk
    assert student.branch_id == master["cse"].pk
    assert batch.members.count() == 2 and target.members.filter(enrollment__student=student).exists()
    assert Section.objects.filter(pk=student.current_section_id).exists()


def test_empty_reason_and_closed_project_are_refused(section, batch, make_user):
    admin = make_user(roles=[roles.ADMIN])
    offering = section["offering"]
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["menon"], offering, 2, members, members[0])
    moved = enrollment_ids(offering, "22CS002")[0]
    with pytest.raises(ActionNotAllowed, match="reason"):
        admin_corrections.admin_move_student(admin, batch, target, moved, None, "  ")
    batch.project.status = "COMPLETED"
    batch.project.save(update_fields=["status"])
    with pytest.raises(ActionNotAllowed, match="closed project"):
        admin_corrections.admin_move_student(admin, batch, target, moved, None, "Too late")


def test_future_session_does_not_keep_the_original_batch(review_world, make_user):
    admin = make_user(roles=[roles.ADMIN])
    world = review_world
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    world["session"].date = tomorrow
    world["session"].save(update_fields=["date"])
    student = world["students"][1]
    enrollment = world["o"].enrollments.get(student=student)
    admin_corrections.admin_move_student(admin, world["b1"], world["b2"], enrollment.pk, None, "Before the sitting")
    assert not ReviewSeat.objects.filter(student=student).exists()
    assert world["b2"].members.filter(enrollment__student=student).exists()


def test_a_rescheduled_session_keeps_the_original_review(review_world, make_user):
    admin = make_user(roles=[roles.ADMIN])
    world = review_world
    student = world["students"][1]
    enrollment = world["o"].enrollments.get(student=student)
    admin_corrections.admin_move_student(admin, world["b1"], world["b2"], enrollment.pk, None, "After the sitting")
    world["session"].date = timezone.localdate() + datetime.timedelta(days=2)
    world["session"].save(update_fields=["date"])
    admin_corrections.admin_move_student(admin, world["b2"], world["b1"], enrollment.pk, None, "Moved back")
    assert ReviewSeat.objects.get(student=student, review=world["r1"]).batch_id == world["b1"].pk


def test_a_student_who_is_not_active_cannot_move(section, batch, make_user):
    admin = make_user(roles=[roles.ADMIN])
    offering = section["offering"]
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["menon"], offering, 2, members, members[0])
    student = Student.objects.get(roll_number="22CS002")
    student.status = Student.Status.PASSED_OUT
    student.save(update_fields=["status"])
    moved = enrollment_ids(offering, "22CS002")[0]
    with pytest.raises(ActionNotAllowed, match="Passed Out"):
        admin_corrections.admin_move_student(admin, batch, target, moved, None, "Should stay")
    assert batch.members.filter(enrollment_id=moved).exists()


def test_cross_section_move_reuses_a_spare_enrolment(
    section, batch, make_user, make_student, make_faculty, master, semester, head
):
    admin = make_user(roles=[roles.ADMIN])
    others = [make_student(f"22CS4{n}", section="III") for n in (1, 2)]
    mentor = make_faculty("EMP3004")
    services.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["III"], mentor)
    offering = SectionOffering.objects.get(section=master["sections"]["III"], semester=semester)
    services.sync_enrollments(offering)
    ids = enrollment_ids(offering, others[0].roll_number, others[1].roll_number)
    target = services.create_batch(mentor.user, offering, 1, ids, ids[0])
    student = Student.objects.get(roll_number="22CS002")
    spare = StudentEnrollment.objects.create(
        student=student, offering=offering, eligibility=StudentEnrollment.Eligibility.INELIGIBLE
    )
    kept = BatchChangeRequest.objects.create(
        offering=offering,
        kind=BatchChangeRequest.Kind.TRANSFER,
        status=BatchChangeRequest.Status.APPROVED,
        batch=target,
        batch_number=target.number,
        outgoing=target.mentor_assignment,
        incoming=target.mentor_assignment,
        enrollment=spare,
        reason="An earlier request",
    )
    moved = enrollment_ids(section["offering"], "22CS002")[0]
    admin_corrections.admin_move_student(admin, batch, target, moved, None, "Section III is the class")
    assert target.members.get(enrollment__student=student).enrollment_id == spare.pk
    spare.refresh_from_db()
    assert spare.eligibility == StudentEnrollment.Eligibility.ELIGIBLE
    assert StudentEnrollment.objects.get(pk=moved).eligibility == StudentEnrollment.Eligibility.INELIGIBLE
    assert BatchChangeRequest.objects.filter(pk=kept.pk, enrollment=spare).exists()
