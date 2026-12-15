"""Assign Reviewers: one form and one Save per Section, readable on a phone, progress per Section."""

from apps.reviews import scheduling
from apps.reviews.tests.test_acceptance_review_cycle import _reviewers_url, world  # noqa: F401  (fixture)


def _page(client, w):
    return client.get(_reviewers_url(w["r1"])).content.decode()


def test_each_section_saves_all_its_batches_with_one_button(client, world):  # noqa: F811
    w = world
    html = _page(client, w)
    assert html.count('value="section"') == 1 and html.count(">Save changes</button>") == 1
    assert f'name="reviewer-{w["b1"].pk}"' in html and f'name="reviewer-{w["b2"].pk}"' in html
    assert "<table" not in html.split('value="section"')[1].split("</form>")[0]


def test_saving_a_section_assigns_every_changed_batch(client, world):  # noqa: F811
    w = world
    data = {
        "action": "section",
        "offering": w["o"].pk,
        f"reviewer-{w['b1'].pk}": w["shah"].pk,
        f"reviewer-{w['b2'].pk}": w["shah"].pk,
    }
    page = client.post(_reviewers_url(w["r1"]), data, follow=True).content.decode()
    assert scheduling.reviewer_for(w["r1"], w["b1"]) == w["shah"]
    assert scheduling.reviewer_for(w["r1"], w["b2"]) == w["shah"]
    assert "Reviewer saved for 2 Batches." in page


def test_a_refused_batch_reports_its_reason_without_blocking_the_others(client, world):  # noqa: F811
    w = world
    kumar = w["kumar"].faculty  # Kumar mentors Batch 1, so he cannot review it
    data = {
        "action": "section",
        "offering": w["o"].pk,
        f"reviewer-{w['b1'].pk}": kumar.pk,
        f"reviewer-{w['b2'].pk}": kumar.pk,
    }
    page = client.post(_reviewers_url(w["r1"]), data, follow=True).content.decode()
    assert "mentors Batch 1 and cannot review it." in page
    assert scheduling.reviewer_for(w["r1"], w["b2"]) == kumar and scheduling.reviewer_for(w["r1"], w["b1"]) is None


def test_section_header_counts_batches_with_a_reviewer(client, world):  # noqa: F811
    w = world
    assert "0 of 2 Batches have a Reviewer" in _page(client, w)
    scheduling.assign_reviewer(w["head"], w["r1"], w["b1"], w["shah"])
    html = _page(client, w)
    assert "1 of 2 Batches have a Reviewer" in html
    assert "No Reviewer</span>" not in html  # the empty dropdown already says it (decision 4)


def test_year_branch_and_section_pickers_show_the_open_section(client, world):  # noqa: F811
    w = world
    o = w["o"]
    html = _page(client, w)
    for name, pk in (("year", o.year_id), ("branch", o.branch_id), ("sec", o.section_id)):
        picker = html.split(f'<select name="{name}"', 1)[1].split("</select>", 1)[0]
        assert f'value="{pk}" selected' in picker and "data-auto-submit" in picker


def test_no_reviewer_filter_hides_batches_that_have_one(client, world):  # noqa: F811
    w = world
    scheduling.assign_reviewer(w["head"], w["r1"], w["b1"], w["shah"])
    html = client.get(_reviewers_url(w["r1"]) + f"&section={w['o'].pk}&missing=1").content.decode()
    assert f'name="reviewer-{w["b2"].pk}"' in html and f'name="reviewer-{w["b1"].pk}"' not in html


def test_saving_returns_to_the_same_section_and_filter(client, world):  # noqa: F811
    w = world
    data = {
        "action": "section",
        "offering": w["o"].pk,
        "section": w["o"].pk,
        "missing": "1",
        f"reviewer-{w['b1'].pk}": w["shah"].pk,
    }
    response = client.post(_reviewers_url(w["r1"]), data)
    assert response.status_code == 302 and f"section={w['o'].pk}" in response.url and "missing=1" in response.url


