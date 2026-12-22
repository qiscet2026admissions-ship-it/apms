"""Evaluations progress, worklist and form: grouping, filters, one filled button, AB beside the marks."""

from django.urls import reverse

from apps.evaluations import services
from apps.reviews.models import SectionPublication


def _progress(client, w, query=""):
    client.force_login(w["head"])
    return client.get(reverse("evaluations:progress", args=[w["r1"].pk]) + query).content.decode()


def test_progress_groups_batches_under_a_section_heading(client, review_world):
    html = _progress(client, review_world)
    assert "<th>Section</th>" not in html
    assert html.count('<tr class="progress-group">') == 1 and str(review_world["o"]) in html


def test_progress_filters_by_evaluation_status(client, review_world):
    w = review_world
    assert "Batch 1</td>" in _progress(client, w, "?state=pending")
    assert "No Batches match these filters." in _progress(client, w, "?state=submitted")
    assert "No Batches match these filters." in _progress(client, w, "?state=unscheduled")


def test_pending_leaves_out_sections_the_review_is_not_scheduled_for(client, review_world):
    w = review_world
    html = _progress(client, w)  # 2 Batches x Mentor and Reviewer, counted as evaluations
    unit = ' <span class="fw-normal">(4 evaluations)<'
    assert f">2 Batches to evaluate{unit}" in html or f">2 Batches overdue{unit}" in html
    SectionPublication.objects.filter(review=w["r1"]).delete()
    html = _progress(client, w)
    year = w["o"].year
    assert ">0 evaluations" not in html and f'bg-secondary-lt">None scheduled in {year}<' in html  # grey, not green
    assert "All submitted" not in html
    # Not scheduled: the Section shows as its group line only, not one blank row per Batch.
    html = _progress(client, w, "?state=unscheduled")
    assert "Batch 1</td>" not in html and f"{w['o']} <span" in html and "not scheduled yet" in html


def test_progress_opens_on_pending_work(client, review_world):
    html = _progress(client, review_world)
    assert 'state=pending" class="btn btn-sm btn-primary"' in html and "Batch 1</td>" in html


def test_only_the_first_worklist_row_is_a_filled_button(client, review_world):
    w = review_world
    client.force_login(w["shah"].user)
    html = client.get(reverse("evaluations:list")).content.decode()
    assert html.count('class="btn btn-sm btn-primary"') == 1 and html.count('class="btn btn-sm"') >= 1
    assert ">As</th>" not in html  # one role listed: no "As" column


def test_the_student_grid_posts_one_absence_control_per_student(client, review_world):
    w = review_world
    client.force_login(w["shah"].user)
    html = client.get(reverse("evaluations:form", args=[w["r1"].pk, w["b1"].pk, "reviewer"])).content.decode()
    assert 'data-no-sno role="table"' in html
    for m in services.members(w["b1"]):
        row = html.split(f'data-row="{m.pk}"', 1)[1].split("</tr>", 1)[0]
        assert row.count(f'name="absent" value="{m.pk}"') == 1
        assert 'type="checkbox"' in row and "eval-student-status" in row
    assert "Attendance &amp; scores" not in html


def test_group_only_marks_are_counted_once_even_with_an_absent_student(client, review_world):
    w = review_world
    user = w["shah"].user
    ev = services.get_or_start(user, w["r1"], w["b1"], "REVIEWER")
    ev.rubric.sections.filter(kind="INDIVIDUAL").delete()
    group = ev.rubric.sections.get(kind="GROUP")
    group.weight_pct = 100
    group.save(update_fields=["weight_pct"])
    criterion = group.criteria.first()
    member = services.members(w["b1"])[0]
    services.save_draft(user, ev, {(criterion.pk, None): 0}, [member.pk])

    client.force_login(user)
    html = client.get(reverse("evaluations:form", args=[w["r1"].pk, w["b1"].pk, "reviewer"])).content.decode()
    assert "Attendance &amp; scores" in html and f'name="absent" value="{member.pk}" checked' in html
    field = html.split(f'name="m-{criterion.pk}-g"', 1)[1].split(">", 1)[0]
    assert 'value="0"' in field
    assert '<span data-remaining aria-live="polite">3 marks left</span>' in html
    assert html.count("Waiting for group marks") == 3


def test_the_project_title_is_a_plain_line_and_the_picker_has_no_status(client, review_world):
    w = review_world
    client.force_login(w["shah"].user)
    html = client.get(reverse("evaluations:form", args=[w["r1"].pk, w["b1"].pk, "reviewer"])).content.decode()
    assert "ti-bulb" not in html and "eval-project-icon" not in html
    assert ">Open project</a>" in html


def test_progress_opens_on_the_first_year_the_review_is_scheduled_in(rf):
    from types import SimpleNamespace

    from apps.evaluations.views import _section_filters

    first, second = (SimpleNamespace(pk=n, year_id=n * 10, branch_id=1, section_id=1) for n in (1, 2))
    assert _section_filters(rf.get("/"), [first, second], {2})["year"] == "20"
    assert _section_filters(rf.get("/"), [first, second], set())["year"] == "10"  # none scheduled: first Year
    assert _section_filters(rf.get("/", {"year": "all"}), [first, second], {2})["year"] == "all"


def test_progress_title_counts_evaluations_and_the_chips_say_batches(client, review_world):
    w = review_world
    html = _progress(client, w)
    assert "bg-yellow-lt" not in html.split("</h1>", 1)[0] if "</h1>" in html else True
    assert 'aria-label="Filter Batches by evaluation status"' in html and ">Batches</span>" in html
    assert "Reopening lets the evaluator" not in html  # nothing submitted, so no Reopen is listed


def test_reopen_sits_behind_a_disclosure_with_a_labelled_date(client, review_world):
    from apps.evaluations import services
    from apps.evaluations.models import Evaluation

    w = review_world
    ev = services.get_or_start(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    Evaluation.objects.filter(pk=ev.pk).update(status="SUBMITTED")
    html = _progress(client, w, "?state=all")
    cell = html.split('<details class="reopen-edit">', 1)[1].split("</details>", 1)[0]
    assert "Reopen…</summary>" in cell and "Correction deadline" in cell
    assert 'name="action" value="reopen"' in cell and f'name="evaluation" value="{ev.pk}"' in cell
    assert html.count('<details class="reopen-edit">') == 1


def test_all_sums_up_unscheduled_sections_in_one_row(client, review_world):
    w = review_world
    SectionPublication.objects.filter(review=w["r1"]).delete()
    html = _progress(client, w, "?state=all")
    assert "1 Section not scheduled yet" in html and "state=unscheduled\">Show</a>" in html
    assert f"{w['o']} <span" not in html
