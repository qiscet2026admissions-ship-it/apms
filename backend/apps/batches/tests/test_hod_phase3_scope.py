"""Phase 3 tests: Central HoD scope resolution, Prime Batch isolation, student transfers, handovers and year lifecycle."""

import datetime

import pytest

from apps.academics.models import Branch, Department, Section
from apps.accounts import services as accounts
from apps.batches import changes as batch_changes
from apps.batches import hod_scope
from apps.batches import services as batches
from apps.batches.models import BatchMember, SectionOffering
from apps.core.permissions import ActionNotAllowed
from apps.reviews import services as reviews
from apps.years import services as years
from apps.years.models import AcademicYear, SemesterProject

PW = "Init#Hod2026"


def _enroll_ids(offering, *rolls):
    return [offering.enrollments.get(student__roll_number=r).pk for r in rolls]


@pytest.fixture
def prime_world(master, semester, head, make_student, make_faculty, make_user):
    """Prime Section PI with Batch 1 (2 CSE + 1 ECE), Batch 2 (2 ECE) and Batch 3 (2 ME), sharing one Mentor."""
    admin = make_user("ADM_P3", roles=["ADMIN"])
    me_dept = Department.objects.create(code="ME", name="Mechanical")
    me_branch = Branch.objects.create(department=me_dept, code="ME", name="Mechanical Engineering")
    master["me_dept"] = me_dept
    master["me"] = me_branch

    prime_section, _ = Section.objects.get_or_create(code="PI", defaults={"display_name": "Section Prime I"})

    # Prime students across CSE, ECE and ME in IV Year Sem I (course semester 7), Section PI.
    s_cs1 = make_student("22CS101", section="I", branch="cse")
    s_cs2 = make_student("22CS102", section="I", branch="cse")
    s_ec1 = make_student("22EC101", section="I", branch="ece")
    s_ec2 = make_student("22EC102", section="I", branch="ece")
    s_ec3 = make_student("22EC103", section="I", branch="ece")
    for st in (s_cs1, s_cs2, s_ec1, s_ec2, s_ec3):
        st.current_section = prime_section
        st.save(update_fields=["current_section"])

    me_students = []
    for roll in ("22ME101", "22ME102", "22ME103"):
        u = make_user(roll, roles=["STUDENT"])
        st = s_cs1.__class__.objects.create(
            user=u,
            roll_number=roll,
            branch=me_branch,
            current_year=master["years"][4],
            current_semester_no=7,
            current_section=prime_section,
            status="ACTIVE",
        )
        me_students.append(st)

    shared_mentor = make_faculty("EMP5001", full_name="Dr. Shared Mentor")
    me_only_mentor = make_faculty("EMP5002", full_name="Dr. ME Mentor")
    hod_fac_a = make_faculty("EMP5010", full_name="Dr. HoD A")
    hod_fac_b = make_faculty("EMP5011", full_name="Dr. HoD B")

    batches.assign_mentor(head, semester, master["years"][4], None, prime_section, shared_mentor)
    batches.assign_mentor(head, semester, master["years"][4], None, prime_section, me_only_mentor)
    prime_offering = SectionOffering.objects.get(semester=semester, section=prime_section)
    batches.sync_enrollments(prime_offering)

    b1 = batches.create_batch(
        shared_mentor.user,
        prime_offering,
        1,
        _enroll_ids(prime_offering, "22CS101", "22CS102", "22EC101"),
        _enroll_ids(prime_offering, "22CS101")[0],
    )
    b2 = batches.create_batch(
        shared_mentor.user,
        prime_offering,
        2,
        _enroll_ids(prime_offering, "22EC102", "22EC103"),
        _enroll_ids(prime_offering, "22EC102")[0],
    )
    b3 = batches.create_batch(
        me_only_mentor.user,
        prime_offering,
        3,
        _enroll_ids(prime_offering, "22ME101", "22ME102", "22ME103"),
        _enroll_ids(prime_offering, "22ME101")[0],
    )

    appt_a = accounts.appoint_hod(
        admin,
        faculty=hod_fac_a,
        login_id="HOD_CSE_ECE",
        initial_password=PW,
        branches=[master["cse"], master["ece"]],
    )
    accounts.password_changed(appt_a.user)

    return {
        "admin": admin,
        "head": head,
        "semester": semester,
        "master": master,
        "prime_offering": prime_offering,
        "b1": b1,
        "b2": b2,
        "b3": b3,
        "shared_mentor": shared_mentor,
        "me_only_mentor": me_only_mentor,
        "hod_a": appt_a,
        "hod_fac_b": hod_fac_b,
        "me_extra": me_students[2],
    }


