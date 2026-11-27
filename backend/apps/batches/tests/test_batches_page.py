"""Batches list for the Head: each Section's stage, counts that filter, Year/Branch/Section, Remind Mentors."""

import re

import pytest
from django.urls import reverse

from apps.batches import services, views
from apps.batches.tests.test_batches_list import URL, _row, _text, many  # noqa: F401  (fixture)
from apps.notifications.models import Notification


@pytest.fixture
def long_list(many):  # noqa: F811
    views.LIST_FILTERS_FROM = 1
    yield many
    views.LIST_FILTERS_FROM = 9


def _place_everyone_in_cse_ii(w):
    from conftest import enrollment_ids

    o = w["offering"]
    ids = enrollment_ids(o, "22CS004", "22CS005", "22CS006")
    services.create_batch(w["menon"], o, 2, ids, ids[0])


def test_each_section_shows_its_stage(client, head, long_list):
    client.force_login(head)
    html = _text(client.get(URL))
    assert "Placing students" in _row(html, "IV Year · ECE · Section I")  # 0 of 2 placed
    assert "Placing students" in _row(html, "IV Year · CSE · Section II")  # 3 of 6 placed


def test_no_stage_buttons_in_the_filter_row(client, head, long_list):
    client.force_login(head)
    assert "stage=" not in _text(client.get(URL))


def test_filters_are_year_branch_and_section_and_apply_on_change(client, head, long_list):
    client.force_login(head)
    html = _text(client.get(URL))
    for name in ("year", "branch", "sec", "todo"):
        assert f'<select name="{name}"' in html
    assert html.count("data-auto-submit>") == 4 and "js/auto-submit.js" in html
    m = long_list["master"]
    html = _text(client.get(URL + f"?year=all&sec={m['sections']['II'].pk}"))
    assert _row(html, "IV Year · CSE · Section II") and not _row(html, "IV Year · CSE · Section I<")


def test_head_reminds_the_mentors_still_to_confirm(client, head, long_list):
    o = long_list["offering"]
    client.force_login(head)
    assert "Remind 2 Mentors" in _text(client.get(reverse("batches:board", args=[o.pk])))
    client.post(reverse("batches:board", args=[o.pk]), {"action": "remind"})
    reminded = set(Notification.objects.filter(notification_type="batch.remind").values_list("user_id", flat=True))
    assert reminded == {long_list["kumar"].pk, long_list["menon"].pk}


def test_head_reminds_every_waiting_section_from_the_list(client, head, long_list):
    _place_everyone_in_cse_ii(long_list)
    client.force_login(head)
    client.post(URL + "?year=all", {"action": "remind"})
    reminded = set(Notification.objects.filter(notification_type="batch.remind").values_list("user_id", flat=True))
    assert reminded == {long_list["kumar"].pk, long_list["menon"].pk}  # only IV CSE II waits for its Mentors


def test_a_mentor_cannot_send_reminders(client, long_list):
    o = long_list["offering"]
    client.force_login(long_list["kumar"])
    html = _text(client.get(reverse("batches:board", args=[o.pk])))
    assert "Remind" not in html
    client.post(reverse("batches:board", args=[o.pk]), {"action": "remind"})
    assert not Notification.objects.filter(notification_type="batch.remind").exists()


def test_board_summary_counts_members_once(long_list, django_assert_max_num_queries):
    from conftest import enrollment_ids

    o = long_list["offering"]
    for n, rolls in ((2, ("22CS004", "22CS005")), (3, ("22CS006",))):
        ids = enrollment_ids(o, *rolls)
        if len(ids) >= services.MIN_SIZE:
            services.create_batch(long_list["menon"], o, n, ids, ids[0])
    with django_assert_max_num_queries(5):
        services.summary(o)


def test_not_finalised_filter_and_status_badges(client, head, long_list):
    from apps.batches.models import SectionOffering

    o = long_list["offering"]
    SectionOffering.objects.filter(pk=o.pk).update(formation_status=SectionOffering.Status.FINALISED)
    client.force_login(head)
    html = _text(client.get(URL + "?year=all"))
    # A finalised Section becomes a link on its Year · Branch line with only its Batch count; the Sections
    # still forming keep their own rows and badges.
    assert not _row(html, "IV Year · CSE · Section II")
    link = re.search(r'<a href="[^"]*">(?:(?!</a>).)*IV Year · CSE · Section II(?:(?!</a>).)*</a>', html, re.S).group(0)
    assert "1 Batch" in link and "Finalised" not in link and "placed" not in link
    assert "Placing students" in _row(html, "IV Year · CSE · Section I")
    assert "1 of 3 Sections finalised" in html
    html = _text(client.get(URL + "?year=all&todo=1"))
    assert not _row(html, "IV Year · CSE · Section II") and _row(html, "IV Year · ECE · Section I")


def test_waiting_section_reads_the_same_on_list_and_board(client, head, long_list):
    _place_everyone_in_cse_ii(long_list)
    o = long_list["offering"]
    client.force_login(head)
    html = _text(client.get(URL + "?year=all"))
    assert "Waiting for Mentors" in _row(html, "IV Year · CSE · Section II")
    assert "1 Section is waiting for its Mentors to confirm." in html
    assert "Waiting for Mentors" in _text(client.get(reverse("batches:board", args=[o.pk])))
    # A Mentor who has not confirmed sees their own action instead.
    client.force_login(long_list["kumar"])
    assert "Needs your confirmation" in _text(client.get(URL + "?list=1"))
    assert "Needs your confirmation" in _text(client.get(reverse("batches:board", args=[o.pk])))
