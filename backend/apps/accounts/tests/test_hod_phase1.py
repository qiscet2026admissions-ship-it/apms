"""Phase 1 tests: HoD role registration, dedicated login enforcement and permission boundaries."""

import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.academics import services as academics
from apps.accounts import services as accounts
from apps.accounts.models import Role, UserRole
from apps.announcements import services as announcements
from apps.assistant import tools as assistant_tools
from apps.assistant.tools import Ctx
from apps.core import permissions, roles
from apps.core.navigation import menu_for
from apps.core.permissions import ActionNotAllowed
from apps.core.updates import feed
from apps.files import services as files
from apps.reviews.models import ReviewSession, SectionPublication, Venue
from apps.years.access import visible_semesters
from apps.years.models import AcademicYear, SemesterProject


def test_hod_role_is_seeded_without_granting_to_existing_users(make_user):
    existing = make_user("EMP0100", roles=[roles.MENTOR, roles.REVIEWER])
    role = Role.objects.get(code=roles.HOD)
    assert role.name == "Head of Department"
    assert roles.LABELS[roles.HOD] == "Head of Department"
    assert roles.HOD in roles.MANUAL_UPDATES
    assert not UserRole.objects.filter(role=role).exists()
    assert existing.role_codes() == {roles.MENTOR, roles.REVIEWER}


@pytest.mark.parametrize("other", [roles.ADMIN, roles.HEAD, roles.MENTOR, roles.REVIEWER, roles.STUDENT])
def test_hod_requires_a_dedicated_login_across_assignment_paths(make_user, other):
    hod_user = make_user(roles=[roles.HOD])
    other_user = make_user(roles=[other])
    hod_role = Role.objects.get(code=roles.HOD)
    other_role = Role.objects.get(code=other)

    with pytest.raises(ActionNotAllowed):
        hod_user.grant_role(other)
    with pytest.raises(ActionNotAllowed):
        other_user.grant_role(roles.HOD)
    with pytest.raises(ActionNotAllowed):
        UserRole.objects.create(user=hod_user, role=other_role)
    with pytest.raises(ActionNotAllowed):
        UserRole.objects.create(user=other_user, role=hod_role)
    with pytest.raises(ActionNotAllowed), transaction.atomic():
        hod_user.roles.add(other_role)
    with pytest.raises(ActionNotAllowed), transaction.atomic():
        hod_role.users.add(other_user)

    hod_user.__dict__.pop("_role_codes", None)
    other_user.__dict__.pop("_role_codes", None)
    assert hod_user.role_codes() == {roles.HOD}
    assert other_user.role_codes() == {other}


def test_assign_head_faculty_edit_and_import_respect_dedicated_hod_and_single_head(client, make_user, make_faculty, master):
    admin = make_user("ADM001", roles=[roles.ADMIN])
    head_one = make_faculty("EMP1001", roles=[roles.HEAD]).user
    head_two = make_faculty("EMP1002", roles=[]).user
    hod_faculty = make_faculty("EMP1003", roles=[roles.HOD])

    # Single Head of Projects rule still holds.
    accounts.assign_head(admin, head_two)
    head_one.__dict__.pop("_role_codes", None)
    head_two.__dict__.pop("_role_codes", None)
    assert head_two.has_role(roles.HEAD) and not head_one.has_role(roles.HEAD)

    # HoD login cannot be made Head of Projects.
    with pytest.raises(ActionNotAllowed):
        accounts.assign_head(admin, hod_faculty.user)
    hod_faculty.user.__dict__.pop("_role_codes", None)
    assert hod_faculty.user.role_codes() == {roles.HOD}
    assert head_two.has_role(roles.HEAD)

    # Faculty edit cannot add Mentor or Reviewer to an HoD login.
    client.force_login(admin)
    page = client.post(
        reverse("academics:faculty_edit", args=[hod_faculty.pk]),
        {
            "full_name": hod_faculty.user.full_name,
            "email": "",
            "phone": "",
            "department": master["cse_dept"].pk,
            "mentor": "on",
        },
    ).content.decode()
    assert "Head of Department login cannot hold any other role" in page
    hod_faculty.user.__dict__.pop("_role_codes", None)
    assert hod_faculty.user.role_codes() == {roles.HOD}

    # Bulk faculty import rejects HOD and HEAD roles.
    for raw_role in ("HOD", "HEAD", "HEAD_PROJECTS", "Mentor, HOD"):
        result = academics.import_faculty(
            admin,
            [{"employee_id": "EMP9999", "full_name": "Dr. Test", "department": "CSE", "roles": raw_role}],
            "Strong#Pass26",
        )
        assert result.created == 0 and result.errors