def test_prime_batch_visibility_student_restriction_and_overlap_counts(prime_world):
    w = prime_world
    hod_user = w["hod_a"].user
    cse, ece = w["master"]["cse"], w["master"]["ece"]
    b1, b2, b3 = w["b1"], w["b2"], w["b3"]

    # 1. Selection = CSE only: Batch 1 visible, only the 2 CSE students visible (ECE student excluded!).
    scope_cse = hod_scope.resolve_hod_scope(hod_user, {"branch": str(cse.pk)})
    assert list(scope_cse.batches_queryset()) == [b1]
    assert [s.roll_number for s in scope_cse.students_queryset(b1)] == ["22CS101", "22CS102"]
    with pytest.raises(ActionNotAllowed):
        scope_cse.require_batch(b2.pk)
    with pytest.raises(ActionNotAllowed):
        scope_cse.require_batch(b3.pk)

    # 2. Selection = ECE only: Batches 1 and 2 visible, only 1 ECE student visible in Batch 1.
    scope_ece = hod_scope.resolve_hod_scope(hod_user, {"branch": str(ece.pk)})
    assert list(scope_ece.batches_queryset().order_by("number")) == [b1, b2]
    assert [s.roll_number for s in scope_ece.students_queryset(b1)] == ["22EC101"]
    assert [s.roll_number for s in scope_ece.students_queryset(b2)] == ["22EC102", "22EC103"]
    with pytest.raises(ActionNotAllowed):
        scope_ece.require_batch(b3.pk)

    # 3. Selection = CSE and ECE (default): Batches 1 and 2 visible; all 3 CSE/ECE students in Batch 1 visible.
    scope_all = hod_scope.resolve_hod_scope(hod_user)
    assert scope_all.all_branches_selected
    assert list(scope_all.batches_queryset().order_by("number")) == [b1, b2]
    assert [s.roll_number for s in scope_all.students_queryset(b1)] == ["22CS101", "22CS102", "22EC101"]

    # Counts: CSE = 1, ECE = 2, overall distinct total = 2, overlap = 1 with explanation note.
    counts = scope_all.branch_counts()
    assert counts["by_branch"] == {cse.pk: 1, ece.pk: 2}
    assert counts["total"] == 2
    assert counts["sum_across_branches"] == 3
    assert counts["overlap_batches"] == 1
    assert "counts under each of its branches and once in Overall" in counts["overlap_note"]

    # Unrelated branch ME student moved into Prime Batch 1 is NEVER exposed to CSE+ECE HoD.
    me_enr = w["prime_offering"].enrollments.get(student=w["me_extra"])
    BatchMember.objects.filter(enrollment=me_enr).update(batch=b1)
    assert [s.roll_number for s in scope_all.students_queryset(b1)] == ["22CS101", "22CS102", "22EC101"]
    part = scope_all.participation_map([b1])[b1.pk]
    assert part.branch_codes == ("CSE", "ECE") and part.has_other_branch_members is True

    # Mentor visibility follows visible Batches only.
    assert list(scope_all.mentors_queryset()) == [w["shared_mentor"]]
    assert scope_all.require_mentor(w["shared_mentor"].pk) == w["shared_mentor"]
    with pytest.raises(ActionNotAllowed):
        scope_all.require_mentor(w["me_only_mentor"].pk)


