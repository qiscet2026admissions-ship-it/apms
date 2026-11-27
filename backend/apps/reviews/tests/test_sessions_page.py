"""Review Sessions page: one Section at a time, a fixed number of queries, no writes on load, plain defaults."""

from django.contrib.staticfiles import finders
from django.urls import reverse

from apps.reviews import scheduling
from apps.reviews.tests.test_acceptance_review_cycle import world  # noqa: F401  (fixture)


def _url(w, query=""):
    return reverse("reviews:sessions") + f"?review={w['r1'].pk}{query}"


def _page(client, w, query=""):
    client.force_login(w["head"])
    return client.get(_url(w, query)).content.decode()


def test_one_section_at_a_time_with_year_branch_and_section_pickers(client, world):  # noqa: F811
    o = world["o"]
    html = _page(client, world)
    for name, pk in (("year", o.year_id), ("branch", o.branch_id), ("sec", o.section_id)):
        picker = html.split(f'<select name="{name}"', 1)[1].split("</select>", 1)[0]
        assert f'value="{pk}" selected' in picker and "data-auto-submit" in picker
    assert html.count("Add session</button>") == 1 and "js/auto-submit.js" in html


def test_the_section_card_says_how_many_batches_have_a_session(client, world):  # noqa: F811
    assert "0 of 2 Batches have a session" in _page(client, world)


def test_page_takes_a_fixed_number_of_queries(client, world, django_assert_max_num_queries):  # noqa: F811
    client.force_login(world["head"])
    with django_assert_max_num_queries(30):
        client.get(_url(world))


def test_opening_the_page_does_not_lock_batches(client, world, monkeypatch):  # noqa: F811
    def boom(*a, **k):
        raise AssertionError("the page must not lock Batches on load")

    monkeypatch.setattr(scheduling, "lock_started_formations", boom)
    assert "Add session" in _page(client, world)


def test_plain_defaults_and_no_empty_table(client, world):  # noqa: F811
    html = _page(client, world)
    assert "Choose a venue…" in html and "Select an option" not in html
    assert "No sessions yet." in html and "<th>Date</th>" not in html


def test_no_label_above_the_title(client, world):  # noqa: F811
    assert '<div class="page-pretitle"></div>' in _page(client, world)


def test_saving_returns_to_the_same_section(client, world):  # noqa: F811
    client.force_login(world["head"])
    response = client.post(_url(world), {"action": "venue", "name": "Lab 9", "offering": world["o"].pk})
    assert f"section={world['o'].pk}" in response.url


def test_touch_screens_get_44px_session_controls():
    css = open(finders.find("css/app.css")).read()
    assert ".sessions-page .btn, .sessions-page .form-control, .sessions-page .form-select" in css


# ------------------------------------------------------------------ second pass


def _scheduled(client, w, batches):
    from apps.reviews.models import ReviewSession
    from apps.reviews.tests.test_acceptance_review_cycle import _session, _venue

    client.force_login(w["head"])
    _session(client, w["r1"], w["o"], batches, _venue(client, w["r1"]))
    return ReviewSession.objects.get()


def test_reschedule_opens_below_the_table_not_inside_it(client, world):  # noqa: F811
    session = _scheduled(client, world, [world["b1"]])
    html = _page(client, world, f"&section={world['o'].pk}&edit={session.pk}")
    form_at = html.index(f'name="session" value="{session.pk}"')
    assert html.rindex("</table>", 0, form_at) > html.rindex("<table", 0, form_at)  # the table closed before it
    assert "Reschedule session" in html


def test_a_session_with_every_batch_says_so(client, world):  # noqa: F811
    _scheduled(client, world, [world["b1"], world["b2"]])
    assert "All 2 Batches" in _page(client, world, f"&section={world['o'].pk}")


def test_batch_numbers_read_as_ranges():
    from apps.reviews.views_schedule import _ranges

    assert _ranges([1, 2, 3, 5, 7, 8]) == "1–3, 5, 7–8"
    assert _ranges([4]) == "4"


def test_phone_shows_sessions_as_cards():
    css = open(finders.find("css/app.css")).read()
    assert ".sessions-table tbody tr { display: flex;" in css


