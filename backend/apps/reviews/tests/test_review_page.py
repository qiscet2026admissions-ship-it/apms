"""The simplified Review page: a Sections list, a read-only Set-up summary once published,
and a leaner set-up view while the review is still being configured."""

import datetime
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.batches.models import SectionOffering
from apps.reviews import scheduling
from apps.reviews import services as reviews
from apps.reviews.models import Review


def _page(client, user, review, query=""):
    client.force_login(user)
    return client.get(reverse("reviews:detail", args=[review.pk]) + query).content.decode()


def _publish_separate(w, review, change_reviewer_rubric=False):
    """Publish `review` with separate Mentor and Reviewer rubrics (optionally made different first)."""
    reviews.update_settings(
        w["head"],
        review,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="SEPARATE",
        deadline=timezone.localdate() + datetime.timedelta(days=30),
        expected_trl=3,
    )
    reviews.save_documents(w["head"], review, [("Slides", True), ("Demo video", False)])
    if change_reviewer_rubric:
        section = review.rubrics.get(evaluator="REVIEWER").sections.order_by("order").first()
        reviews.save_section(
            w["head"],
            section.rubric,
            section,
            code=section.code,
            name="Viva",
            kind=section.kind,
            weight_pct=section.weight_pct,
            criteria=[("Answers questions", 10)],
        )
    scheduling.save_session(
        w["head"],
        review,
        w["o"],
        date=timezone.localdate() - datetime.timedelta(days=2),
        start_time=datetime.time(10, 0),
        venue=w["venue"],
        batches=[w["b1"], w["b2"]],
    )
    for b in (w["b1"], w["b2"]):
        scheduling.assign_reviewer(w["head"], review, b, w["shah"])
    scheduling.publish(w["head"], review, w["o"])
    review.refresh_from_db()
    return review


@pytest.fixture
def config_review(review_world):
    """Review 2, still in set-up, with no sessions or Reviewers yet."""
    return review_world["semester"].reviews.get(number=2)


# ------------------------------------------------------------------- Sections list


def test_sections_list_shows_batches_and_publication(client, review_world):
    w = review_world
    html = _page(client, w["head"], w["r1"])
    assert ">Sections</h2>" in html and "Publication" not in html
    assert "2 Batches" in html and "· scheduled" not in html and "Scheduled on" not in html
    assert "In a session" not in html and "With Reviewer" not in html  # count columns are gone
    assert "Scoring and rubric locked." in html


def test_sections_list_says_when_no_batch_has_a_session_or_reviewer(client, review_world, config_review):
    html = _page(client, review_world["head"], config_review)
    assert "1 Section</strong> needs sessions and Reviewers." in html
    assert "No session for Batch" not in html


def test_sections_list_still_names_the_batches_that_are_missing_something(client, review_world, config_review):
    w = review_world
    scheduling.assign_reviewer(w["head"], config_review, w["b1"], w["shah"])
    html = _page(client, w["head"], config_review)
    assert "No Reviewer for Batch 2." in html


def test_ready_section_gets_a_publish_button(client, review_world, config_review):
    w = review_world
    reviews.update_settings(
        w["head"],
        config_review,
        mentor_score_max=config_review.mentor_score_max,
        reviewer_score_max=config_review.reviewer_score_max,
        rubric_mode=config_review.rubric_mode,
        deadline=timezone.localdate() + datetime.timedelta(days=30),
        expected_trl=None,
    )
    reviews.save_documents(w["head"], config_review, [("Slides", True)])
    scheduling.save_session(
        w["head"],
        config_review,
        w["o"],
        date=timezone.localdate() - datetime.timedelta(days=3),
        start_time=datetime.time(10, 0),
        venue=w["venue"],
        batches=[w["b1"], w["b2"]],
    )
    for b in (w["b1"], w["b2"]):
        scheduling.assign_reviewer(w["head"], config_review, b, w["shah"])
    html = _page(client, w["head"], config_review)
    assert html.count(f'action="{reverse("reviews:publish", args=[config_review.pk])}"') == 1
    assert "Scoring and rubric will lock." in html


