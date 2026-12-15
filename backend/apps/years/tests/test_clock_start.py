from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from pytest_django.asserts import assertContains, assertNotContains

from apps.audit.models import AuditLog
from apps.batches.services import create_batch
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.projects import services as projects
from apps.projects.models import MilestoneClockFrame
from apps.years import services
from apps.years.models import AcademicYear, SemesterProject

START = date(2026, 12, 15)
ORIGINAL_DATES = (date(2026, 8, 10), date(2026, 8, 24), date(2026, 9, 21))
COLLEGE_DATES = (date(2026, 12, 22), date(2027, 1, 5), date(2027, 2, 2))


@pytest.fixture
def college_schedule(head, semester):
    services.replace_milestones(
        head, semester, [(f"Milestone {number}", due, "") for number, due in enumerate(ORIGINAL_DATES, start=1)]
    )
    return semester


def _save_form(client, semester, *, deadlines=None, weight=None, **clock):
    milestones = list(semester.milestones.all())
    data = {"m-TOTAL_FORMS": len(milestones), "m-INITIAL_FORMS": len(milestones), **clock}
    for index, milestone in enumerate(milestones):
        due = deadlines[index] if deadlines else timezone.localdate(milestone.default_deadline)
        data.update(
            {
                f"m-{index}-id": milestone.pk,
                f"m-{index}-order": milestone.sequence_no,
                f"m-{index}-name": milestone.name,
                f"m-{index}-deadline": due.isoformat(),
                f"m-{index}-description": milestone.description,
                f"m-{index}-ranking_weight": weight if weight is not None else milestone.ranking_weight,
            }
        )
    return client.post(reverse("years:semester", args=[semester.pk, "milestones"]), data, follow=True)


def _project_dates(project):
    return [timezone.localdate(due) for due in project.milestones.values_list("effective_deadline", flat=True)]


def _other_project(section):
    offering = section["offering"]
    enrollments = list(
        offering.enrollments.filter(student__roll_number__in=("22CS004", "22CS005")).values_list("pk", flat=True)
    )
    return create_batch(section["menon"], offering, 2, enrollments, enrollments[0]).project


def test_first_clock_post_requires_lead_and_preserves_approvals(client, head, batch, section, college_schedule):
    semester = college_schedule
    project = batch.project
    other = _other_project(section)
    first = projects.milestone_rows(project)[0]
    approved = projects.approve_milestone(section["kumar"], first)
    approved_at, approved_late = approved.approved_at, approved.approved_late
    projects.ensure_progress(other)
    client.force_login(head)
    form = reverse("years:semester", args=[semester.pk, "milestones"])
    page = client.get(form)
    assertContains(page, 'name="milestone_lead_days"')
    assertContains(page, "field.value !== '' && field.value !== field.dataset.stored")

    error = _save_form(client, semester, milestone_clock_start=START.isoformat(), milestone_lead_days="")
    assertContains(error, "Enter the M1 lead time")
    semester.refresh_from_db()
    assert semester.milestone_clock_start is None and semester.milestone_lead_days is None
    assert _project_dates(project) == list(ORIGINAL_DATES)
    assert not AuditLog.objects.filter(action_code="semester.clock_start").exists()

    response = _save_form(
        client, semester, milestone_clock_start=START.isoformat(), milestone_lead_days="7", weight="2.5"
    )
    assertContains(response, "M1 due 22 Dec 2026, M2 due 5 Jan 2027, M3 due 2 Feb 2027.")
    assertContains(response, 'data-stored="2026-12-15"')
    assertContains(response, 'data-stored="7"')
    semester.refresh_from_db()
    assert (semester.milestone_clock_start, semester.milestone_lead_days) == (START, 7)
    assert list(semester.milestones.values_list("offset_days", flat=True)) == [7, 21, 49]
    assert list(semester.milestones.values_list("ranking_weight", flat=True)) == [Decimal("2.5")] * 3
    assert _project_dates(project) == [ORIGINAL_DATES[0], *COLLEGE_DATES[1:]]
    assert _project_dates(other) == list(COLLEGE_DATES)
    approved.refresh_from_db()
    project.refresh_from_db()
    assert (approved.approved_at, approved.approved_late) == (approved_at, approved_late)
    assert project.milestone_clock_origin is None
    assert not MilestoneClockFrame.objects.exists()
    assertNotContains(client.get(reverse("projects:detail", args=[project.pk]) + "?tab=milestones"), "(extended)")

    clock_audit = AuditLog.objects.get(action_code="semester.clock_start", entity_id=semester.pk)
    assert clock_audit.old_value["lead"] is None
    assert clock_audit.old_value["milestones"]["1"] == {"offset": None, "college_date": "2026-08-10"}
    assert clock_audit.new_value["milestones"]["3"] == {"offset": 49, "college_date": "2027-02-02"}
    dues_audit = AuditLog.objects.filter(action_code="semester.milestones_update", entity_id=semester.pk).first()
    assert [entry[1] for entry in dues_audit.new_value["milestones"]] == [date.isoformat() for date in COLLEGE_DATES]


