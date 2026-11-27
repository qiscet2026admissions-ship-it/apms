"""Fixes from the whole-feature review: access, orphan rule, reports, duplicates and Excel output."""

import datetime
import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.academics.models import Student
from apps.achievements import services
from apps.achievements.models import Achievement
from apps.achievements.views import project_achievements_tab
from apps.batches import services as batches
from apps.batches.models import MentorAssignment
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.notifications.models import Notification
from apps.projects.models import Project
from apps.reports import excel
from apps.years.models import AcademicYear

pytestmark = pytest.mark.django_db

A = Achievement


def _student(roll="22CS001"):
    return Student.objects.get(roll_number=roll)


def _data(**extra):
    data = {
        "kind": A.Kind.OTHER,
        "title": "Hackathon",
        "achieved_on": datetime.date(2026, 9, 1),
        "proof_url": "https://x.org/p",
    }
    data.update(extra)
    return data


def _project_item(batch, roll="22CS001", **extra):
    s = _student(roll)
    return services.submit(s.user, _data(**extra), [s], project=batch.project)


def _verified(head, students, title="Item", **extra):
    a = A.objects.create(
        kind=extra.pop("kind", A.Kind.OTHER),
        scope=A.Scope.PERSONAL,
        status=A.Status.VERIFIED,
        academic_year=AcademicYear.objects.get(),
        title=title,
        achieved_on=datetime.date(2026, 9, 1),
        proof_url="https://x.org/p",
        submitted_by=head,
        decided_by=head,
        decided_at=timezone.now(),
        **extra,
    )
    a.students.set(students)
    return a


def _report(client, user, slug, **params):
    client.force_login(user)
    return client.get(reverse("achievements:report", args=[slug]), params)


# 1. A Batch whose project has an achievement keeps its project work.


def test_batch_with_an_achievement_cannot_be_deleted(section, batch):
    _project_item(batch)
    with pytest.raises(ActionNotAllowed, match="already has project work"):
        batches.delete_batch(section["kumar"], batch)


# 2. Whoever sees an achievement in a list can open it.


def test_project_viewers_open_a_verified_project_achievement_and_its_proof(client, section, batch, file_root):
    s = _student()
    upload = SimpleUploadedFile("proof.pdf", b"%PDF-1.4 x", content_type="application/pdf")
    a = services.submit(s.user, _data(proof_url=""), [s], proof_file=upload, project=batch.project)
    pending = _project_item(batch, title="Pending")
    services.verify(section["kumar"], a)
    detail = reverse("achievements:detail", args=[a.pk])
    proof = reverse("files:download", args=[a.proof_file_id])
    # A Batch member who is not credited, and another Mentor of the Section (a project viewer).
    for user in (_student("22CS002").user, section["menon"]):
        client.force_login(user)
        assert client.get(detail).status_code == 200
        assert client.get(proof).status_code == 200
    client.force_login(_student("22CS002").user)
    assert client.get(reverse("achievements:detail", args=[pending.pk])).status_code == 403
    client.force_login(_student("22CS005").user)
    assert client.get(detail).status_code == 403


def test_mentor_opens_a_showcase_item_verified_by_someone_else(client, section, batch, head):
    a = _verified(head, [_student()])
    client.force_login(section["kumar"])
    assert client.get(reverse("achievements:detail", args=[a.pk])).status_code == 200


def test_former_mentor_gets_no_batch_report_link(section, batch):
    MentorAssignment.objects.filter(faculty__user=section["kumar"]).update(active=False)
    request = RequestFactory().get("/")
    request.user = section["kumar"]
    project = Project.objects.get(pk=batch.project.pk)
    assert project_achievements_tab(request, project)["batch_report_link"] == ""


# 3. Mentor-wise and Batch reports show verified items only.


@pytest.mark.parametrize("slug", ["mentor-wise", "batch"])
def test_mentor_reports_ignore_the_status_filter(client, section, batch, slug):
    _project_item(batch, title="Pending")
    response = _report(client, section["kumar"], slug, status="SUBMITTED")
    assert response.context["rows"] == []


# 4. Archived years take no new achievements.


def _archive(batch):
    AcademicYear.objects.filter(pk=batch.offering.semester.academic_year_id).update(status="ARCHIVED")


def test_submit_into_an_archived_year_is_refused(section, batch):
    _archive(batch)
    with pytest.raises(ActionNotAllowed, match="This academic year is archived."):
        _project_item(batch)


def test_record_form_lists_only_projects_of_the_active_year(client, section, batch):
    client.force_login(_student().user)
    assert list(client.get(reverse("achievements:new")).context["projects"]) == [batch.project]
    _archive(batch)
    assert list(client.get(reverse("achievements:new")).context["projects"]) == []


# 5. Project-scope duplicates also match the credited students' records.


