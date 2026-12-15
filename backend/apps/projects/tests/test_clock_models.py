from apps.projects.models import MilestoneClockFrame, MilestoneClockFrameRow, MilestoneProgress
from apps.projects.services import ensure_progress


def test_clock_fields_and_history_start_empty(batch, semester):
    project = batch.project
    ensure_progress(project)

    assert semester.milestone_clock_start is None
    assert semester.milestone_lead_days is None
    assert project.milestone_clock_origin is None
    assert project.milestone_clock_anchor_sequence is None
    assert project.milestone_clock_anchor_offset is None
    for progress in project.milestones.select_related("definition"):
        assert progress.definition.offset_days is None
        assert progress.effective_deadline == progress.definition.default_deadline
    assert not MilestoneProgress._meta.get_field("effective_deadline").null
    assert not MilestoneClockFrame.objects.exists()
    assert not MilestoneClockFrameRow.objects.exists()