# --------------------------------------------------- published: read-only Set-up


def test_published_review_shows_a_set_up_summary_not_disabled_forms(client, review_world):
    w = review_world
    html = _page(client, w["head"], w["r1"])
    assert ">Set-up</h2>" in html
    assert 'name="mentor_score_max"' not in html and 'name="doc-0-name"' not in html  # no disabled forms
    assert "Save checklist" not in html and "Add part" not in html
    deadline = w["r1"].evaluation_deadline
    assert f"{timezone.localtime(deadline):%d %b %Y}" in html
    assert 'Slides, Demo video <span class="text-secondary">(optional)</span>' in html


def test_published_review_marks_line(client, review_world):
    w = review_world
    r1 = w["r1"]
    html = _page(client, w["head"], r1)
    p = reviews.plain
    expected = f"Mentor {p(r1.mentor_score_max)} + Reviewer {p(r1.reviewer_score_max)} = {p(r1.total_marks)}</dd>"
    assert expected in html  # the rounding is said once, in the formula box


def test_identical_separate_rubrics_are_shown_once_with_both_formulas(client, review_world):
    w = review_world
    r2 = _publish_separate(w, w["semester"].reviews.get(number=2))
    html = _page(client, w["head"], r2)
    main = html.split("<main", 1)[1]
    assert main.count("<details") - main.count('<details class="secgrid-pick"') == 1
    assert "Rubric — Mentor and Reviewer" in html and "the same for both" not in html  # the title says it
    assert "Mentor score = Total" in html and "Reviewer score = Total" in html


def test_different_separate_rubrics_are_shown_one_each(client, review_world):
    w = review_world
    r2 = _publish_separate(w, w["semester"].reviews.get(number=2), change_reviewer_rubric=True)
    html = _page(client, w["head"], r2)
    main = html.split("<main", 1)[1]
    assert main.count("<details") - main.count('<details class="secgrid-pick"') == 2
    assert "Mentor rubric" in html and "Reviewer rubric" in html and "the same for both" not in html


def test_completed_review_also_uses_the_summary(client, review_world):
    w = review_world
    Review.objects.filter(pk=w["r1"].pk).update(status=Review.Status.COMPLETED)
    html = _page(client, w["head"], w["r1"])
    assert ">Set-up</h2>" in html and 'name="mentor_score_max"' not in html


# ---------------------------------------------------------- set-up view, lean


def test_set_up_view_keeps_every_editing_control(client, review_world, config_review):
    html = _page(client, review_world["head"], config_review)
    for control in ('name="mentor_score_max"', "Save checklist", "Add document", "Add part", "Copy from Review 1"):
        assert control in html
    assert ">Set-up</h2>" not in html


def test_set_up_view_drops_duplicate_totals_and_badges(client, review_world, config_review):
    html = _page(client, review_world["head"], config_review)
    assert "Total out of" not in html  # the formula already states the total
    assert re.search(r"Individual · 40% · 30 marks", html)
    assert 'badge bg-secondary-lt">Individual' not in html


def test_copy_from_sits_inside_the_documents_card(client, review_world, config_review):
    html = _page(client, review_world["head"], config_review)
    card = html[html.index('card-title">Documents</h2>') :]
    card = card[
        : card.index("Rubric —") if "Rubric —" in card else card.index("set up a rubric")
    ]  # ends where the rubric begins
    assert 'name="action" value="copy_documents"' in card


