import io

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook

from apps.academics import services
from apps.academics.models import Faculty, Section, Student, section_sort_key
from apps.audit.models import AuditLog
from apps.core import roles
from apps.core.permissions import ActionNotAllowed

PW = "Default#2026"


@pytest.fixture
def admin(make_user):
    return make_user("EMP0001", roles=[roles.ADMIN])


# ------------------------------------------------------------ master data


def test_admin_manages_master_data(client, admin, master):
    client.force_login(admin)
    client.post(reverse("academics:master_add", args=["section"]), {"code": "iv", "display_name": "Section IV"})
    assert Section.objects.filter(code="IV").exists()
    response = client.post(reverse("academics:master_add", args=["section"]), {"code": "4", "display_name": "x"})
    assert "Use an uppercase Roman numeral" in response.content.decode()
    branch = master["ece"]
    client.post(reverse("academics:master_toggle", args=["branch", branch.pk]))
    branch.refresh_from_db()
    assert not branch.active
    assert AuditLog.objects.filter(action_code="branch.deactivate").exists()


def test_sections_sort_as_roman_then_prime(db):
    codes = ["V", "PI", "I", "PII", "IV", "VI", "II", "IX", "X", "XI", "PXXXIX", "XX", "PXI"]
    expected = ["I", "II", "IV", "V", "VI", "IX", "X", "XI", "XX", "PI", "PII", "PXI", "PXXXIX"]
    for code in codes:
        Section.objects.get_or_create(code=code, defaults={"display_name": code})
    sections = Section.objects.filter(code__in=codes).in_display_order()
    assert list(sections.values_list("code", flat=True)) == expected
    assert sorted(codes, key=section_sort_key) == expected


def test_prime_sections_are_seeded_and_more_can_be_added(client, admin):
    assert [(s.code, s.display_name, s.label) for s in Section.objects.filter(code__startswith="P")] == [
        ("PI", "Prime I", "Prime I"),
        ("PII", "Prime II", "Prime II"),
    ]
    with pytest.raises(ValidationError):
        Section(code="P", display_name="Prime").full_clean()
    with pytest.raises(ValidationError):
        Section(code="P4", display_name="Prime 4").full_clean()
    client.force_login(admin)
    client.post(reverse("academics:master_add", args=["section"]), {"code": "piii", "display_name": "Prime III"})
    created = Section.objects.get(code="PIII")
    assert created.label == "Prime III" and str(created) == "Prime III"


def test_head_views_but_cannot_change_master_data(client, make_user, master):
    client.force_login(make_user(roles=[roles.HEAD]))
    page = client.get(reverse("academics:master_data"))
    assert page.status_code == 200 and "Add</a>" not in page.content.decode()
    assert client.get(reverse("academics:master_add", args=["department"])).status_code == 403


# --------------------------------------------------------------- students


def test_create_student(admin, master):
    s = services.create_student(
        admin,
        roll_number="22CS041",
        full_name="Priya N",
        branch=master["cse"],
        year=master["years"][4],
        semester_no=7,
        section=master["sections"]["II"],
        password=PW,
    )
    assert s.user.login_id == "22CS041" and s.user.has_role(roles.STUDENT) and s.user.must_change_password
    assert s.placement == "IV Year · Sem I · CSE · Section II"  # stored as course semester 7


@pytest.mark.parametrize(
    ("change", "message"),
    [({"semester_no": 5}, "IV Year has Semester I or II only."), ({"roll_number": "EMP0001"}, "already exists")],
)
def test_create_student_validation(admin, master, change, message):
    data = dict(
        roll_number="22CS042",
        full_name="X",
        branch=master["cse"],
        year=master["years"][4],
        semester_no=7,
        section=master["sections"]["II"],
        password=PW,
    )
    data.update(change)
    with pytest.raises(ValidationError, match=message):
        services.create_student(admin, **data)


def test_branch_is_fixed_and_placement_changes_are_audited(client, admin, make_student, master):
    s = make_student("22CS041")
    client.force_login(admin)
    client.post(
        reverse("academics:student_edit", args=[s.pk]),
        {
            "full_name": "Priya Nair",
            "email": "",
            "phone": "",
            "year": master["years"][4].pk,
            "semester_no": 2,  # Semester II of IV Year
            "section": master["sections"]["III"].pk,
            "branch": master["ece"].pk,
        },
    )
    s.refresh_from_db()
    assert (s.user.full_name, s.current_semester_no, s.current_section.code, s.branch.code) == (
        "Priya Nair",
        8,
        "III",
        "CSE",
    )
    assert AuditLog.objects.filter(action_code="student.placement_change", entity_id=s.pk).exists()


