"""Recent changes on the Admin dashboard: what changed, whose record, who did it and when."""

import ast
import datetime
from pathlib import Path

import pytest
from django.conf import settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.academics import services as academics
from apps.accounts import leaders
from apps.accounts import services as accounts
from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.batches import changes, services
from apps.batches.models import BatchMember
from apps.core import roles
from apps.dashboard import record_changes
from apps.dashboard.tests.hod_fixtures import cse_hod, remove_branches  # noqa: F401
from conftest import enrollment_ids

PASSWORD = "Fresh-Start-2026"


@pytest.fixture
def admin(make_user):
    return make_user("EMP0001", roles=[roles.ADMIN], full_name="Admin Office")


def _lines(**kwargs):
    return [(row["what"], row["whose"], row["who"]) for row in record_changes.recent(**kwargs)]


def _last():
    return _lines(limit=1)[0]


def _at(entry, *moment):
    AuditLog.objects.filter(pk=entry.pk).update(created_at=timezone.make_aware(datetime.datetime(*moment)))


def test_records_passwords_and_roles(admin, master, make_student, make_faculty):
    student, faculty = make_student("22CS001"), make_faculty("EMP1088")
    details = {"full_name": "Tejas N", "email": "", "phone": ""}
    academics.update_student(
        admin, student, year=student.current_year, semester_no=7, section=master["sections"]["I"], **details
    )
    assert _last() == ("Year or Section changed", "22CS001", "Admin Office")
    academics.change_student_status(admin, student, "DETAINED")
    assert _last() == ("Status changed", "22CS001", "Admin Office")
    accounts.reset_password(admin, student.user, PASSWORD)
    assert _last() == ("Password reset", "22CS001", "Admin Office")
    academics.update_faculty(admin, faculty, department=faculty.department, mentor=True, reviewer=False, **details)
    assert _last() == ("Roles changed", "EMP1088", "Admin Office")
    academics.change_faculty_status(admin, faculty, "INACTIVE")
    assert _last() == ("Status changed", "EMP1088", "Admin Office")


def test_batch_membership(admin, head, section):
    offering, kumar = section["offering"], section["kumar"]
    ids = lambda *rolls: enrollment_ids(offering, *rolls)  # noqa: E731
    one = services.create_batch(kumar, offering, 1, ids("22CS001", "22CS002", "22CS003"), ids("22CS001")[0])
    two = services.create_batch(kumar, offering, 2, ids("22CS004", "22CS005"), ids("22CS004")[0])
    changes.transfer_student(kumar, one, two, ids("22CS002")[0], None)
    assert _last() == ("Moved to another Batch", "22CS002", kumar.full_name)
    services.allocate_unassigned(admin, one, ids("22CS006"))
    assert _last() == ("Added to a Batch", "22CS006", "Admin Office")
    changes.request_removal(head, one, ids("22CS003")[0], "WRONG_BATCH")
    assert _last() == ("Removed from a Batch", "22CS003", head.full_name)
    changes.request_addition(head, one, section["students"][2].pk, "Placed again")
    assert _last() == ("Added to a Batch", "22CS003", head.full_name)


def test_mentors_and_coordinators(master, head, section, make_faculty):
    kumar, menon = (section[name].faculty for name in ("kumar", "menon"))
    offering = section["offering"]
    services.remove_mentor(head, offering.mentor_assignments.get(faculty=menon))
    assert _last() == ("Removed from a Section", "EMP1090", head.full_name)
    services.assign_mentor(head, offering.semester, offering.year, offering.branch, offering.section, menon)
    assert _last() == ("Assigned to a Section", "EMP1090", head.full_name)
    services.replace_mentor(head, offering.mentor_assignments.get(faculty=kumar), make_faculty("EMP1200"))
    assert _last() == ("Replaced a Mentor", "EMP1200", head.full_name)
    duty = services.assign_coordinator(head, menon, master["years"][4])
    assert _last() == ("Made Year coordinator", "EMP1090", head.full_name)
    services.remove_coordinator(head, duty)
    assert _last() == ("No longer Year coordinator", "EMP1090", head.full_name)


def test_a_batch_given_to_another_mentor(admin, section, batch):
    target = changes.reassignment_candidates(batch).get(faculty__user=section["menon"])
    change = changes.request_reassignment(section["kumar"], batch, target, "Leave")
    changes.decide_change(admin, change, approve=True)
    assert _last() == ("Took over a Batch", "EMP1090", "Admin Office")


def test_head_and_hod(admin, make_faculty, cse_hod):  # noqa: F811
    assert _last()[:2] == ("Appointed HoD", "HOD_CSE")
    remove_branches(cse_hod)
    assert _last()[:2] == ("HoD branches changed", "HOD_CSE")
    accounts.assign_head(admin, make_faculty("EMP1300", roles=[]).user)
    assert _last() == ("Made Head of Projects", "EMP1300", "Admin Office")


def test_principal_and_chairman(admin):
    login = {"full_name": "Dr. K. Prasad", "login_id": "PRINCIPAL", "phone": "", "password": PASSWORD}
    leaders.give(admin, roles.PRINCIPAL, **login)
    assert _last() == ("Made Principal or Chairman", "PRINCIPAL", "Admin Office")
    leaders.end(admin, roles.PRINCIPAL)
    assert _last() == ("No longer Principal or Chairman", "PRINCIPAL", "Admin Office")


