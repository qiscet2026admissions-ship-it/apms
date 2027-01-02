import datetime
import io
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Student
from apps.accounts import demo_community, leaders
from apps.accounts.models import User
from apps.batches.models import SectionOffering
from apps.core import roles
from apps.disputes.models import Challenge
from apps.evaluations.models import Evaluation, SubmissionVersion
from apps.notifications.models import Notification
from apps.projects import deliverables, workspace, workspace_sections, workspace_todos
from apps.projects import services as projects
from apps.projects.deliverable_models import DeliverableSubmissionItem
from apps.projects.models import ProgressLog
from apps.results.models import ResultRelease
from apps.years.models import AcademicYear


@pytest.fixture(scope="module")
def demo(django_db_setup, django_db_blocker):
    """One build for the module (it takes a while), rolled back when the module's tests are done."""
    with django_db_blocker.unblock(), override_settings(DEBUG=True, APMS_FEEDBACK_ENABLED=True):
        with transaction.atomic():
            call_command("create_demo_data", verbosity=0, stdout=io.StringIO())
            yield
            transaction.set_rollback(True)


@pytest.fixture
def built(demo, db):
    main = SectionOffering.objects.get(year__year_number=4, branch__code="CSE", section__code="II")
    return {b.number: b for b in main.batches.select_related("project")}


def _row(batch, seq):
    return next(r for r in projects.milestone_rows(batch.project) if r.definition.sequence_no == seq)


def test_one_project_of_each_kind_with_full_and_thin_profiles(built):
    kinds = {n: b.project.project_type for n, b in built.items()}
    assert kinds == {1: "INDUSTRY", 2: "PRODUCT", 3: "APPLICATION", 4: "RESEARCH"}
    for n in (1, 2):
        p = built[n].project
        assert p.abstract and p.technologies and p.keywords and p.repository_url and p.domain_id
    assert built[1].project.industry_partner
    for n in (3, 4):
        p = built[n].project
        assert p.title and p.description and p.objectives and not p.abstract and not p.technologies


def test_each_batch_is_at_its_own_point_mid_semester(built):
    today = timezone.localdate()
    assert _row(built[1], 5).is_approved and _row(built[1], 6).submissions.get().on_time  # sent early
    waiting = _row(built[2], 5).submissions.get()
    assert not _row(built[2], 5).is_approved and (today - timezone.localdate(waiting.submitted_at)).days == 5
    assert _row(built[3], 2).submissions.count() == 2  # returned once, then approved
    assert _row(built[3], 5).milestone_decisions.filter(kind="RETURN").exists()
    late = _row(built[4], 4).submissions.get()
    assert not late.on_time and _row(built[4], 4).is_approved
    overdue = _row(built[4], 5)
    assert not overdue.is_approved and not overdue.submissions.exists()
    assert timezone.localdate(overdue.effective_deadline) == today - datetime.timedelta(days=2)
    assert Challenge.objects.get().project == built[4].project


def test_review_one_released_and_review_two_half_marked(built):
    assert ResultRelease.objects.filter(review__number=1).count() == 6
    assert not ResultRelease.objects.filter(review__number=2).exists()
    marked = Evaluation.objects.filter(review__number=2, status="SUBMITTED")
    assert sorted((e.batch.number, e.kind) for e in marked) == [
        (1, "MENTOR"),
        (1, "REVIEWER"),
        (2, "MENTOR"),
        (3, "REVIEWER"),
    ]


def test_history_carries_past_dates(built):
    hours = ProgressLog.objects.filter(project=built[1].project)
    assert hours.count() >= 8
    assert max(h.created_at for h in hours).date() < timezone.localdate()
    assert SectionOffering.objects.filter(formation_status="LOCKED").count() == 6


def test_people_have_something_waiting(built):
    def kinds(login_id):
        return set(Notification.objects.filter(user__login_id=login_id).values_list("notification_type", flat=True))

    assert {"deliverable.waiting", "reminder.mentor"} <= kinds("EMP1021F")
    assert "dispute.raised" in kinds("EMP1021F")
    assert "reminder.batch" in kinds("22CS109")
    assert "achievement.verified" in kinds("22CS041")