def test_student_transfer_recalculates_prime_batch_membership_immediately(prime_world):
    w = prime_world
    hod_user = w["hod_a"].user
    cse, ece = w["master"]["cse"], w["master"]["ece"]
    b1, b2 = w["b1"], w["b2"]

    # Finalise Prime Section and transfer 22EC101 from Batch 1 to Batch 2.
    batches.confirm_formation(w["shared_mentor"].user, w["prime_offering"])
    batches.confirm_formation(w["me_only_mentor"].user, w["prime_offering"])
    ec1_enr = w["prime_offering"].enrollments.get(student__roll_number="22EC101")
    batch_changes.transfer_student(w["shared_mentor"].user, b1, b2, ec1_enr.pk, replacement_id=None)

    # Batch 1 now has ONLY CSE students: ECE selection no longer sees Batch 1, and CSE+ECE overlap is now 0!
    scope_ece = hod_scope.resolve_hod_scope(hod_user, {"branch": str(ece.pk)})
    assert list(scope_ece.batches_queryset()) == [b2]
    with pytest.raises(ActionNotAllowed):
        scope_ece.require_batch(b1.pk)

    scope_both = hod_scope.resolve_hod_scope(hod_user)
    counts = scope_both.branch_counts()
    assert counts["by_branch"] == {cse.pk: 1, ece.pk: 1}
    assert counts["total"] == 2
    assert counts["overlap_batches"] == 0
    assert counts["overlap_note"] == ""