def test_assignments_load_in_one_query_not_one_per_batch(client, world, django_assert_max_num_queries):  # noqa: F811
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    w = world
    with CaptureQueriesContext(connection) as q:
        _page(client, w)
    reads = [x["sql"] for x in q.captured_queries if ' FROM "reviews_reviewerassignment"' in x["sql"]]
    # The Section's assignments, the per-Section counts and each Reviewer's load — never one per Batch.
    assert len(reads) <= 3


def test_current_review_tab_is_marked_for_screen_readers(client, world):  # noqa: F811
    w = world
    html = _page(client, w)
    assert f'href="?review={w["r1"].pk}" class="btn flex-fill btn-primary" aria-current="page"' in html
    assert html.split("<main", 1)[1].count('aria-current="page"') == 1  # the sidebar marks its own link too


def test_copy_asks_before_replacing_existing_assignments(client, world):  # noqa: F811
    w = world
    scheduling.assign_reviewer(w["head"], w["r1"], w["b1"], w["shah"])
    scheduling.assign_reviewer(w["head"], w["r2"], w["b1"], w["shah"])  # Review 2 has something to copy
    html = _page(client, w)
    assert 'data-confirm-copy="Replace the 1 Reviewer assignment of Review 1 with those from "' in html


def test_section_form_tracks_unsaved_changes(client, world):  # noqa: F811
    html = _page(client, world)
    assert "data-unsaved-form" in html and "data-unsaved-count" in html and "js/unsaved.js" in html


def test_reviewer_options_show_their_current_workload(client, world):  # noqa: F811
    w = world
    scheduling.assign_reviewer(w["head"], w["r1"], w["b1"], w["shah"])
    html = _page(client, w)
    assert f"{w['shah'].user.full_name} · reviewing 1<" in html
    assert f"{w['kumar'].full_name} · free</option>" in html  # the load shows for everyone, free ones too


def test_touch_screens_get_44px_reviewer_controls():
    from django.contrib.staticfiles import finders

    css = open(finders.find("css/app.css")).read()
    assert ".reviewer-row .btn, .reviewer-row .form-select { min-height: 2.75rem; }" in css


# ------------------------------------------------------------------- distill


def test_no_label_above_the_title_repeats_the_review_tabs(client, world):  # noqa: F811
    html = _page(client, world)
    assert '<div class="page-pretitle"></div>' in html


def test_section_picker_is_the_card_heading(client, world):  # noqa: F811
    html = _page(client, world)
    header = html.split('class="card-header', 1)[1].split("</div>\n  </div>", 1)[0]
    assert 'id="pick-section"' in header and 'name="missing"' in header
    assert html.count('class="card ') + html.count('class="card"') <= 3  # one working card (+ copy panel)


def test_batches_are_grouped_under_their_mentor_with_assign_all(client, world):  # noqa: F811
    w = world
    html = _page(client, w)
    for mentor in (w["kumar"], w["menon"]):
        group = html.split(f'data-mentor-group="{mentor.faculty.pk}"', 1)[1].split("data-mentor-group", 1)[0]
        assert f"{mentor.full_name}'s Batches" in group and f'data-group-pick="{mentor.faculty.pk}"' in group
    assert "Mentor " + w["kumar"].full_name not in html  # no longer repeated on every row


def test_note_sits_in_the_card_footer(client, world):  # noqa: F811
    html = _page(client, world)
    footer = html.split('class="card-footer', 1)[1].split("</div>", 1)[0]
    assert "Only Active faculty with the Reviewer role are listed." in footer


def test_section_picker_waits_for_a_deliberate_choice(client, world):  # noqa: F811
    # Arrow keys must not reload the page per Section (WCAG 3.2.2); auto-submit.js submits on a pointer pick or Enter.
    html = _page(client, world)
    before, after = html.split('id="pick-section"', 1)
    picker = before.rsplit("<select", 1)[1] + after.split(">", 1)[0]
    assert "data-auto-submit" in picker and "onchange" not in picker
    assert "js/auto-submit.js" in html


def test_unsaved_script_handles_unpicked_selects_and_other_forms():
    from django.contrib.staticfiles import finders

    js = open(finders.find("js/unsaved.js")).read()
    assert "defaultSelected" in js and "options[0]" in js  # an unpicked select's saved value is its first option
    assert "confirm(" in js  # another form's submit asks before dropping unsaved edits


