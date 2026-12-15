from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from apps.projects import services as projects
from apps.years import services
from apps.years.models import SemesterProject


def _milestone_payload(milestones, dates, remove=()):
    data = {"m-TOTAL_FORMS": len(dates), "m-INITIAL_FORMS": len(milestones)}
    for index, due in enumerate(dates):
        existing = milestones[index] if index < len(milestones) else None
        prefix = f"m-{index}"
        data.update(
            {
                f"{prefix}-id": existing.pk if existing else "",
                f"{prefix}-order": index + 1,
                f"{prefix}-name": existing.name if existing else f"Milestone {index + 1}",
                f"{prefix}-deadline": due.isoformat(),
                f"{prefix}-description": existing.description if existing else "",
                f"{prefix}-ranking_weight": existing.ranking_weight if existing else "",
            }
        )
        if index in remove:
            data[f"{prefix}-DELETE"] = "on"
    return data


def test_head_can_add_and_remove_multiple_milestones_in_one_save(client, head, batch, section, semester):
    start = date(2026, 12, 15)
    dates = [start + timedelta(days=7 * n) for n in range(1, 11)]
    milestones = list(semester.milestones.all())
    services.save_milestones(
        head,
        semester,
        [
            {"id": milestone.pk, "name": milestone.name, "description": milestone.description, "deadline": due}
            for milestone, due in zip(milestones, dates[:3], strict=True)
        ],
        start=start,
        lead=7,
    )
    client.force_login(head)
    url = reverse("years:semester", args=[semester.pk, "milestones"])
    page = client.get(url)
    assertContains(page, 'id="milestone-add-count"')
    assertContains(page, 'id="add-milestones"')
    assertContains(page, 'name="m-__prefix__-deadline"')
    # The two blank fallback rows and the template row can be used by the Add control.
    assertContains(page, "<tr data-spare-milestone>", count=3)

    response = client.post(url, _milestone_payload(list(semester.milestones.all()), dates))
    assertRedirects(response, url)
    milestones = list(semester.milestones.all())
    assert [timezone.localdate(m.default_deadline) for m in milestones] == dates
    assert [m.offset_days for m in milestones] == [7 * n for n in range(1, 11)]

    first = projects.milestone_rows(batch.project)[0]
    projects.approve_milestone(section["kumar"], first)
    refused = client.post(url, _milestone_payload(milestones, dates, remove=[0]), follow=True)
    assertContains(refused, "approved for some Batches and cannot be removed")
    assert semester.milestones.count() == 10

    response = client.post(url, _milestone_payload(milestones, dates, remove=range(6, 10)))
    assertRedirects(response, url)
    saved = list(semester.milestones.all())
    assert [m.pk for m in saved] == [m.pk for m in milestones[:6]]
    assert [timezone.localdate(m.default_deadline) for m in saved] == dates[:6]


def test_read_only_semester_hides_milestone_count_controls(client, head, semester):
    semester.status = SemesterProject.Status.READ_ONLY
    semester.save(update_fields=["status"])
    client.force_login(head)
    response = client.get(reverse("years:semester", args=[semester.pk, "milestones"]))
    assertNotContains(response, 'id="milestone-add-count"')
    assertNotContains(response, 'id="milestone-row-template"')