def test_no_blank_document_row_once_documents_exist(client, review_world, config_review):
    w = review_world
    html = _page(client, w["head"], config_review)
    assert 'name="doc-TOTAL_FORMS" value="1"' in html  # empty list: one blank row to start
    reviews.save_documents(w["head"], config_review, [("Slides", True), ("Report", True)])
    html = _page(client, w["head"], config_review)
    assert 'name="doc-TOTAL_FORMS" value="2"' in html  # just the two, no blank one
    assert 'name="doc-2-name"' not in html and "doc-__prefix__-name" in html  # "Add document" still works


def test_no_blank_criterion_row_when_editing_a_section_with_criteria(client, review_world, config_review):
    w = review_world
    section = config_review.rubrics.get().sections.order_by("order").first()
    html = _page(client, w["head"], config_review, f"?section={section.pk}")
    count = section.criteria.count()
    assert f'name="cr-TOTAL_FORMS" value="{count}"' in html
    assert "cr-__prefix__-name" in html  # "Add criterion" still works


def test_evaluations_button_only_for_those_who_can_open_it(client, review_world):
    w = review_world
    progress = reverse("evaluations:progress", args=[w["r1"].pk])
    assert progress in _page(client, w["head"], w["r1"])
    assert progress not in _page(client, w["kumar"], w["r1"])  # Mentors would get "not allowed"


def test_set_up_rubrics_keep_their_own_formula(client, review_world, config_review):
    w = review_world
    reviews.update_settings(
        w["head"],
        config_review,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="SEPARATE",
        deadline=None,
        expected_trl=None,
    )
    html = _page(client, w["head"], config_review)
    mentor_card = html[html.index('card-title">Mentor rubric') : html.index('card-title">Reviewer rubric')]
    assert "Mentor score = Total" in mentor_card and "Reviewer score = Total" not in mentor_card


# ------------------------------------------------------------------- field names (harden)


def _input(html, name):
    return re.search(rf'<input[^>]*name="{re.escape(name)}"[^>]*>', html).group(0)


def test_document_fields_have_names_for_screen_readers(client, review_world, config_review):
    w = review_world
    reviews.save_documents(w["head"], config_review, [("Slides", True), ("Report", False)])
    html = _page(client, w["head"], config_review)
    assert 'aria-label="Document 2 name"' in _input(html, "doc-1-name")
    assert 'aria-label="Document 2 required"' in _input(html, "doc-1-required")
    assert 'aria-label="Remove document 2"' in _input(html, "doc-1-DELETE")
    assert 'aria-label="Remove new document"' in _input(html, "doc-__prefix__-DELETE")  # rows added with "Add document"


def test_remove_boxes_use_the_styled_checkbox(client, review_world, config_review):
    w = review_world
    reviews.save_documents(w["head"], config_review, [("Slides", True)])
    html = _page(client, w["head"], config_review)
    assert "form-check-input" in _input(html, "doc-0-DELETE")


def test_criterion_fields_have_names_for_screen_readers(client, review_world, config_review):
    w = review_world
    section = config_review.rubrics.get().sections.order_by("order").first()
    html = _page(client, w["head"], config_review, f"?section={section.pk}")
    assert 'aria-label="Criterion 1"' in _input(html, "cr-0-name")
    assert 'aria-label="Criterion 1 maximum marks"' in _input(html, "cr-0-max_marks")
    remove = _input(html, "cr-0-DELETE")
    assert 'aria-label="Remove criterion 1"' in remove and "form-check-input" in remove
    assert 'aria-label="New criterion"' in _input(html, "cr-__prefix__-name")


# ------------------------------------------------------------------- summary, filter, layout (distill/layout)


def test_sections_card_counts_once_in_the_status_chips(client, review_world):
    w = review_world
    html = _page(client, w["head"], w["r1"], "?tab=sections&status=all")
    assert "data-sections-summary" not in html  # the chips are the one count source
    assert "Needs action" not in html and "All 1<" in html  # nothing needs action: no chip
    assert "Scheduled 1<" not in html  # the same Sections as All: left out