def test_year_semester_lifecycle_midyear_handover_saved_links_and_rollover(client, prime_world):
    w = prime_world
    admin, head = w["admin"], w["head"]
    hod_a = w["hod_a"]
    cse, ece, me = w["master"]["cse"], w["master"]["ece"], w["master"]["me"]
    sem1 = w["semester"]
    year = sem1.academic_year
    sem2 = year.semesters.get(semester_no=2)

    # Sem II is currently CONFIGURATION -> excluded and rejected if requested.
    scope = hod_scope.resolve_hod_scope(hod_a.user)
    assert scope.eligible_semesters == (sem1,)
    assert scope.semester == sem1
    with pytest.raises(ActionNotAllowed):
        hod_scope.resolve_hod_scope(hod_a.user, {"semester": sem2.pk})

    # Draft year and Archived year semesters are rejected.
    archived = AcademicYear.objects.create(
        name="2025–26", start_year=2025, end_year=2026, status=AcademicYear.Status.ARCHIVED, created_by=head
    )
    archived_sem = SemesterProject.objects.create(
        academic_year=archived, semester_no=1, project_no=1, status=SemesterProject.Status.READ_ONLY
    )
    with pytest.raises(ActionNotAllowed):
        hod_scope.resolve_hod_scope(hod_a.user, {"semester": archived_sem.pk})

    # Unrelated branch filter is rejected on both service and dashboard URL.
    with pytest.raises(ActionNotAllowed):
        hod_scope.resolve_hod_scope(hod_a.user, {"branch": me.pk})
    client.force_login(hod_a.user)
    assert client.get(f"/?branch={me.pk}").status_code == 403

    # When no active semester exists (Sem I COMPLETED, Sem II still CONFIGURATION), offer the completed semester.
    SemesterProject.objects.filter(pk=sem1.pk).update(status=SemesterProject.Status.COMPLETED)
    completed_scope = hod_scope.resolve_hod_scope(hod_a.user)
    assert completed_scope.semester == sem1 and completed_scope.is_historical_semester

    # Transition to Semester II: Sem I becomes READ_ONLY, Sem II becomes ACTIVE.
    SemesterProject.objects.filter(pk=sem1.pk).update(status=SemesterProject.Status.READ_ONLY)
    SemesterProject.objects.filter(pk=sem2.pk).update(status=SemesterProject.Status.ACTIVE)

    # Create an ordinary CSE Batch in Semester II.
    batches.assign_mentor(head, sem2, w["master"]["years"][4], cse, w["master"]["sections"]["II"], w["shared_mentor"])
    sem2_offering = SectionOffering.objects.get(semester=sem2, branch=cse)
    s1 = w["master"]["cse"].students.get(roll_number="22CS101")
    s2 = w["master"]["cse"].students.get(roll_number="22CS102")
    for st in (s1, s2):
        st.current_semester_no = 8
        st.current_section = w["master"]["sections"]["II"]
        st.save(update_fields=["current_semester_no", "current_section"])
    batches.sync_enrollments(sem2_offering)
    sem2_cse_batch = batches.create_batch(
        w["shared_mentor"].user,
        sem2_offering,
        1,
        _enroll_ids(sem2_offering, "22CS101", "22CS102"),
        _enroll_ids(sem2_offering, "22CS101")[0],
    )

    # Midyear handover: CSE transfers from HoD A to HoD B during Semester II.
    appt_b = accounts.appoint_hod(
        admin,
        faculty=w["hod_fac_b"],
        login_id="HOD_INCOMING_CSE",
        initial_password=PW,
        branches=[cse],
        expected_owners=accounts.branch_owner_map(),
        confirm_transfer=True,
    )
    accounts.password_changed(appt_b.user)

    # Incoming HoD B immediately sees CSE in BOTH Semester II (active) and Semester I (read-only).
    b_sem2 = hod_scope.resolve_hod_scope(appt_b.user)
    assert b_sem2.semester == sem2
    assert list(b_sem2.batches_queryset()) == [sem2_cse_batch]
    b_sem1 = hod_scope.resolve_hod_scope(appt_b.user, {"semester": sem1.pk})
    assert list(b_sem1.batches_queryset()) == [w["b1"]]
    assert [s.roll_number for s in b_sem1.students_queryset(w["b1"])] == ["22CS101", "22CS102"]

    # Outgoing HoD A immediately loses CSE in existing session & saved links, while keeping ECE.
    assert client.get(f"/?branch={cse.pk}").status_code == 403
    with pytest.raises(ActionNotAllowed):
        hod_scope.resolve_hod_scope(hod_a.user, {"branch": cse.pk})
    a_sem2 = hod_scope.resolve_hod_scope(hod_a.user)
    assert [b.code for b in a_sem2.selected_branches] == ["ECE"]
    assert list(a_sem2.batches_queryset()) == []
    a_sem1 = hod_scope.resolve_hod_scope(hod_a.user, {"semester": sem1.pk})
    assert [s.roll_number for s in a_sem1.students_queryset(w["b1"])] == ["22EC101"]

    # Year rollover: archive 2026–27 (no active year yet -> empty scope, zero fallback to archive).
    AcademicYear.objects.filter(pk=year.pk).update(status=AcademicYear.Status.ARCHIVED)
    no_year_scope = hod_scope.resolve_hod_scope(appt_b.user)
    assert no_year_scope.academic_year is None and no_year_scope.semester is None
    assert list(no_year_scope.batches_queryset()) == []
    with pytest.raises(ActionNotAllowed):
        hod_scope.resolve_hod_scope(appt_b.user, {"semester": sem2.pk})

    # Activate 2027–28: appointment persists, previous year's Batch stays inaccessible.
    next_year = years.create_year(head, 2027)
    next_sem1 = next_year.semesters.get(semester_no=1)
    years.replace_milestones(head, next_sem1, [("M1", datetime.date(2027, 8, 10), "")])
    years.save_final_submission(head, next_sem1, datetime.date(2027, 11, 30), [("Report", True)])
    years.set_ranking_weights(head, next_sem1, 60, 20, 20)
    reviews.apply_preset(head, next_sem1, "agreed-2026")
    years.activate_year(head, next_year)

    rollover_scope = hod_scope.resolve_hod_scope(appt_b.user)
    assert rollover_scope.academic_year == next_year
    assert [b.code for b in rollover_scope.assigned_branches] == ["CSE"]
    with pytest.raises(ActionNotAllowed):
        rollover_scope.require_batch(sem2_cse_batch.pk)


def test_empty_assignment_and_bulk_participation_query_count(
    client, prime_world, django_assert_max_num_queries
):
    w = prime_world
    hod_a = w["hod_a"]

    scope = hod_scope.resolve_hod_scope(hod_a.user)
    # Bulk participation map uses at most 2 queries regardless of Batch count.
    with django_assert_max_num_queries(2):
        part = scope.participation_map()
    assert set(part) == {w["b1"].pk, w["b2"].pk}

    # Removing all branches leaves zero access and rejects saved filter links.
    cse_pk = w["master"]["cse"].pk
    accounts.update_hod_branches(
        w["admin"], hod_a, branches=[], expected_owners=accounts.branch_owner_map()
    )
    with pytest.raises(ActionNotAllowed):
        hod_scope.resolve_hod_scope(hod_a.user, require_access=True)
    shell_scope = hod_scope.resolve_hod_scope(hod_a.user, require_access=False)
    assert not shell_scope.access_allowed
    assert list(shell_scope.batches_queryset()) == []
    assert list(shell_scope.members_queryset()) == []

    client.force_login(hod_a.user)
    assert client.get(f"/?branch={cse_pk}").status_code == 403