def test_group_selects_fill_batch_selects_inside_the_one_save_form(client, world):  # noqa: F811
    # One commit model: the Mentor's "Same Reviewer for all" fills that Mentor's Batch selects; only Save changes saves.
    w = world
    html = _page(client, w)
    assert (
        html.count('method="post" data-unsaved-form') == 1 and 'value="mentor"' not in html and ">Assign<" not in html
    )
    form = html.split('value="section"', 1)[1].split("</form>", 1)[0]
    for mentor in (w["kumar"], w["menon"]):
        pk = mentor.faculty.pk
        assert f'data-group-pick="{pk}"' in form and f'data-batch-pick="{pk}"' in form
    assert f'data-batch-pick="{w["b1"].mentor_assignment.faculty_id}"' in form
    assert 'form="mentor-' not in html


def test_group_select_without_script_fills_unpicked_batches(client, world):  # noqa: F811
    w = world
    mentor = w["b1"].mentor_assignment.faculty
    data = {"action": "section", "offering": w["o"].pk, f"mentor-reviewer-{mentor.pk}": w["shah"].pk}
    client.post(_reviewers_url(w["r1"]), data)
    assert scheduling.reviewer_for(w["r1"], w["b1"]) == w["shah"]


# ------------------------------------------------------------------- Year / Branch / Section pickers


def _offering(pk, year, branch, sec, missing=0):
    from types import SimpleNamespace as N

    return N(pk=pk, year_id=year, branch_id=branch, section_id=sec, missing=missing)


def test_the_three_pickers_narrow_to_one_section():
    from apps.reviews.views_schedule import _pick_offering

    a, b, c = _offering(1, 4, 1, 1), _offering(2, 4, 1, 2, missing=3), _offering(3, 2, 1, 1)
    assert _pick_offering([a, b, c], year=4, branch=1, sec=1) is a
    assert _pick_offering([a, b, c], year=2, branch=1, sec=2) is c  # no II Year Section 2: first II Year Section
    assert _pick_offering([a, b, c], year=4) is b  # the first Section of the year that still needs Reviewers
    assert _pick_offering([], year=4) is None


def test_branch_and_section_choices_follow_the_chosen_year():
    from types import SimpleNamespace as N

    from apps.reviews.views_schedule import _picker_choices

    class Row:  # hashable like a model instance
        pass

    y4, y2, cse, ece, s1, s2 = (Row() for _ in range(6))
    s1.code, s2.code = "I", "II"
    offs = [N(year=y4, branch=cse, section=s1), N(year=y4, branch=ece, section=s2), N(year=y2, branch=cse, section=s2)]
    years, branches, sections = _picker_choices(offs, offs[0])
    assert years == [y4, y2] and branches == [cse, ece] and sections == [s1]


def test_prime_stays_selected_in_the_branch_picker():
    from types import SimpleNamespace as N

    from apps.reviews.views_schedule import _pick_offering, _picker_choices

    class Row:
        pass

    y4, cse, prime_sec, s1 = (Row() for _ in range(4))
    prime_sec.code = "PI"
    s1.code = "V"
    prime = N(pk=1, year=y4, year_id=4, branch=None, branch_id=None, section=prime_sec, section_id=9, missing=1)
    cse_off = N(pk=2, year=y4, year_id=4, branch=cse, branch_id=3, section=s1, section_id=5, missing=0)
    years, branches, sections = _picker_choices([cse_off, prime], prime)
    assert years == [y4]
    assert branches[-1].pk == "prime" and branches[-1].code == "Prime" and cse in branches and len(branches) == 2
    assert sections == [prime_sec]
    assert _pick_offering([cse_off, prime], year=4, branch="prime", sec=9) is prime
    assert _pick_offering([cse_off, prime], year=4, branch=3, sec=5) is cse_off
    _, plain, _ = _picker_choices([cse_off], cse_off)
    assert plain == [cse]


def test_copy_returns_to_the_same_section(client, world):  # noqa: F811
    html = _page(client, world)
    copy_form = html.split('value="copy"', 1)[1].split("</form>", 1)[0] if 'value="copy"' in html else ""
    if copy_form:
        assert f'name="section" value="{world["o"].pk}"' in copy_form