def test_sections_card_header_keeps_only_evaluations(client, review_world):
    w = review_world
    tab = _page(client, w["head"], w["r1"], "?tab=sections").split('id="tab-sections"')[1]
    header = tab.split("</h2>", 1)[1].split("</div>\n  </div>", 1)[0]
    assert ">Sessions</a>" not in header and ">Reviewers</a>" not in header


def test_a_shared_problem_is_said_once_not_on_every_row(client, review_world, config_review):
    w = review_world
    html = _page(client, w["head"], config_review, "?tab=sections")
    assert "1 Section</strong> needs sessions and Reviewers." in html
    assert "No Batch has a session yet." not in _rows(html.split('id="tab-sections"')[1])


def _rows(html):
    # The Sections tab (its tile grid and the open Section), from the tab pane to the end of the page.
    return html.split('id="tab-sections"', 1)[1].split("<script", 1)[0] if 'id="tab-sections"' in html else ""


def test_needs_action_chip_hides_scheduled_sections_without_problems(client, review_world):
    w = review_world
    shown = _page(client, w["head"], w["r1"], "?tab=sections&status=needs")
    assert str(w["o"]) not in _rows(shown.split('id="tab-sections"')[1])  # scheduled, nothing missing
    assert "All scheduled." in shown
    shown = _page(client, w["head"], w["r1"], "?tab=sections&status=scheduled")
    assert f'id="sec-{w["o"].pk}"' in shown


def test_review_page_opens_on_set_up_while_configurable_and_on_sections_once_scheduled(
    client, review_world, config_review
):
    w = review_world
    setup = _page(client, w["head"], config_review)
    assert 'id="tab-setup" data-tab-pane="setup">' in setup and 'data-tab-pane="sections" hidden' in setup
    scheduled = _page(client, w["head"], w["r1"])
    assert 'data-tab-pane="setup" hidden' in scheduled and 'id="tab-sections" data-tab-pane="sections">' in scheduled
    assert 'data-tab-pane="setup">' in _page(client, w["head"], w["r1"], "?tab=setup")


def test_set_up_problems_sit_on_top_without_the_review_name(client, review_world, config_review):
    w = review_world
    html = _page(client, w["head"], config_review)
    blockers = html[html.index('id="blockers"') : html.index("data-review-tabs")]
    assert "Set the evaluation deadline." in blockers and "Review 2:" not in blockers
    assert 'href="?tab=setup#scoring"' in blockers


def test_sections_are_counted_per_problem_with_a_link_to_fix_it(client, review_world, config_review):
    w = review_world
    html = _page(client, w["head"], config_review)
    # Set-up work sits with the Sections tab's chips (the card above the tabs keeps only real blockers).
    toolbar = html[html.index('aria-label="Filter by status"') : html.index('id="sections-grid"')]
    assert "1 Section</strong> needs sessions and Reviewers." in toolbar
    assert f"{reverse('reviews:sessions')}?review={config_review.pk}" in toolbar
    assert f"{reverse('reviews:reviewer_assignment')}?review={config_review.pk}" in toolbar


def test_sections_list_is_paged(client, review_world, monkeypatch):
    from apps.reviews import sections_tab

    w = review_world
    monkeypatch.setattr(sections_tab, "PER_PAGE", 1)
    html = _page(client, w["head"], w["r1"], "?tab=sections&status=all")
    assert f'id="sec-{w["o"].pk}"' in html


def test_a_link_to_one_section_opens_its_row(client, review_world):
    w = review_world
    html = _page(client, w["head"], w["r1"], f"?tab=sections&sec={w['o'].pk}")
    assert f'id="sec-{w["o"].pk}"' in html and "secgrid-open" in html and 'aria-current="true"' in html


def test_mentor_sees_not_scheduled_yet_in_a_neutral_tone(client, review_world, config_review):
    w = review_world
    html = _page(client, w["kumar"], config_review)
    assert "Not scheduled" in html and ">Blocked<" not in html and "text-danger" not in _rows(html)
    assert "Setting up" in html and "still setting up this review" not in html


