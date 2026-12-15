from datetime import date, time, timedelta

import pytest
from django.utils import timezone

from apps.assistant.tools import _milestone_rows
from apps.core import roles
from apps.core.updates import _project_attention
from apps.projects import services
from apps.projects.models import DeadlineExtension, MilestoneProgress, Project
from apps.years import services as years
from apps.years.models import MilestoneDefinition, SemesterProject

START = date(2026, 12, 15)
STORED = date(2026, 8, 10)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("start", "offset", "origin", "anchor", "extension", "expected"),
    [
        (None, None, None, None, None, STORED),
        (START, None, None, None, None, STORED),
        (START, 0, None, None, None, START),
        (START, -2, None, None, None, date(2026, 12, 13)),
        (START, 21, START, 7, None, date(2026, 12, 29)),
        (START, 3, START, 7, None, date(2026, 12, 11)),
        (START, 21, START, None, None, STORED),
        (START, 21, START, 7, date(2027, 1, 10), date(2027, 1, 10)),
    ],
)
def test_missing_due_formula(start, offset, origin, anchor, extension, expected, django_assert_num_queries):
    definition = MilestoneDefinition(
        semester=SemesterProject(milestone_clock_start=start),
        default_deadline=years.end_of_day(STORED),
        offset_days=offset,
    )
    project = Project(milestone_clock_origin=origin, milestone_clock_anchor_offset=anchor)
    override = years.end_of_day(extension) if extension else None
    with django_assert_num_queries(0):
        deadline = services.instant_from_parts(definition, project, override)
    assert timezone.localtime(deadline).date() == expected
    assert timezone.localtime(deadline).time() == time(23, 59, 59)


@pytest.mark.parametrize("writer", ["project", "bulk"])
def test_missing_rows_use_same_due_on_read_and_insert(writer, head, batch, section, semester):
    semester.milestone_clock_start = START
    semester.milestone_lead_days = 7
    semester.save(update_fields=["milestone_clock_start", "milestone_lead_days"])
    project = batch.project
    project.milestone_clock_origin = START
    project.milestone_clock_anchor_sequence = 1
    project.milestone_clock_anchor_offset = 7
    project.save(
        update_fields=["milestone_clock_origin", "milestone_clock_anchor_sequence", "milestone_clock_anchor_offset"]
    )
    definitions = list(semester.milestones.all())
    for definition, offset in zip(definitions, (7, 21, 49), strict=True):
        definition.offset_days = offset
        definition.default_deadline = years.end_of_day(START + timedelta(days=offset))
        definition.save(update_fields=["offset_days", "default_deadline"])
    first, second, third = definitions
    project.milestones.create(
        definition=first, status=MilestoneProgress.Status.APPROVED, effective_deadline=first.default_deadline
    )
    extended = years.end_of_day(date(2027, 1, 10))
    DeadlineExtension.objects.create(definition=third, project=project, new_deadline=extended, set_by=head)
    DeadlineExtension.objects.create(definition=third, new_deadline=years.end_of_day(date(2027, 1, 15)), set_by=head)
    project.refresh_from_db()

    restarted = years.end_of_day(date(2026, 12, 29))
    expected = [first.default_deadline, restarted, extended]
    assert [row.effective_deadline for row in _milestone_rows(project)] == expected
    attention = _project_attention(section["kumar"], roles.MENTOR, semester, years.end_of_day(date(2026, 12, 28)))
    assert next(item for item in attention if item["title"].startswith("M2:"))["deadline"] == restarted
    assert project.milestones.count() == 1
    assert services.effective_deadline(second, project) == second.default_deadline

    if writer == "bulk":
        services.progress_summaries([project])
    else:
        services.ensure_progress(project)
    assert list(project.milestones.values_list("effective_deadline", flat=True)) == expected


def test_college_edit_with_clock_unset_keeps_legacy_approved_due_update(head, batch, section, semester):
    first = services.milestone_rows(batch.project)[0]
    services.approve_milestone(section["kumar"], first)
    later = date(2026, 8, 17)
    rows = [
        {
            "id": definition.pk,
            "name": definition.name,
            "description": definition.description,
            "deadline": (
                later if definition.pk == first.definition_id else timezone.localdate(definition.default_deadline)
            ),
        }
        for definition in semester.milestones.all()
    ]
    years.save_milestones(head, semester, rows)
    first.refresh_from_db()
    assert first.is_approved and first.effective_deadline == years.end_of_day(later)