@pytest.mark.parametrize("lead", [0, -4])
def test_zero_negative_and_out_of_year_start_dates(client, head, college_schedule, lead):
    semester = college_schedule
    start = date(2020, 1, 10)
    client.force_login(head)
    page = _save_form(client, semester, milestone_clock_start=start.isoformat(), milestone_lead_days=lead)
    assertContains(page, "M1 is already due")
    semester.refresh_from_db()
    assert semester.milestone_clock_start == start and semester.milestone_lead_days == lead
    assert timezone.localdate(semester.milestones.first().default_deadline) == start + timedelta(days=lead)
    page = _save_form(client, semester, milestone_clock_start="", milestone_lead_days="")
    assertContains(page, "Milestones saved.")
    semester.refresh_from_db()
    assert (semester.milestone_clock_start, semester.milestone_lead_days) == (start, lead)
    assert AuditLog.objects.filter(action_code="semester.clock_start", entity_id=semester.pk).count() == 1


@pytest.mark.parametrize(
    "clock",
    [
        {"milestone_clock_start": "2026-02-30", "milestone_lead_days": "7"},
        {"milestone_clock_start": "2026-12-15", "milestone_lead_days": "1.5"},
        {"milestone_lead_days": "7"},
    ],
)
def test_invalid_clock_inputs_write_nothing(client, head, college_schedule, clock):
    semester = college_schedule
    client.force_login(head)
    _save_form(client, semester, **clock)
    semester.refresh_from_db()
    assert semester.milestone_clock_start is None and semester.milestone_lead_days is None
    assert [timezone.localdate(m.default_deadline) for m in semester.milestones.all()] == list(ORIGINAL_DATES)
    assert not AuditLog.objects.filter(action_code="semester.clock_start").exists()


def test_invalid_milestone_rows_keep_typed_clock_fields_separate_from_stored_values(client, head, college_schedule):
    semester = college_schedule
    first = semester.milestones.first()
    client.force_login(head)
    response = client.post(
        reverse("years:semester", args=[semester.pk, "milestones"]),
        {
            "m-TOTAL_FORMS": 1,
            "m-INITIAL_FORMS": 1,
            "m-0-id": first.pk,
            "m-0-name": "",
            "m-0-deadline": ORIGINAL_DATES[0].isoformat(),
            "milestone_clock_start": START.isoformat(),
            "milestone_lead_days": "7",
        },
    )
    assertContains(response, "This field is required.")
    assert response.context["clock_fields"] == {
        "milestone_clock_start": START.isoformat(),
        "milestone_lead_days": "7",
    }
    assert response.context["stored_clock"] == {"milestone_clock_start": "", "milestone_lead_days": None}


def test_start_slide_then_date_edit_only_moves_restarted_due_by_its_offset_delta(
    client, head, batch, section, college_schedule
):
    semester = college_schedule
    project = batch.project
    other = _other_project(section)
    first = projects.milestone_rows(project)[0]
    projects.approve_milestone(section["kumar"], first)
    projects.ensure_progress(other)
    client.force_login(head)
    _save_form(client, semester, milestone_clock_start=START.isoformat(), milestone_lead_days=7)

    # Give the project a stored restarted due that differs from the fallback formula.
    type(project).objects.filter(pk=project.pk).update(
        milestone_clock_origin=START, milestone_clock_anchor_sequence=1, milestone_clock_anchor_offset=7
    )
    stored = date(2026, 12, 30)
    project.milestones.filter(definition__sequence_no=2).update(effective_deadline=services.end_of_day(stored))
    extended = date(2027, 2, 20)
    projects.extend_deadline(head, semester.milestones.get(sequence_no=3), extended, other)

    _save_form(client, semester, milestone_clock_start="2026-12-22", milestone_lead_days=7)
    assert list(semester.milestones.values_list("offset_days", flat=True)) == [7, 21, 49]
    assert _project_dates(other) == [date(2026, 12, 29), date(2027, 1, 12), extended]
    assert _project_dates(project)[:2] == [ORIGINAL_DATES[0], stored]

    _save_form(
        client, semester, deadlines=[date(2026, 12, 29), date(2027, 1, 15), date(2027, 2, 9)], milestone_lead_days=7
    )
    assert list(semester.milestones.values_list("offset_days", flat=True)) == [7, 24, 49]
    assert _project_dates(other) == [date(2026, 12, 29), date(2027, 1, 15), extended]
    assert _project_dates(project)[:2] == [ORIGINAL_DATES[0], date(2027, 1, 2)]