def test_student_status_rules(admin, make_student, master):
    s = make_student("22CS041")
    services.change_student_status(admin, s, "DETAINED")
    assert s.user.is_active  # detained students can still sign in
    services.change_student_status(admin, s, "ACTIVE")
    services.change_student_status(admin, s, "INACTIVE")
    assert not s.user.is_active
    with pytest.raises(ValidationError):  # reactivation needs a fresh placement (BR-40)
        services.change_student_status(admin, s, "ACTIVE")
    services.change_student_status(
        admin, s, "ACTIVE", year=master["years"][3], semester_no=5, section=master["sections"]["I"]
    )
    s.refresh_from_db()
    assert (s.status, s.current_semester_no, s.branch.code, s.user.is_active) == ("ACTIVE", 5, "CSE", True)
    services.change_student_status(admin, s, "DISCONTINUED")
    with pytest.raises(ActionNotAllowed, match="A Discontinued student cannot become Active."):
        services.change_student_status(admin, s, "ACTIVE")


def test_detained_cannot_jump_to_discontinued(admin, make_student):
    s = make_student("22CS041", status="DETAINED")
    with pytest.raises(ActionNotAllowed):
        services.change_student_status(admin, s, "DISCONTINUED")


# ---------------------------------------------------------------- faculty


def test_create_and_edit_faculty_roles(admin, master):
    f = services.create_faculty(
        admin,
        employee_id="EMP2001",
        full_name="Dr. L. Rao",
        department=master["cse_dept"],
        password=PW,
        mentor=True,
        reviewer=False,
    )
    assert f.user.role_codes() == {roles.MENTOR}
    services.update_faculty(
        admin, f, full_name="Dr. L. Rao", email="", phone="", department=master["ece_dept"], mentor=True, reviewer=True
    )
    assert f.user.role_codes() == {roles.MENTOR, roles.REVIEWER} and f.department.code == "ECE"
    assert AuditLog.objects.filter(action_code="user.roles_change").exists()


def test_faculty_with_duties_cannot_leave_active(admin, make_faculty, monkeypatch):
    head = make_faculty("EMP1021", roles=[roles.HEAD])
    with pytest.raises(ActionNotAllowed, match="Head of Projects"):
        services.change_faculty_status(admin, head, "RETIRED")
    mentor = make_faculty("EMP1088")
    monkeypatch.setattr(services, "faculty_duty_checks", [lambda f: ["Mentor of IV CSE II Batch 4"]])
    with pytest.raises(ActionNotAllowed, match="Batch 4"):
        services.change_faculty_status(admin, mentor, "INACTIVE")


def test_faculty_status_controls_sign_in(admin, make_faculty):
    f = make_faculty("EMP1088")
    services.change_faculty_status(admin, f, "INACTIVE")
    assert not f.user.is_active
    services.change_faculty_status(admin, f, "ACTIVE")
    assert f.user.is_active
    services.change_faculty_status(admin, f, "LEFT_INSTITUTION")
    with pytest.raises(ActionNotAllowed):
        services.change_faculty_status(admin, f, "ACTIVE")


# ----------------------------------------------------------------- import


def csv_file(text, name="students.csv"):
    return SimpleUploadedFile(name, text.encode("utf-8"))


def test_import_students_from_csv(client, admin, master):
    client.force_login(admin)
    data = "roll_number,full_name,branch,year,semester,section\n22CS101,Asha,cse,4,1,ii\n22CS102,Bala,CSE,4,2,I\n"
    response = client.post(reverse("academics:import"), {"kind": "students", "file": csv_file(data), "password": PW})
    assert response.status_code == 302
    assert Student.objects.filter(roll_number__in=["22CS101", "22CS102"]).count() == 2
    assert Student.objects.get(roll_number="22CS101").user.must_change_password
    assert Student.objects.get(roll_number="22CS102").placement == "IV Year · Sem II · CSE · Section I"
    assert Student.objects.get(roll_number="22CS102").current_semester_no == 8


def test_any_bad_row_rejects_the_whole_file(client, admin, master, make_student):
    make_student("22CS101")
    client.force_login(admin)
    data = (
        "roll_number,full_name,branch,year,semester,section\n22CS201,Ok,CSE,4,1,II\n"
        "22CS101,Dup,CSE,4,1,II\n22CS202,Bad,MECH,4,7,IX\n"
    )
    response = client.post(reverse("academics:import"), {"kind": "students", "file": csv_file(data), "password": PW})
    html = response.content.decode()
    assert "2 rows need fixing" in html
    assert (
        "22CS101 already exists" in html and "unknown or inactive branch" in html and "semester must be 1 or 2" in html
    )
    assert not Student.objects.filter(roll_number="22CS201").exists()