def test_opens_on_a_published_section_that_needs_sessions():
    from types import SimpleNamespace as N

    from apps.reviews.views_schedule import _first_to_schedule

    early = N(pk=1, missing=12, year_id=1, branch_id=1, section_id=1)
    published_done = N(pk=2, missing=0, year_id=4, branch_id=1, section_id=1)
    published_open = N(pk=3, missing=4, year_id=4, branch_id=2, section_id=1)
    assert _first_to_schedule([early, published_done, published_open], {2, 3}) is published_open
    assert _first_to_schedule([early, published_done], {2}) is early  # nothing published left: first that needs them


# ------------------------------------------------------------------ convenience


def _second_section(w, master, make_student, make_faculty):
    """IV CSE Section III with one Batch of two students and its own Mentor."""
    from apps.batches import services as batches
    from conftest import enrollment_ids

    for roll in ("22CS301", "22CS302"):
        make_student(roll, section="III")
    iyer = make_faculty("EMP3009")
    batches.assign_mentor(
        w["head"], w["r1"].semester, master["years"][4], master["cse"], master["sections"]["III"], iyer
    )
    o = batches.offering_for(w["r1"].semester, master["years"][4], master["cse"], master["sections"]["III"])
    batches.sync_enrollments(o)
    ids = enrollment_ids(o, "22CS301", "22CS302")
    batches.create_batch(iyer.user, o, 1, ids, ids[0])
    return o


def _add(client, w, offering, batches, **fields):
    from apps.reviews.tests.test_acceptance_review_cycle import _days, _venue

    venue = _venue(client, w["r1"])
    data = {"action": "session", "offering": offering.pk, "batches": [b.pk for b in batches], "date": _days(-1)}
    data.update({"start_time": "10:00", "minutes": "120", "venue": venue.pk, **fields})
    return client.post(_url(w), data), venue


def test_after_a_save_the_next_section_opens_with_the_same_day_and_venue(
    client,
    world,  # noqa: F811
    master,
    make_student,
    make_faculty,  # noqa: F811
):
    nxt = _second_section(world, master, make_student, make_faculty)
    client.force_login(world["head"])
    response, venue = _add(client, world, world["o"], [world["b1"], world["b2"]])
    assert f"section={nxt.pk}" in response.url and "start_time=12%3A00" in response.url
    html = client.get(response.url).content.decode()
    assert "Next: IV Year · CSE · Section III" in html
    assert 'value="12:00"' in html and 'value="120"' in html and f'value="{venue.pk}" selected' in html


def test_a_mistake_keeps_what_was_typed_and_names_the_missing_field(client, world):  # noqa: F811
    client.force_login(world["head"])
    response, _ = _add(client, world, world["o"], [world["b1"]], venue="", start_time="14:30", minutes="90")
    html = client.get(response.url).content.decode()
    assert "Choose a venue." in html and "Enter the date, start time" not in html
    assert 'value="14:30"' in html and 'value="90"' in html


def test_the_header_counts_only_the_chosen_section(client, world, master, make_student, make_faculty):  # noqa: F811
    _second_section(world, master, make_student, make_faculty)
    html = _page(client, world)
    assert "Batches have a session" in html and "Sections scheduled" not in html


def test_batches_fold_into_one_line_and_venues_into_a_disclosure(client, world):  # noqa: F811
    html = _page(client, world)
    assert "All 2 Batches" in html and "Choose Batches" in html
    assert '<details class="card disclosure' in html and "Venues (" in html
    assert "One Section per session." not in html


def test_a_refused_reschedule_stays_open_with_what_was_typed(client, world):  # noqa: F811
    session = _scheduled(client, world, [world["b1"]])
    response = client.post(
        _url(world),
        {
            "action": "session",
            "session": session.pk,
            "offering": world["o"].pk,
            "batches": [world["b1"].pk],
            "date": "",
            "start_time": "15:45",
            "minutes": "75",
            "venue": "",
        },
    )
    assert f"edit={session.pk}" in response.url
    html = client.get(response.url).content.decode()
    assert 'value="15:45"' in html and 'value="75"' in html and "Reschedule session" in html