def test_project_duplicate_matches_a_credited_students_record(section, batch):
    s = _student()
    services.submit(s.user, _data(kind=A.Kind.PAPER, identifier="10.1/X"), [s])
    with pytest.raises(ActionNotAllowed, match="already recorded"):
        services.submit(s.user, _data(kind=A.Kind.PAPER, identifier="10.1/x"), [s], project=batch.project)


# 6. Reports index: Section filter.


def test_reports_index_has_a_section_filter(client, head, section):
    sec = _student().current_section
    client.force_login(head)
    html = client.get(reverse("reports:index"), {"a_section": sec.pk}).content.decode()
    assert 'name="a_section"' in html
    assert f"report/register/?section={sec.pk}&format=xlsx" in html


# 7. Summary with a Section filter counts only that Section's branches.


def test_summary_with_a_section_filter_counts_only_that_sections_branches(client, head, section, make_student):
    ece = make_student("22EC001", section="I", branch="ece")
    _verified(head, [_student(), ece])
    rows = _report(client, head, "summary", section=_student().current_section_id).context["rows"]
    assert [r[1] for r in rows] == ["CSE"]


# 10. Users without a student profile cannot open the record form.


def test_admin_without_a_student_profile_gets_404_on_new(client, make_user, section):
    client.force_login(make_user("ADM01", roles=[roles.ADMIN]))
    assert client.get(reverse("achievements:new")).status_code == 404


# 11. Reopen clears the decision.


def test_reopen_clears_the_decision(client, section, batch, head):
    a = _project_item(batch)
    services.verify(section["kumar"], a)
    services.reopen(head, a)
    a.refresh_from_db()
    assert a.decided_by is None and a.decided_at is None
    client.force_login(head)
    html = client.get(reverse("achievements:detail", args=[a.pk])).content.decode()
    assert ">Decided</dt>" not in html


def test_decided_row_shows_only_for_a_decision(client, section, batch, head):
    a = _project_item(batch)
    A.objects.filter(pk=a.pk).update(decided_by=head, decided_at=timezone.now())
    client.force_login(head)
    html = client.get(reverse("achievements:detail", args=[a.pk])).content.decode()
    assert ">Decided</dt>" not in html


# 12. Excel cells that look like formulas are written as text.


def test_excel_writes_formula_like_text_as_text(client, head, section):
    _verified(head, [_student()], title='=HYPERLINK("http://x.org","y")')
    response = _report(client, head, "register", format="xlsx")
    ws = load_workbook(io.BytesIO(response.content)).active
    cell = ws.cell(2, 2)
    assert cell.value == '=HYPERLINK("http://x.org","y")' and cell.data_type == "s"  # text, not a formula


def test_excel_keeps_text_as_typed_and_never_writes_formulas():
    response = excel.workbook("T", ["h"], [["+91 98", "- item", "-", "@a", "=b", "ok", 5]], "f")
    ws = load_workbook(io.BytesIO(response.content)).active
    assert [c.value for c in ws[2]] == ["+91 98", "- item", "-", "@a", "=b", "ok", 5]  # no stray apostrophes
    assert all(c.data_type != "f" for c in ws[2])  # "=b" is stored as text


# 13. Orphan rule: a project item's verifier counts only with that Batch's active assignment.


def test_project_item_goes_to_the_admin_when_the_batch_assignment_is_inactive(
    section, batch, head, admin, master, semester
):
    a = _project_item(batch)
    s = _student()
    personal = services.submit(s.user, _data(title="Personal"), [s])
    kumar = section["kumar"]
    faculty = MentorAssignment.objects.get(faculty__user=kumar).faculty
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], faculty)
    MentorAssignment.objects.filter(faculty=faculty, offering=section["offering"]).update(active=False)
    assert not can(kumar, "achievement.verify", a)
    assert a not in services.queue_for(kumar)
    assert not can(head, "achievement.verify", a)
    assert a in services.queue_for(admin)
    # A personal item keeps "any active assignment".
    assert personal.verifier == faculty
    assert can(kumar, "achievement.verify", personal)
    assert personal in services.queue_for(kumar)
    assert personal not in services.queue_for(admin)


# 14. Resubmission reaches the Admins when the verifier is orphaned.


def test_resubmission_notifies_the_admins_when_the_verifier_is_orphaned(section, batch, admin):
    s = _student()
    a = _project_item(batch)
    services.reject(section["kumar"], a, "No")
    MentorAssignment.objects.filter(faculty__user=section["kumar"]).update(active=False)
    a.refresh_from_db()
    services.update(s.user, a, _data(title="Fixed"), [s])
    sent = Notification.objects.filter(notification_type="achievement.submitted")
    assert sent.filter(user=admin).count() == 1
    assert sent.filter(user=section["kumar"]).count() == 1