def _stored(record):
    return (Path(settings.PROTECTED_FILE_ROOT) / record.storage_path).read_bytes()


def test_files_are_documents_with_figures(built):
    item = DeliverableSubmissionItem.objects.select_related("file").get(
        name="System design", submission__progress__project=built[2].project
    )
    pdf = _stored(item.file)
    assert pdf.startswith(b"%PDF") and b"Figure 1. System overview" in pdf and b" re" in pdf
    design = SubmissionVersion.objects.select_related("file").get(
        submission__review__number=2, submission__batch=built[1], submission__document__name="Design document"
    )
    pdf = _stored(design.file)
    assert b"Resume Screening Assistant" in pdf and b"/Count 1 " not in pdf  # several pages


def test_the_m6_waiting_for_its_mentor_has_a_youtube_video_and_a_repository_link(built):
    items = {
        item.name: item
        for item in DeliverableSubmissionItem.objects.filter(submission__progress__project=built[1].project)
        if item.submission.progress.definition.sequence_no == 6
    }
    assert items["Test report"].file_id and not items["Test report"].url
    assert items["Demo video"].url.startswith("https://www.youtube.com/watch?v=") and not items["Demo video"].file_id
    assert items["Source code"].url == built[1].project.repository_url


def test_a_resubmission_waits_for_kumar_after_batch_1s_m6(built):
    kumar = built[1].mentor_assignment.faculty.user
    first, second = (row["submission"] for row in deliverables.queue_rows(kumar, built[1].project.semester))
    assert first.progress.project == built[1].project and first.version_no == 1
    assert second.version_no == 2 and second.progress.definition.sequence_no == 5
    old, new = (version.items.get() for version in second.progress.submissions.order_by("version_no"))
    assert old.outcomes.filter(outcome="CORRECTION").exists() and new.file_id != old.file_id
    assert new.file.original_file_name == "implementation-report-revised.pdf"


def test_kumars_batches_have_a_week_in_the_workspace(built):
    first, third = built[1].project, built[3].project
    kumar = built[1].mentor_assignment.faculty.user
    sections = {section.title: section for section in workspace.sections(first)}
    states = workspace_sections.states(first, sections.values())
    found = {title: (states[section.pk]["answered"], states[section.pk]["of"]) for title, section in sections.items()}
    assert found == {
        "Architecture": (2, 2),
        "Technology choices": (1, 1),
        "Testing": (1, 2),
        "Partner feedback": (2, 2),
    }
    assert states[sections["Partner feedback"].pk]["kept"] == 1  # two students wrote the same answer
    architecture = sections["Architecture"]
    assert len(workspace_sections.files(first, [architecture])[architecture.pk]) == 1
    assert workspace.suggested([first]).get().title == "User trials"
    assert third.workspace_questions.get().section == architecture  # Kumar asks Batch 3 one thing more
    size = built[1].members.count()
    assert [(t.text.split()[0], t.is_open, t.waiting, len(t.missing)) for t in workspace_todos.listed(first)] == [
        ("Parse", True, True, 0),
        ("Compare", True, False, 0),
        ("Submit", True, False, size - 2),  # two certificates are in
        ("Ask", True, False, 0),  # the Batch's own
    ]
    assert first.progress_logs.first().next_action.endswith("NPTEL certificate (each student)")
    assert "Technology choices updated" in first.progress_logs.first().work_completed
    assert first.workspace_updates.get(kind="NOTE").files.get().original_file_name.endswith(".png")
    waiting = workspace.open_questions([first, third])
    assert [len(waiting[project.pk]) for project in (first, third)] == [1, 1]
    assert [workspace.unread([project], kumar).count() for project in (first, third)] == [4, 3]


def test_reset_rebuilds_and_without_it_refuses(built, settings):
    settings.DEBUG = True
    with pytest.raises(CommandError):
        call_command("create_demo_data", verbosity=0)
    call_command("create_demo_data", reset=True, verbosity=0, stdout=io.StringIO())
    assert AcademicYear.objects.count() == 1
    assert Challenge.objects.count() == 1
    assert [leaders.holder(role).login_id for role in roles.LEADERS] == ["PRINCIPAL", "CHAIRMAN"]