def test_hod_menu_and_header_hide_restricted_navigation_and_project_search(client, make_user, settings):
    settings.APMS_FEEDBACK_ENABLED = True
    labels = [item["label"] for item in menu_for(roles.HOD, "/")]
    assert labels == [
        "Dashboard",
        "Project Reports",
        "Register events",
        "Saved Projects",
        "Announcements",
        "Search",
        "Help",
        "Feedback",
    ]  # Search: HoD Sections plan; Project Reports: Project Reports plan

    hod = make_user("HOD001", roles=[roles.HOD])
    client.force_login(hod)
    html = client.get("/").content.decode()
    assert '<body class="role-hod">' in html
    assert "Head of Department" in html
    assert 'action="/projects/"' not in html
    assert 'action="/hod/search/"' in html  # the HoD's own scoped search instead


def test_hod_denied_broad_permissions_and_direct_urls(client, make_user, review_world):
    hod = make_user("HOD002", roles=[roles.HOD])
    project = review_world["b1"].project
    review = review_world["r1"]
    semester = review_world["semester"]
    offering = review_world["o"]

    denied_actions = [
        ("ranking.view", None),
        ("ranking.formula", None),
        ("ranking.export", None),
        ("report.project_titles", None),
        ("report.export", None),
        ("report.deliverables", None),
        ("report.users", None),
        ("project.view", project),
        ("progress.view", project),
        ("discussion.view", project),
        ("achievement.report", None),
        ("question.view", None),
        ("question.ask", None),
        ("results.release", review),
        ("batch.remind", None),
        ("mentor.assign", semester),
        ("user.list", None),
        ("user.reset_password", review_world["kumar"]),
        ("user.assign_head", review_world["kumar"]),
        ("audit.view", None),
        ("backup.manage", None),
    ]
    for action, target in denied_actions:
        assert not permissions.can(hod, action, target), action

    client.force_login(hod)
    blocked_urls = [
        reverse("rankings:index"),
        reverse("rankings:index") + "?export=xlsx",
        reverse("rankings:index") + "?export=print",
        reverse("reports:index"),
        reverse("reports:titles"),
        reverse("reports:titles") + "?format=xlsx",
        reverse("reports:titles") + "?format=print",
        reverse("reports:deliverables"),
        reverse("reports:projects", args=[semester.pk]),
        reverse("reports:progress", args=[semester.pk]),
        reverse("reports:mentors", args=[semester.pk]),
        reverse("reports:review", args=[review.pk]),
        reverse("reports:users", args=["faculty"]),
        reverse("projects:list"),
        reverse("projects:list") + "?q=Batch",
        reverse("projects:mine"),
        reverse("projects:detail", args=[project.pk]),
        reverse("projects:inbox"),
        reverse("projects:session"),
        reverse("projects:hours_start"),
        reverse("projects:hours", args=[offering.pk]),
        reverse("batches:formation"),
        reverse("batches:board", args=[offering.pk]),
        reverse("batches:mentor_assignment"),
        reverse("reviews:list"),
        reverse("reviews:detail", args=[review.pk]),
        reverse("reviews:sessions"),
        reverse("reviews:reviewer_assignment"),
        reverse("evaluations:list"),
        reverse("evaluations:progress", args=[review.pk]),
        reverse("evaluations:form", args=[review.pk, review_world["b1"].pk, "mentor"]),
        reverse("disputes:list"),
        reverse("results:release"),
        reverse("results:print", args=[review.pk, project.pk]),
        reverse("achievements:list"),
        reverse("achievements:report", args=["summary"]),
        reverse("questions:list"),
        reverse("questions:list") + "?q=mqtt",
        reverse("questions:tags"),
        reverse("resources:list"),
        reverse("stock:dashboard"),
        reverse("years:list"),
        reverse("years:detail", args=[semester.academic_year_id]),
        reverse("years:semester_setup"),
        reverse("years:semester", args=[semester.pk, "ranking"]),
        reverse("academics:master_data"),
        reverse("academics:student_list"),
        reverse("academics:faculty_list"),
        reverse("accounts:user_list"),
        reverse("audit:log"),
        reverse("core:backups"),
        reverse("dashboard:head_batches"),
        reverse("dashboard:remind"),
    ]
    for url in blocked_urls:
        response = client.get(url)
        assert response.status_code in (403, 404), f"{url} returned {response.status_code}"

    # Existing roles retain access to rankings and project titles.
    for existing_user in (review_world["head"], review_world["kumar"], review_world["shah"].user, review_world["students"][0].user):
        assert permissions.can(existing_user, "ranking.view")
        assert permissions.can(existing_user, "report.project_titles")


