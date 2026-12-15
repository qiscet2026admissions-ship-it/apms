"""The project page on phones: header actions on their own line, a scrollable tab row, touch sizes."""

from django.contrib.staticfiles import finders
from django.urls import reverse


def _page(client, batch, section, tab="discussion"):
    client.force_login(section["kumar"])
    return client.get(reverse("projects:detail", args=[batch.project.pk]) + f"?tab={tab}").content.decode()


def test_header_actions_take_their_own_line_below_md(client, batch, section):
    html = _page(client, batch, section)
    assert 'class="col-12 col-md">' in html  # title column is full width on phones
    assert 'class="col-12 col-md-auto ms-md-auto d-print-none page-actions"' in html


def test_breadcrumb_leaves_the_current_year_and_semester_to_the_header(client, batch, section):
    html = _page(client, batch, section)
    semester = batch.project.semester
    assert "· Batch 1" in html
    if semester.status == "ACTIVE" and semester.academic_year.status == "ACTIVE":
        assert f"{semester.academic_year.name} · {semester.label} · " not in html
    else:  # another semester: said in the pretitle, from md
        assert '<span class="d-none d-md-inline">' in html


def test_other_tabs_fold_the_summary_to_one_line_at_every_width(client, batch, section):
    html = _page(client, batch, section)
    assert 'class="row row-cards mb-3"' not in html and "Batch Members" not in html
    line = html.split('<div class="small text-secondary mb-2 d-flex flex-wrap column-gap-3">', 1)[1].split("</div>")[0]
    assert "·" not in line  # column-gap separates the parts, so no line starts with a dot
    overview = _page(client, batch, section, tab="overview")
    assert 'class="row row-cards mb-3">' in overview and "column-gap-3" not in overview.split("Batch Members")[0]


def test_students_see_the_mentor_name_on_overview(client, batch, section):
    for tab in ("overview", "discussion"):
        summary = _page(client, batch, section, tab=tab).split('<ul class="nav nav-tabs')[0]  # signed in as the Mentor
        assert "Mentor <span" not in summary and '<div class="text-secondary small">Mentor</div>' not in summary
    client.force_login(section["students"][0].user)
    url = reverse("projects:detail", args=[batch.project.pk])
    overview = client.get(url).content.decode()
    assert '<div class="text-secondary small">Mentor</div>' in overview
    assert section["kumar"].full_name in overview
    discussion = client.get(url + "?tab=discussion").content.decode()
    assert "Mentor <span" not in discussion.split('<ul class="nav nav-tabs')[0]


def test_results_fold_into_reviews_and_mentor_can_see_the_final_submission_gate(client, batch, section):
    html = _page(client, batch, section, tab="results")
    assert ">Results</a>" not in html and ">Final Submission</a>" in html
    assert 'aria-current="page">Reviews' in html
    final = _page(client, batch, section, tab="final")
    assert 'aria-current="page">Final Submission' in final
    assert "Final submission opens when Review 3 results are released." in final


def test_trl_options_list_levels_by_number(client, batch, section):
    html = _page(client, batch, section, tab="trl")
    if '<select name="level"' in html:
        select = html.split('<select name="level"', 1)[1].split("</select>")[0]
        assert ">TRL 1</option>" in select and " · " not in select


def test_tab_row_scrolls_and_marks_the_current_tab(client, batch, section):
    html = _page(client, batch, section)
    assert "tab-scroll" in html and "data-tab-scroll" in html and "js/tab-scroll.js" in html
    assert 'nav-link text-nowrap active" aria-current="page">Discussion' in html
    assert html.count('aria-current="page"') == 1


def test_touch_screens_get_44px_header_buttons_and_tabs():
    css = open(finders.find("css/app.css")).read()
    assert (
        "@media (pointer: coarse)" in css
        and ".page-actions .btn, .card-header .btn, .card-actions .btn { min-height: 2.75rem; }" in css
    )
    assert ".tab-scroll .nav-link { min-height: 2.75rem;" in css


def test_milestone_shows_once_in_the_card_with_its_due_date(client, batch, section):
    html = _page(client, batch, section, tab="overview")
    assert "<h4>Milestones</h4>" not in html  # the Overview tab no longer repeats the card
    card = html.split('aria-label="Milestones approved"')[1].split("</form>")[0][:1200]
    assert ">Overdue</span> M1 " in card and "Due " in card  # one label, same as the Milestones tab


def test_milestone_bar_is_labelled_for_screen_readers(client, batch, section):
    html = _page(client, batch, section, tab="overview")
    assert 'role="progressbar" aria-label="Milestones approved" aria-valuemin="0"' in html


def test_project_hour_panel_is_a_disclosure_with_optional_blockers(client, batch, section):
    html = _page(client, batch, section, tab="progress")
    assert '<details class="disclosure mb-3" open>' in html and "disclosure-icon" in html
    assert '<details class="card' not in html  # a plain fold inside the tab card, not a card in a card
    blockers = html.split('name="issues_blockers"')[1].split(">")[0]
    assert "required" not in blockers and "Leave empty if there are none." in html
