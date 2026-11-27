"""Release Results page: a fixed number of queries, a summary that filters, one reason per row, Release all ready."""

import pytest
from django.contrib.staticfiles import finders
from django.urls import reverse

from apps.core.permissions import ActionNotAllowed
from apps.results import services as results
from apps.results.models import ResultRelease
from apps.results.tests.test_results_rankings import evaluate_all, world  # noqa: F401  (fixture)


def _page(client, w, query=""):
    client.force_login(w["head"])
    return client.get(reverse("results:release") + f"?review={w['r1'].pk}{query}").content.decode()


# ------------------------------------------------------------------ optimize


def test_readiness_takes_the_same_queries_however_many_batches(world, django_assert_max_num_queries):  # noqa: F811
    with django_assert_max_num_queries(8):
        rows = results.readiness(world["r1"])
    assert rows[0]["batches"] == 2


def test_readiness_still_names_every_blocker(world):  # noqa: F811
    problems = results.readiness(world["r1"])[0]["problems"]
    assert "2 Mentor evaluations pending." in problems and "2 Reviewer evaluations pending." in problems


def test_release_checks_only_its_own_section(world, django_assert_max_num_queries):  # noqa: F811
    w = world
    evaluate_all(w)
    with django_assert_max_num_queries(60):
        results.release(w["head"], w["r1"], w["o"])
    assert ResultRelease.objects.filter(review=w["r1"], offering=w["o"]).exists()


# ------------------------------------------------------------------ distill / layout


def test_summary_counts_filter_the_list(client, world):  # noqa: F811
    html = _page(client, world)
    # Evaluations still to come are pending (yellow); red "Blocked" is kept for an unresolved issue.
    # Chips with no Sections are left out, and so is one that lists the same Sections as "To release" (Pending, All).
    # "To release" counts only Sections ready now; the one still being evaluated has its own chip.
    assert "To release 0<" in html and 'status=open" class="btn btn-sm w-100 btn-primary"' in html  # the default
    assert "Evaluating 1<" in html and "Nothing is ready to release." in html
    assert "Released 0<" not in html and "Ready 0<" not in html and "Blocked 0<" not in html
    assert "Releasing shows" not in html  # no release action on screen, so no footnote


def test_status_filter_hides_other_rows(client, world):  # noqa: F811
    html = _page(client, world, "&status=ready")
    assert "No Section matches these filters." in html


def test_year_branch_and_section_filters(client, world):  # noqa: F811
    html = _page(client, world)
    for name in ("year", "branch", "sec"):
        assert f'<select name="{name}"' in html
    assert "data-auto-submit" in html and "js/auto-submit.js" in html


def test_a_blocked_row_does_not_repeat_its_count_columns(client, world):  # noqa: F811
    html = _page(client, world, "&status=pending")
    row = html.split("<tbody>", 1)[1].split("</tr>", 1)[0]
    assert "0 / 2" in row and "Evaluation open" in row and "Blocked" not in row  # the columns say what is pending
    assert "evaluations pending." not in row and "<details" not in row and "text-truncate" not in row


def test_a_blocker_most_sections_share_is_said_once_above_the_table(client, world):  # noqa: F811
    from apps.results.views import _shared_blocker

    rows = [{"problems": ["Review 1 is not scheduled for this Section."]} for _ in range(3)]
    rows.append({"problems": ["2 Mentor evaluations pending."]})
    shared = _shared_blocker(world["r1"], rows)
    assert shared["count"] == 3 and shared["label"] == "Schedule Sections"
    assert _shared_blocker(world["r1"], rows[2:]) is None  # one each: nothing shared


def test_no_label_above_the_title(client, world):  # noqa: F811
    assert '<div class="page-pretitle"></div>' in _page(client, world)


# ------------------------------------------------------------------ harden


def test_release_all_ready_releases_every_ready_section(client, world):  # noqa: F811
    w = world
    evaluate_all(w)
    html = _page(client, w)
    assert 'value="release_ready"' in html and "Release 1 ready Section" in html
    response = client.post(reverse("results:release") + f"?review={w['r1'].pk}", {"action": "release_ready"})
    assert response.status_code == 302 and ResultRelease.objects.filter(review=w["r1"]).count() == 1


def test_release_ready_with_nothing_ready_says_so(world):  # noqa: F811
    with pytest.raises(ActionNotAllowed, match="No Section is ready"):
        results.release_ready(world["head"], world["r1"], [world["o"]])


def test_release_ready_releases_only_the_sections_on_screen(client, world):  # noqa: F811
    """The button counts the filtered Sections, so it must release only those: a release cannot be undone."""
    from apps.academics.models import YearDefinition

    w = world
    evaluate_all(w)
    other_year = YearDefinition.objects.exclude(pk=w["o"].year_id).first()
    client.force_login(w["head"])
    client.post(reverse("results:release") + f"?review={w['r1'].pk}&year={other_year.pk}", {"action": "release_ready"})
    assert not ResultRelease.objects.filter(review=w["r1"]).exists()  # its ready Section was not on screen


# ------------------------------------------------------------------ adapt


def test_phone_shows_sections_as_cards_and_reasons_wrap():
    css = open(finders.find("css/app.css")).read()
    assert ".release-table tbody tr { display: flex;" in css
    assert ".release-table .release-status { white-space: normal;" in css


def test_summary_counts_only_the_sections_the_filters_show(client, world):  # noqa: F811
    from apps.academics.models import YearDefinition

    other = YearDefinition.objects.exclude(pk=world["o"].year_id).first()
    html = _page(client, world, f"&year={other.pk}")
    assert "To release 0<" in html and "Evaluating 1<" not in html and "To release 1<" not in html


def test_an_empty_chip_shows_only_while_chosen_and_a_repeat_shows_as_the_chip_it_repeats(client, world):  # noqa: F811
    html = _page(client, world, "&status=released")
    assert "Released 0<" in html and 'status=released" class="btn btn-sm w-100 btn-primary"' in html
    html = _page(client, world, "&status=pending")
    assert 'status=pending" class="btn btn-sm w-100 btn-primary"' in html and "Evaluating 1<" in html


def test_an_unscheduled_section_links_to_its_row_on_the_review_page(client, world):  # noqa: F811
    """Nothing scheduled: only the banner and its one button (to the Section's row), no list of rows."""
    from apps.reviews.models import SectionPublication

    SectionPublication.objects.filter(review=world["r1"]).delete()
    html = _page(client, world)
    banner = html.split('id="shared-blocker"', 1)[1].split("</div>\n</div>", 1)[0]
    o = world["o"].pk
    target = f"{reverse('reviews:detail', args=[world['r1'].pk])}?tab=sections&amp;sec={o}#sec-{o}"
    assert f'href="{target}" class="btn btn-sm">Schedule<' in banner
    assert "is not scheduled for it yet" in banner
    assert "<tbody>" not in html and "To release" not in html


def test_unscheduled_sections_are_not_to_release(client, world):  # noqa: F811
    from apps.results.views import STATUS_SETS

    assert "unscheduled" not in STATUS_SETS["open"]


def test_a_branch_not_in_the_chosen_year_is_dropped(client, world):  # noqa: F811
    from apps.academics.models import YearDefinition

    other_year = YearDefinition.objects.exclude(pk=world["o"].year_id).first()
    html = _page(client, world, f"&year={other_year.pk}&branch={world['o'].branch_id}")
    assert f'<option value="{world["o"].branch_id}" selected' not in html
