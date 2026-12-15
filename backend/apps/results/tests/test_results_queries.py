"""The Results tab reads each rubric once, so its query count does not grow with the Batch."""

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.results.tests.test_results_rankings import released, world  # noqa: F401  (fixtures)


def _queries(client, batch, tab):
    with CaptureQueriesContext(connection) as q:
        response = client.get(reverse("projects:detail", args=[batch.project.pk]) + f"?tab={tab}")
    assert response.status_code == 200
    return len(q.captured_queries)


def test_results_tab_queries_do_not_grow_with_students(client, world):  # noqa: F811
    released(world)
    client.force_login(world["head"])
    two, four = _queries(client, world["b1"], "results"), _queries(client, world["b2"], "results")
    assert four <= two, f"2 students: {two} queries, 4 students: {four}"


def test_reviews_tab_queries_do_not_grow_with_students(client, world):  # noqa: F811
    released(world)
    client.force_login(world["head"])
    two, four = _queries(client, world["b1"], "reviews"), _queries(client, world["b2"], "reviews")
    assert four <= two, f"2 students: {two} queries, 4 students: {four}"


def test_results_tab_shows_one_line_per_student_with_tables_on_demand(client, world):  # noqa: F811
    released(world)
    client.force_login(world["head"])
    url = reverse("projects:detail", args=[world["b2"].project.pk]) + "?tab=results"
    html = client.get(url).content.decode()
    assert html.count('<details class="list-group-item disclosure p-0">') == 4  # 4 students, all closed
    assert html.count("<tfoot>") == 4  # each full table is still there, inside its line


def test_a_student_sees_their_marks_in_one_table(client, world):  # noqa: F811
    released(world)
    student = world["b1"].members.first().enrollment.student.user
    client.force_login(student)
    html = client.get(reverse("projects:detail", args=[world["b1"].project.pk]) + "?tab=results").content.decode()
    assert html.count("<tfoot>") == 1
    assert '<details class="list-group-item disclosure p-0"' not in html