def test_rubric_heading_names_only_who_marks(client, review_world, config_review):
    w = review_world
    reviews.update_settings(
        w["head"],
        config_review,
        mentor_score_max=0,
        reviewer_score_max=10,
        rubric_mode="COMMON",
        deadline=None,
        expected_trl=None,
    )
    html = _page(client, w["head"], config_review)
    assert "Rubric — Reviewer<" in html and "Rubric — Mentor and Reviewer" not in html


def test_editing_a_section_keeps_its_place_and_holds_the_others(client, review_world, config_review):
    w = review_world
    first, second = config_review.rubrics.get().sections.order_by("order")[:2]
    html = _page(client, w["head"], config_review, f"?section={first.pk}")
    # The rubric keeps its place below Scoring while a section is open; the link's #section anchor scrolls to it.
    assert html.index(f'id="section-{first.pk}"') > html.index('card-title">Scoring')
    other = html[html.index(f'id="section-{second.pk}"') :]
    assert 'disabled title="Save or cancel the open part first">Edit' in other.split("</table>")[0]
    assert "Add part" not in html


def test_section_save_lands_back_on_the_section(client, review_world, config_review):
    w = review_world
    section = config_review.rubrics.get().sections.order_by("order").first()
    client.force_login(w["head"])
    url = reverse("reviews:detail", args=[config_review.pk])
    response = client.post(url, {"action": "move_down", "section": section.pk})
    assert response.url.endswith(f"?tab=setup#section-{section.pk}")
    response = client.post(url, {"action": "section", "rubric": section.rubric_id, "section": section.pk})
    assert response.url.endswith(f"?tab=setup&section={section.pk}#section-{section.pk}")


def test_setup_puts_scoring_and_documents_side_by_side(client, review_world, config_review):
    w = review_world
    html = _page(client, w["head"], config_review)
    scoring, documents = html.index('card-title">Scoring'), html.index('card-title">Documents</h2>')
    assert html.count('class="col-lg-6"') >= 2 and scoring < documents
    rubric = html.index("Rubric —") if "Rubric —" in html else html.index("Set marks to add a rubric.")
    assert documents < rubric


def test_rubric_help_sits_inside_the_rubric_card(client, review_world, config_review):
    w = review_world
    html = _page(client, w["head"], config_review)
    assert '<p class="small text-secondary">Criterion marks are whole numbers.' not in html
    assert html.count("Whole-number criterion marks") == 1


def test_counts_that_differ_keep_their_own_lines_and_real_blockers_come_first():
    from apps.reviews.sections_tab import need_lines

    class R:
        pk = 1

    class Offering:
        def __init__(self, pk):
            self.pk = pk

        def __str__(self):
            return f"Section {self.pk}"

    rows = [
        {"offering": Offering(1), "needs": ["sessions_none", "reviewers_none"]},
        {"offering": Offering(2), "needs": ["formation", "reviewers_none"]},
    ]
    lines = need_lines(R, rows)
    assert [n["key"] for n in lines] == ["formation", "sessions_none", "reviewers_none"]
    assert lines[0]["blocked"] and not lines[1]["blocked"] and not lines[1].get("merged")
    assert [name for name, _ in lines[0]["named"]] == ["Section 2"]  # a few blocked Sections are named


def test_scoring_lock_notice_is_for_roles_that_manage_reviews(client, review_world):
    w = review_world
    html = _page(client, w["kumar"], w["r1"], "?tab=setup")
    assert "Scoring and rubric locked." not in html
    assert 'data-auto="false" data-compact="true"' in html and "Find the evidence" not in html
    assert "Scoring and rubric locked." in _page(client, w["head"], w["r1"], "?tab=setup")