def test_the_principal_and_the_chairman_sign_in_and_have_something_to_see(built):
    from apps.dashboard import chairman

    for role in roles.LEADERS:
        user = leaders.holder(role)
        assert user.phone and not user.must_change_password
        assert not User.objects.filter(phone=user.phone).exclude(pk=user.pk).exists()  # nobody else's number
        answer = Client().post(reverse("accounts:login"), {"username": user.login_id, "password": "Demo@2026"})
        assert answer.status_code == 302, role
    page = chairman.context()
    assert page["earned"] == [
        (1, "Patent"),
        (1, "Research paper"),
        (2, "Prizes"),
        (2, "Industry-sponsored projects"),
    ]
    assert all(a["opens"] and a["project"] not in a["title"] for a in page["latest"])  # the page names the project
    students = Student.objects.filter(status=Student.Status.ACTIVE)
    never = students.filter(user__last_login=None)
    assert never.filter(roll_number="22CS099").exists()  # the first sign-in that the walkthrough shows
    assert 0 < never.count() < students.count() / 5
    assert [p["title"] for p in page["show"]] == [title for title, _ in demo_community.SHOWN]


def test_refuses_without_debug(db, settings):
    settings.DEBUG = False
    before = AcademicYear.objects.count()
    with pytest.raises(CommandError):
        call_command("create_demo_data", reset=True)
    assert AcademicYear.objects.count() == before


def test_head_of_department_sees_cse_sections_in_three_years_some_needing_attention(built):
    """HoD Sections plan, task 7: tiles that look real for HOD_CSE_ECE, and the walkthrough Mentors unchanged."""
    from apps.batches.hod_scope import resolve_hod_scope
    from apps.batches.models import Batch
    from apps.dashboard import hod

    scope = resolve_hod_scope(User.objects.get(login_id="HOD_CSE_ECE"), {})
    rows = hod.batches(scope)
    lines = {
        (group["year"].year_number, line["label"]): [(t.numeral, t.batches) for t in line["tiles"]]
        for group in hod.section_groups(scope, rows)
        for line in group["lines"]
    }
    assert lines == {
        (2, "CSE"): [("I", 2), ("II", 2), ("III", 2), ("IV", 2)],
        (3, "CSE"): [("I", 2), ("II", 2), ("III", 2), ("IV", 2)],
        (4, "CSE"): [("I", 3), ("II", 4), ("III", 3), ("IV", 2)],
        (4, "ECE"): [("I", 3), ("II", 3), ("III", 3)],
    }
    assert 0 < sum(r.needs_attention for r in rows) < len(rows) / 2
    walkthrough = Batch.objects.filter(mentor_assignment__faculty__employee_id__in=["EMP1088", "EMP1021F"])
    assert set(walkthrough.values_list("offering__year__year_number", "offering__section__code")) == {
        (4, "II"),
        (4, "III"),
    }


def test_every_title_in_the_demo_has_a_brief_of_its_own():
    """The Chairman reads the brief on a project's own page."""
    from apps.accounts.demo_projects import light_profile
    from apps.accounts.demo_story import LOOKALIKES
    from apps.accounts.management.commands.create_demo_titles import TOPICS

    titles = [t for code in ("CSE", "ECE") for t in TOPICS[code] if t not in LOOKALIKES]
    briefs = {t: light_profile(t, "CSE", 1)["brief"] for t in titles}
    for title, brief in briefs.items():
        assert title.lower() not in brief["description"].lower(), title
        assert [line[:3] for line in brief["objectives"].splitlines()] == ["1. ", "2. ", "3. "], title
        assert brief["scope"].endswith("."), title
    assert len({brief["description"] for brief in briefs.values()}) == len(titles)


def test_the_demos_other_projects_have_their_whole_brief(built):
    from apps.projects.models import Project

    others = Project.objects.exclude(title="").exclude(pk__in=[b.project.pk for b in built.values()])
    assert others.count() > 20
    assert not others.filter(description="").exists() and not others.filter(objectives="").exists()
    assert others.filter(scope="").count() == 0
