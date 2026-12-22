"""Batches list for the Head: each Section's stage, counts that filter, Year/Branch/Section, Remind Mentors."""

import pytest
from django.urls import reverse

from apps.batches import services, views
from apps.batches.tests.test_batches_list import URL, _cell, _row, _text, many  # noqa: F401  (fixture)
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


def test_sections_show_assignment_progress_once(client, head, long_list):
    client.force_login(head)
    html = _text(client.get(URL))
    cse = "IV Year · CSE · Section II"
    ece = "IV Year · ECE · Section I"
    assert (_cell(html, cse, "assigned"), _cell(html, cse, "students")) == ("3", "6")
    assert (_cell(html, ece, "assigned"), _cell(html, ece, "students")) == ("0", "2")
    assert "Placing students" not in html


def test_no_stage_buttons_in_the_filter_row(client, head, long_list):
    client.force_login(head)
    assert "stage=" not in _text(client.get(URL))


def test_filters_are_year_branch_and_section_and_apply_on_change(client, head, long_list):
    client.force_login(head)
    html = _text(client.get(URL))
    for name in ("year", "branch", "sec"):
        assert f'<select name="{name}"' in html
    assert html.count("data-auto-submit>") == 3 and "js/auto-submit.js" in html
    m = long_list["master"]
    html = _text(client.get(URL + f"&year=all&sec={m['sections']['II'].pk}"))
    assert _row(html, "IV Year · CSE · Section II") and not _row(html, "IV Year · CSE · Section I<")


def test_head_reminds_the_mentors_still_to_confirm(client, head, long_list):
    o = long_list["offering"]
    client.force_login(head)
    assert "Remind 2 Mentors" in _text(client.get(reverse("batches:board", args=[o.pk])))
    client.post(reverse("batches:board", args=[o.pk]), {"action": "remind"})
    reminded = set(Notification.objects.filter(notification_type="batch.remind").values_list("user_id", flat=True))
    assert reminded == {long_list["kumar"].pk, long_list["menon"].pk}


def test_head_reminds_sections_with_allocation_or_confirmation_work(client, head, long_list):
    _place_everyone_in_cse_ii(long_list)
    client.force_login(head)
    client.post(URL + "&year=all", {"action": "remind"})
    reminders = dict(Notification.objects.filter(notification_type="batch.remind").values_list("user_id", "message"))
    assert set(reminders) == {long_list["kumar"].pk, long_list["menon"].pk, long_list["iyer"].user_id}
    assert "Confirm" in reminders[long_list["kumar"].pk]
    assert "Place 2 students" in reminders[long_list["iyer"].user_id]
    assert "Confirm" not in reminders[long_list["iyer"].user_id]


def test_register_reminder_reaches_only_the_selected_section(client, head, long_list):
    _place_everyone_in_cse_ii(long_list)
    o = long_list["offering"]
    url = reverse("batches:formation")
    client.force_login(head)
    page = _text(client.get(url))
    row = _row(page, str(o))
    assert _cell(page, str(o), "confirmed") == "0"
    assert _cell(page, str(o), "mentors") == "2"
    assert "Remind mentors" in row
    client.post(url, {"action": "remind_section", "offering": o.pk})
    reminders = set(Notification.objects.filter(notification_type="batch.remind").values_list("user_id", flat=True))
    assert reminders == {long_list["kumar"].pk, long_list["menon"].pk}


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
    url = reverse("batches:formation")
    response = client.get(url)
    html = _text(response)
    # Finalised sections are links, while open sections show their progress.
    link = _row(html, "IV Year · CSE · Section II")
    assert _cell(html, "IV Year · CSE · Section II", "batches") == "1"
    assert "Finalised" in link and "View batches" in link and "assigned" not in link
    section_i = "IV Year · CSE · Section I"
    assert (_cell(html, section_i, "assigned"), _cell(html, section_i, "students")) == ("0", "1")
    assert response.context["year_totals"]["finalised"] == 1
    assert response.context["year_totals"]["sections"] == 3
    html = _text(client.get(url, {"focus": "pending", "open": "0"}))
    assert not _row(html, "IV Year · CSE · Section II") and _row(html, "IV Year · ECE · Section I")
    finalised = _text(client.get(url, {"focus": "finalised", "open": "0"}))
    assert _row(finalised, "IV Year · CSE · Section II") and not _row(finalised, "IV Year · ECE · Section I")


def test_waiting_section_reads_the_same_on_list_and_board(client, head, long_list):
    _place_everyone_in_cse_ii(long_list)
    o = long_list["offering"]
    client.force_login(head)
    response = client.get(URL + "&year=all")
    html = _text(response)
    assert "Awaiting confirmation" in _row(html, "IV Year · CSE · Section II")
    assert response.context["year_totals"]["awaiting"] == 1
    assert "Awaiting confirmation" in _text(client.get(reverse("batches:board", args=[o.pk])))
    client.force_login(long_list["kumar"])
    assert "Confirm batches" in _text(client.get(URL + "&list=1"))
    board = _text(client.get(reverse("batches:board", args=[o.pk])))
    assert "Confirm Batches</button>" in board and "Confirm batches" not in board