def test_project_work_stays_in_the_audit_log(admin, make_student):
    student = make_student("22CS001")
    for code in (
        "batch.finalise",
        "batch.reopen",
        "batch.remind",
        "milestone.clock_restore",
        "assistant.ask",
        "student.photo",
    ):
        record(admin, code, student)
    assert record_changes.recent() == []


def test_several_in_a_row_by_one_person_share_a_line(admin, make_student, make_faculty):
    for person in (make_student("22CS001"), make_student("22CS002"), make_faculty("EMP1088")):
        accounts.reset_password(admin, person.user, PASSWORD)
    assert _lines() == [("Password reset", "3 people", "Admin Office")]


def test_several_changes_to_one_record_name_it(admin, make_student):
    student = make_student("22CS001")
    for _ in range(3):
        record(admin, "student.placement_change", student)
    assert _lines() == [("Year or Section changed", "22CS001", "Admin Office")]


def test_another_person_kind_or_day_starts_a_new_line(admin, head, make_student, make_faculty):
    student, other = make_student("22CS001"), make_student("22CS002")
    _at(record(admin, "student.status_change", other), 2026, 12, 21, 23, 30)
    _at(record(admin, "student.status_change", student), 2026, 12, 22, 9, 0)
    _at(record(admin, "faculty.status_change", make_faculty("EMP1088")), 2026, 12, 22, 9, 1)
    _at(record(head, "faculty.status_change", make_faculty("EMP1090")), 2026, 12, 22, 9, 2)
    assert _lines() == [
        ("Status changed", "EMP1090", head.full_name),
        ("Status changed", "EMP1088", "Admin Office"),
        ("Status changed", "22CS001", "Admin Office"),
        ("Status changed", "22CS002", "Admin Office"),
    ]


def test_an_import_or_promotion_counts_its_people(admin, make_student):
    record(admin, "student.import", ("student_import", None), new={"count": 240})
    assert _last() == ("Accounts imported", "240 students", "Admin Office")
    record(admin, "faculty.import", ("faculty_import", None), new={"count": 1})
    assert _last() == ("Accounts imported", "1 faculty member", "Admin Office")
    record(admin, "faculty.import", ("faculty_import", None), new={"count": 0})  # nobody was added
    assert len(_lines()) == 2
    academics.promote(admin, [make_student("22CS001", semester=7), make_student("22CS002", semester=8)])
    assert _last() == ("Promoted", "2 students", "Admin Office")


def test_a_change_whose_record_is_gone_still_says_what_and_who(section, batch):
    kumar, offering = section["kumar"], section["offering"]
    ids = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    two = services.create_batch(kumar, offering, 2, ids, ids[0])
    changes.transfer_student(kumar, two, batch, ids[1], None)
    changes.transfer_student(kumar, batch, two, enrollment_ids(offering, "22CS002")[0], None)
    assert _last() == ("Moved to another Batch", "2 students", kumar.full_name)
    BatchMember.objects.filter(enrollment__student__roll_number="22CS005").delete()
    assert _last() == ("Moved to another Batch", "2 students", kumar.full_name)
    entry = AuditLog.objects.filter(action_code="batch.student_transfer").earliest("created_at", "id")
    _at(entry, 2099, 1, 1)  # newest, and on a line of its own
    assert _last() == ("Moved to another Batch", "", kumar.full_name)


def test_a_change_by_the_system(make_student):
    record(None, "student.status_change", make_student("22CS001"))
    assert _last() == ("Status changed", "22CS001", "System")


def test_the_time_today_and_the_date_before_that(admin, head, make_student):
    student = make_student("22CS001")
    now = timezone.make_aware(datetime.datetime(2026, 12, 23, 15, 0))
    _at(record(admin, "student.status_change", student), 2026, 12, 23, 14, 14)
    _at(record(head, "student.status_change", student), 2026, 12, 21, 9, 5)
    _at(record(admin, "student.placement_change", student), 2025, 12, 21, 9, 5)
    assert [row["when"] for row in record_changes.recent(now=now)] == ["14:14", "21 Dec", "21 Dec 2025"]


def test_only_the_last_four_with_no_more_queries_for_more_people(admin, head, make_student):
    students = [make_student(f"22CS0{n:02d}") for n in range(1, 41)]

    def cost():
        with CaptureQueriesContext(connection) as queries:
            assert len(record_changes.recent()) == 4
        return len(queries)

    for n, student in enumerate(students[:6]):
        record((admin, head)[n % 2], "student.status_change", student)
    few = cost()
    for n, student in enumerate(students):
        record((admin, head)[n // 10 % 2], "student.status_change", student)
    assert cost() == few
    assert _last() == ("Status changed", "10 students", head.full_name)


def test_every_change_listed_is_one_the_app_records():
    recorded = set()
    for path in (Path(settings.BASE_DIR) / "apps").rglob("*.py"):
        if "tests" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "record" and len(node.args) > 1:
                recorded.add(getattr(node.args[1], "value", None))
    assert set(record_changes.CHANGES) <= recorded
