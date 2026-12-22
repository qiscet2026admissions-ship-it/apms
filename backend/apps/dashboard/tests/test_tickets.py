"""Expected behaviour for open tickets T-02, T-09, T-16 (see ../TICKETS.md and ../TICKETS-PLAN.md)."""

import datetime

from django.urls import reverse
from django.utils import timezone

from apps.dashboard import services as dashboard
from apps.projects import problem
from apps.reviews import scheduling
from apps.reviews.models import Review
from conftest import submit_final

# ------------------------------------------------ T-02 Sections without a Mentor


def _missing_mentors(head, semester):
    from apps.core import roles
    from apps.core.updates import tasks

    return [t for t in tasks(head, roles.HEAD, semester) if t["title"] == "Assign a mentor"]


def test_optional_first_year_does_not_count_as_missing_a_mentor(section, semester, make_student, head):
    make_student("25CS001", year=1, semester=1, section="I")
    match = _missing_mentors(head, semester)
    assert len(match) == 1 and "IV" in match[0]["detail"]  # only IV CSE Section I, not the optional first year


def test_t02_head_is_told_about_sections_without_a_mentor(section, semester, head):
    # The section fixture places 22CS091 in IV CSE Section I, which has no Mentor.
    (match,) = _missing_mentors(head, semester)
    assert match["detail"].endswith("1 student waiting")
    assert match["link"].startswith(reverse("batches:mentor_assignment"))


def test_t02_sections_tile_counts_sections_with_students(section, head):
    stats = {s["label"]: s["value"] for s in dashboard.head(head)["stats"]}
    assert stats["Sections"] == 2  # IV CSE I and II have Active students; neither needs Batches to count


def test_t02_head_dashboard_shows_it(client, section, head):
    client.force_login(head)
    response = client.get(reverse("dashboard:home"))
    (task,) = [t for t in response.context["tasks"]["rows"] if t["text"] == "Assign a mentor"]
    assert task["detail"].endswith("1 student waiting") and task["level"] == "danger"
    assert "Assign a mentor" in response.content.decode()


def test_t02_unfinalised_batches_name_the_section(section, semester, head):
    from apps.core import roles
    from apps.core.updates import tasks

    (task,) = [t for t in tasks(head, roles.HEAD, semester) if t["title"] == "Finalise Batches"]
    assert task["detail"].startswith("IV Year · CSE · Section II")


# ------------------------------------------ T-09 dashboard links to the right tab


def test_t09_problem_definition_links_to_problem_tab(review_world):
    w = review_world
    leader, project = w["b1"].leader.user, w["b1"].project
    problem.save_draft(leader, project, {"title": "Smart Street Light", "description": "D", "objectives": "O"})
    problem.submit(leader, project)
    item = next(i for i in dashboard.mentor(w["kumar"])["attention"] if "Problem definition" in i["text"])
    assert item["link"].endswith("?tab=problem")


def test_t09_final_submission_links_to_final_tab(client, review_world):
    w = review_world
    submit_final(w, w["b1"])
    item = next(i for i in dashboard.mentor(w["kumar"])["attention"] if "Final submission" in i["text"])
    assert item["link"].endswith("?tab=final")
    client.force_login(w["kumar"])
    assert f'href="{item["link"]}"' in client.get(reverse("dashboard:home")).content.decode()


# ------------------------------------ T-16 completed reviews are not "upcoming"


def _session_in(w, days):
    scheduling.save_session(
        w["head"],
        w["r1"],
        w["o"],
        date=timezone.localdate() + datetime.timedelta(days=days),
        start_time=datetime.time(10, 0),
        venue=w["venue"],
        batches=[w["b1"], w["b2"]],
        session=w["session"],
    )


def test_t16_upcoming_session_of_a_running_review_is_listed(review_world):
    """Guard for the T-16 fix."""
    w = review_world
    _session_in(w, 3)
    assert [s.pk for s in dashboard.head(w["head"])["sessions"]] == [w["session"].pk]


def test_t16_completed_review_session_is_not_upcoming(review_world):
    w = review_world
    _session_in(w, 3)
    Review.objects.filter(pk=w["r1"].pk).update(status=Review.Status.COMPLETED)
    assert list(dashboard.head(w["head"])["sessions"]) == []


def test_the_head_sees_a_day_of_120_sessions_as_a_headline_a_short_top_and_a_paged_list(
    review_world, django_assert_max_num_queries
):
    """Scale: 120 sessions on one day stay one headline, three top rows and a paged, venue-filterable list."""
    from apps.reviews.models import ReviewSession, SessionBatch, Venue

    w = review_world
    day = timezone.localdate() + datetime.timedelta(days=2)
    venues = [Venue.objects.create(name=f"Hall {n}") for n in range(8)]
    for n in range(120):
        sess = ReviewSession.objects.create(
            review=w["r1"],
            offering=w["o"],
            date=day,
            venue=venues[n % 8],
            start_time=datetime.time(9 + (n // 40), (n % 4) * 10),
            end_time=datetime.time(9 + (n // 40), 55),
        )
        SessionBatch.objects.create(session=sess, batch=w["b1"])
    with django_assert_max_num_queries(80):
        block = dashboard.today_block(w["r1"].semester, [w["r1"]], {})
    assert block["sessions"] >= 120 and block["venues"] >= 8 and len(block["top"]) == 3
    assert block["page"].paginator.num_pages >= 5  # 25 per page: never one wall of rows
    hall = dashboard.today_block(w["r1"].semester, [w["r1"]], {"venue": str(venues[0].pk)})
    assert hall["page"].paginator.count == 15 and all(
        r["session"].venue_id == venues[0].pk for g in hall["grouped"] for r in g["rows"]
    )