def test_open_section_panel_shows_progress_in_one_place(client, review_world, config_review):
    w = review_world
    html = _page(client, w["head"], config_review, f"?tab=sections&status=all&sec={w['o'].pk}")
    panel = html.split(f'id="sec-{w["o"].pk}-panel"', 1)[1]
    assert 'aria-label="0 of 2 batches scheduled"' in panel and 'aria-label="0 of 2 batches with reviewers"' in panel
    assert "No Batch has a session yet" not in panel and "No Batch has a Reviewer yet" not in panel
    assert 'class="col-12 sessions-batches"' in panel and "Choose batches" in panel
    summary = panel.split("</summary>", 1)[0]
    assert "Section " in summary and ">Set up</summary>" not in panel  # the Section name is the summary


def test_a_blocked_section_is_not_counted_again_as_routine_set_up():
    from apps.reviews.sections_tab import need_lines

    class R:
        pk = 1

    class Offering:
        def __init__(self, pk):
            self.pk = pk

        def __str__(self):
            return f"Section {self.pk}"

    rows = [
        {"offering": Offering(1), "state": "setup", "needs": ["sessions_none", "reviewers_none"]},
        {"offering": Offering(2), "state": "blocked", "needs": ["formation", "sessions_none", "reviewers_none"]},
    ]
    by_key = {n["key"]: n for n in need_lines(R, rows)}
    assert by_key["formation"]["count"] == 1 and by_key["sessions_none"]["count"] == 1  # 1 + 1 blocked, not 2


def test_status_chips_are_the_same_whichever_one_is_chosen(client, review_world):
    w = review_world
    labels = [
        re.findall(
            r'btn btn-sm[^"]*"[^>]*>([A-Za-z /]+ \d+)</a>',
            _page(client, w["head"], w["r1"], f"?tab=sections&status={s}"),
        )
        for s in ("all", "scheduled")
    ]
    assert labels[0] == labels[1] == ["All 1"]


def test_a_blocked_section_panel_says_what_is_missing_once(client, review_world, config_review):
    w = review_world
    SectionOffering.objects.filter(pk=w["o"].pk).update(formation_status="OPEN")  # Batches not final: a real blocker
    html = _page(client, w["head"], config_review, f"?tab=sections&status=all&sec={w['o'].pk}")
    panel = html.split(f'id="sec-{w["o"].pk}-panel"', 1)[1].split('id="sections-grid"', 1)[
        0
    ]  # the panel sits above the grid
    assert "Blockers</h4>" in panel
    assert panel.count("Batches are not finalised") == 1
    assert "Its Batches must be finalised first." not in panel


def test_the_things_to_do_card_collapses_to_one_line_on_phones(client, review_world):
    html = _page(client, review_world["head"], review_world["r1"], "?tab=sections")
    head = html.split('id="blockers"', 1)
    if len(head) > 1:  # only when something is left to do
        assert "d-md-none" in head[1].split('id="tab-setup"', 1)[0]


def test_next_section_link_skips_scheduled_and_stays_in_the_filter():
    from apps.reviews.sections_tab import _next_url

    def row(pk, state):
        return {"offering": type("O", (), {"pk": pk})(), "state": state}

    rows = [row(1, "setup"), row(2, "scheduled"), row(3, "setup"), row(4, "setup")]
    shown = [rows[0], rows[1], rows[3]]  # Section 3 is outside the filter
    url = _next_url(rows, shown, rows[0], {"tab": "sections"}, "needs")
    assert url == "?tab=sections&status=needs&sec=4#sec-4"
    assert _next_url(rows, shown, rows[3], {"tab": "sections"}, "needs") == ""  # the last: no link


def test_a_scheduled_sections_row_lists_its_sessions_and_reviewers(client, review_world):
    w = review_world
    html = _page(client, w["head"], w["r1"], f"?tab=sections&sec={w['o'].pk}")
    open_area = html.split('class="border-top secgrid-open"', 1)[1]
    assert "<h4" in open_area and "Reviewers</h4>" in open_area