def test_hod_updates_assistant_downloads_and_semester_visibility_do_not_leak(
    client, make_user, review_world, file_root
):
    hod = make_user("HOD003", roles=[roles.HOD])
    head = review_world["head"]
    semester = review_world["semester"]
    offering = review_world["o"]
    batch = review_world["b1"]

    # Schedule an upcoming published session and targeted announcements.
    SectionPublication.objects.get_or_create(review=review_world["r1"], offering=offering)
    venue = Venue.objects.create(name="Main Hall")
    future_session = ReviewSession.objects.create(
        review=review_world["r1"],
        offering=offering,
        venue=venue,
        date=timezone.localdate() + datetime.timedelta(days=1),
        start_time=datetime.time(10, 0),
        end_time=datetime.time(11, 0),
    )
    future_session.batches.add(batch)

    ann_all = announcements.save(
        head,
        None,
        title="General notice",
        message="For everyone",
        targets=[("ALL", None, None)],
        new_files=[SimpleUploadedFile("notice.pdf", b"%PDF-1.4 general", "application/pdf")],
    )
    ann_mentors = announcements.save(
        head,
        None,
        title="Mentor-only notice",
        message="Private",
        targets=[("MENTORS", None, None)],
        new_files=[SimpleUploadedFile("mentor.pdf", b"%PDF-1.4 mentor", "application/pdf")],
    )
    submitted_review_file = files.store(
        SimpleUploadedFile("slides.pdf", b"%PDF-1.4 slides", "application/pdf"),
        review_world["students"][0].user,
        "review-files",
    )

    # Updates: no auto-popup, no unscoped sessions, only ALL announcements.
    data = feed(hod, roles.HOD)
    groups = {g["key"]: g for g in data["groups"]}
    assert groups["attention"]["items"] == []
    assert groups["events"]["items"] == []
    assert [i["title"] for i in groups["announcements"]["items"]] == ["General notice"]

    # File downloads: ALL announcement attachment allowed; mentor-only attachment & submitted review file blocked.
    client.force_login(hod)
    public_attachment = ann_all.attachments.get()
    private_attachment = ann_mentors.attachments.get()
    assert client.get(reverse("files:download", args=[public_attachment.pk])).status_code == 200
    assert client.get(reverse("files:download", args=[private_attachment.pk])).status_code == 403
    assert client.get(reverse("files:download", args=[submitted_review_file.pk])).status_code == 403
    assert client.get(reverse("files:view", args=[submitted_review_file.pk])).status_code == 403

    # Assistant tools: marks, rankings and unscoped project lookups are unavailable to HoD.
    ctx = Ctx(hod, roles.HOD)
    exposed = {t["function"]["name"] for t in assistant_tools.schemas(ctx)}
    assert exposed == {"my_tasks", "explain_rule"}
    for forbidden in (
        "results",
        "ranking",
        "find_projects",
        "project_status",
        "review_status",
        "pending_evaluations",
        "college_outcomes",
    ):
        assert "error" in assistant_tools.call(ctx, forbidden, {})
    tasks_out = assistant_tools.call(ctx, "my_tasks", {})
    assert tasks_out["needs_attention"] == [] and tasks_out["upcoming_sessions"] == []
    formula_out = assistant_tools.call(ctx, "explain_rule", {"query": "D-05"})
    assert "D-05" not in {p["id"] for p in formula_out.get("passages", [])}

    # Semester visibility helper: active & completed/read-only of ACTIVE year only (no CONFIGURATION, DRAFT, ARCHIVED).
    sem_two = semester.academic_year.semesters.get(semester_no=2)  # CONFIGURATION
    draft_year = AcademicYear.objects.create(name="2027–28", start_year=2027, end_year=2028, status="DRAFT", created_by=head)
    SemesterProject.objects.create(academic_year=draft_year, semester_no=1, project_no=1, status="CONFIGURATION")
    archived_year = AcademicYear.objects.create(
        name="2025–26", start_year=2025, end_year=2026, status="ARCHIVED", created_by=head
    )
    SemesterProject.objects.create(academic_year=archived_year, semester_no=1, project_no=1, status="READ_ONLY")

    assert list(visible_semesters(hod, SemesterProject.objects.all())) == [semester]
    assert sem_two not in visible_semesters(hod, SemesterProject.objects.all())
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.READ_ONLY)
    SemesterProject.objects.filter(pk=sem_two.pk).update(status=SemesterProject.Status.ACTIVE)
    assert set(visible_semesters(hod, SemesterProject.objects.all())) == {semester, sem_two}