def test_import_faculty_from_excel(client, admin, master):
    wb = Workbook()
    ws = wb.active
    ws.append(["Employee ID", "Full Name", "Department", "Roles"])
    ws.append(["EMP3001", "Dr. M. Das", "CSE", "Reviewer"])
    ws.append(["EMP3002", "Dr. K. Iyer", "ece", ""])
    buf = io.BytesIO()
    wb.save(buf)
    upload = SimpleUploadedFile("faculty.xlsx", buf.getvalue())
    client.force_login(admin)
    client.post(reverse("academics:import"), {"kind": "faculty", "file": upload, "password": PW})
    das, iyer = Faculty.objects.get(employee_id="EMP3001"), Faculty.objects.get(employee_id="EMP3002")
    assert das.user.role_codes() == {roles.REVIEWER}
    assert iyer.user.role_codes() == {roles.MENTOR, roles.REVIEWER} and iyer.department.code == "ECE"


def test_import_template_download(client, admin):
    client.force_login(admin)
    response = client.get(reverse("academics:import_template", args=["students"]))
    assert response.content.decode().strip() == ",".join(services.STUDENT_COLUMNS)


# -------------------------------------------------------------- promotion


def test_promotion_moves_semester_year_and_passes_out_final(admin, make_student, master):
    sem6, sem7, sem8 = make_student("A", year=3, semester=6), make_student("B"), make_student("C", semester=8)
    result = services.promote(admin, [sem6, sem7, sem8], target_section=master["sections"]["III"])
    for s in (sem6, sem7, sem8):
        s.refresh_from_db()
    assert (sem6.current_year.year_number, sem6.current_semester_no, sem6.current_section.code) == (4, 7, "III")
    assert (sem7.current_year.year_number, sem7.current_semester_no) == (4, 8)
    assert sem8.status == "PASSED_OUT" and not sem8.user.is_active
    assert (result.promoted, result.passed_out) == (["A", "B"], ["C"])
    assert sem6.branch.code == "CSE"
    assert AuditLog.objects.get(action_code="student.promote").new_value["passed_out"] == ["C"]


def test_detained_students_are_listed_but_never_promoted(admin, make_student, master):
    active, detained = make_student("A"), make_student("B", status="DETAINED")
    make_student("C", status="INACTIVE")
    listed = list(services.promotion_candidates(master["cse"], year=master["years"][4]))
    assert listed == [active, detained]
    with pytest.raises(ActionNotAllowed, match="B is Detained"):
        services.promote(admin, [active, detained])
    active.refresh_from_db()
    assert active.current_semester_no == 7  # nothing changed


def test_promotion_page_flow(client, admin, make_student, master):
    s = make_student("22CS041")
    client.force_login(admin)
    page = client.get(reverse("academics:promotion"), {"branch": master["cse"].pk})
    assert "22CS041" in page.content.decode()
    client.post(reverse("academics:promotion"), {"students": [s.pk], "target_section": "", "query": ""})
    s.refresh_from_db()
    assert s.current_semester_no == 8


@pytest.mark.parametrize(
    "name", ["academics:student_list", "academics:faculty_list", "academics:import", "academics:promotion"]
)
def test_only_admin_manages_people(client, make_user, name):
    client.force_login(make_user(roles=[roles.HEAD]))
    assert client.get(reverse(name)).status_code == 403


def test_every_year_has_semester_one_and_two_only(client, admin, make_student, master):
    s = make_student("22CS041", year=4, semester=8)
    assert (s.term, s.placement, s.next_placement) == (2, "IV Year · Sem II · CSE · Section II", None)
    third = make_student("21CS001", year=3, semester=6)
    assert third.next_placement == "IV Year · Sem I"
    assert make_student("22CS042").next_placement == "IV Year · Sem II"

    client.force_login(admin)
    form = client.get(reverse("academics:student_edit", args=[s.pk])).content.decode()
    assert '<option value="2" selected>Semester II</option>' in form and "Semester VIII" not in form
    page = client.get(reverse("academics:student_list")).content.decode()
    assert "VIII" not in page

    # Promotion filter: Semester II of every year, or of one year.
    found = services.promotion_candidates(master["cse"], semester_no=2)
    assert set(found.values_list("roll_number", flat=True)) == {"22CS041", "21CS001"}
    found = services.promotion_candidates(master["cse"], year=master["years"][4], semester_no=2)
    assert list(found.values_list("roll_number", flat=True)) == ["22CS041"]
    page = client.get(reverse("academics:promotion") + f"?branch={master['cse'].pk}").content.decode()
    assert "IV Year · Sem I" in page and "Passed Out" in page


def test_faculty_roles_tag_only_the_exceptions(make_user):
    from apps.academics.views import _role_tags

    assert _role_tags(make_user(roles=[roles.MENTOR, roles.REVIEWER])) == []
    assert _role_tags(make_user(roles=[roles.REVIEWER])) == ["Reviewer only"]
    assert _role_tags(make_user(roles=[roles.MENTOR])) == ["Mentor only"]
    head = _role_tags(make_user(roles=[roles.HEAD]))
    assert len(head) == 1 and "only" not in head[0]