def test_m1_date_conflict_and_lead_only_edit(client, head, college_schedule):
    semester = college_schedule
    client.force_login(head)
    _save_form(client, semester, milestone_clock_start=START.isoformat(), milestone_lead_days=7)
    response = _save_form(client, semester, deadlines=[date(2026, 12, 23), *COLLEGE_DATES[1:]], milestone_lead_days=7)
    assertContains(response, "The M1 deadline must match")
    assert list(semester.milestones.values_list("offset_days", flat=True)) == [7, 21, 49]

    _save_form(client, semester, milestone_lead_days=8)
    assert list(semester.milestones.values_list("offset_days", flat=True)) == [8, 22, 50]
    semester.refresh_from_db()
    assert (semester.milestone_clock_start, semester.milestone_lead_days) == (START, 8)


def test_replace_milestones_with_clock_supplies_offsets_and_updates_lead(head, college_schedule):
    semester = college_schedule
    rows = [{"name": "First", "deadline": ORIGINAL_DATES[0], "description": ""}]
    services.save_milestones(head, semester, rows, start=START, lead=0)
    services.replace_milestones(
        head, semester, [("New first", date(2026, 12, 20), ""), ("New second", date(2026, 12, 25), "")]
    )
    semester.refresh_from_db()
    assert semester.milestone_lead_days == 5
    assert list(semester.milestones.values_list("offset_days", flat=True)) == [5, 10]


@pytest.mark.parametrize("role", [roles.HEAD, roles.ADMIN])
def test_read_only_semester_rejects_head_and_admin_clock_updates(client, make_user, college_schedule, role):
    semester = college_schedule
    semester.status = SemesterProject.Status.READ_ONLY
    semester.save(update_fields=["status"])
    publisher = make_user(roles=[role])
    client.force_login(publisher)
    response = _save_form(client, semester, milestone_clock_start=START.isoformat(), milestone_lead_days=0)
    assertContains(response, "can no longer be changed")
    with pytest.raises(ActionNotAllowed, match="can no longer be changed"):
        services.save_milestones(publisher, semester, [], lead=2)
    semester.refresh_from_db()
    assert semester.milestone_clock_start is None and semester.milestone_lead_days is None


def test_year_copy_recomputes_leap_year_offsets_and_lead(head):
    source = services.create_year(head, 2028)
    first, second = list(source.semesters.all())
    services.save_milestones(
        head,
        first,
        [{"name": "First", "deadline": date(2028, 3, 15), "description": ""}],
        start=date(2028, 1, 1),
        lead=74,
    )
    services.replace_milestones(head, second, [("First", date(2028, 8, 10), "")])
    source.status = AcademicYear.Status.ARCHIVED
    source.save(update_fields=["status"])

    target = services.create_year(head, 2029, copy=["milestones"])
    first, second = list(target.semesters.all())
    assert (first.milestone_clock_start, first.milestone_lead_days) == (date(2029, 1, 1), 73)
    milestone = first.milestones.get()
    assert milestone.offset_days == 73
    assert milestone.default_deadline == services.end_of_day(date(2029, 3, 15))
    assert second.milestone_clock_start is None and second.milestone_lead_days is None
    assert second.milestones.get().offset_days is None


def test_copy_settings_brings_clock_forward_from_read_only_semester(head, college_schedule):
    source = college_schedule
    first = source.milestones.first()
    services.save_milestones(
        head,
        source,
        [{"id": first.pk, "name": first.name, "deadline": ORIGINAL_DATES[0], "description": ""}],
        start=START,
        lead=7,
    )
    source.refresh_from_db()
    source.status = SemesterProject.Status.READ_ONLY
    source.save(update_fields=["status"])
    target = source.academic_year.semesters.get(semester_no=2)
    services.copy_semester_settings(head, source, target)
    target.refresh_from_db()
    assert (target.milestone_clock_start, target.milestone_lead_days) == (START, 7)
    assert target.milestones.get().default_deadline == source.milestones.get().default_deadline
    assert target.milestones.get().offset_days == 7
