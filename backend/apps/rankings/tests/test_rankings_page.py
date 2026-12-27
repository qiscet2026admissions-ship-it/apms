"""The Rankings page: one table, paged, with a student starting on their own row's page."""

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from apps.accounts.models import User
from apps.batches.models import Batch
from apps.rankings import views
from apps.years.models import SemesterProject
from apps.years.tests.test_acceptance_year_end import ended  # noqa: F401  (fixture)

URL = reverse("rankings:index")


def test_no_top_three_cards_repeat_the_table(client, ended):  # noqa: F811
    html = client.get(URL).content.decode()
    assert "card-sm" not in html and "rank-medal" not in html
    assert sum(html.count(f'aria-label="Rank {n}"') for n in (1, 2, 3)) >= 3


def test_the_table_is_paged_and_the_count_is_shown(client, ended, monkeypatch):  # noqa: F811
    monkeypatch.setattr(views, "PAGE_SIZE", 5)
    first = client.get(URL)
    assert len(list(first.context["page"])) == 5 and len(first.context["rows"]) == 18
    assert "1–5 of 18" in first.content.decode()
    last = client.get(URL + "?page=4")
    assert len(list(last.context["page"])) == 3 and "16–18 of 18" in last.content.decode()


def test_a_student_starts_on_the_page_with_their_own_row(client, ended, monkeypatch):  # noqa: F811
    monkeypatch.setattr(views, "PAGE_SIZE", 5)
    rows = client.get(URL).context["rows"]
    last = rows[-1].student.user
    client.force_login(User.objects.get(pk=last.pk))
    response = client.get(URL)
    assert response.context["page"].number == 4
    html = response.content.decode()
    assert 'id="me" class="rank-me" aria-current="true"' in html and ">You</span>" in html
    assert f"Your rank <strong>{rows[-1].rank}</strong>" in html and "page=4#me" in html


def test_one_section_drops_the_repeated_section_line(client, ended):  # noqa: F811
    response = client.get(URL)
    assert response.context["one_section"]
    assert str(ended["offering"]) not in response.content.decode().split("<tbody>")[1]


def test_a_filter_with_one_choice_is_not_shown(client, ended):  # noqa: F811
    html = client.get(URL).content.decode()
    assert 'name="section"' not in html and 'name="branch"' not in html and 'name="year"' not in html


def test_exports_keep_every_filtered_row_not_just_the_page(client, ended, monkeypatch):  # noqa: F811
    monkeypatch.setattr(views, "PAGE_SIZE", 5)
    html = client.get(URL + "?page=2&export=print").content.decode()
    assert html.count("<tr>") >= 18


def test_the_principal_opens_a_project_from_its_title_others_from_the_batch(client, ended, make_user):  # noqa: F811
    """Every title the Principal reads opens its project (BR-345); the other roles' table stays as it is."""

    def rows():
        response = client.get(f"{URL}?kind=batch")
        batches = [row.batch for row in response.context["page"]]
        assert batches and all(batch.project.title for batch in batches)
        links = [
            (f'<a href="{reverse("projects:detail", args=[b.project.pk])}">Batch {b.number}', escape(b.project.title))
            for b in batches
        ]
        return response.content.decode(), links

    html, links = rows()
    assert all(f"{link}</a> · {title}</div>" in html for link, title in links)
    client.force_login(make_user(roles=["PRINCIPAL"]))
    html, links = rows()
    assert all(f"{link} · {title}</a></div>" in html for link, title in links)


def test_a_mentors_choice_of_semesters_never_pairs_every_batch_with_every_other(client, ended):  # noqa: F811
    """With a thousand Batches in the semester the pairs kept a Mentor waiting for 11 seconds."""
    client.force_login(User.objects.get(login_id="EMP1088"))
    with CaptureQueriesContext(connection) as asked:
        semesters = client.get(URL).context["semesters"]
    question = next(q["sql"] for q in asked if q["sql"].startswith('SELECT DISTINCT "years_semesterproject"'))
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT COUNT(*) FROM ({question.replace('DISTINCT ', '', 1)}) AS rows_read")
        rows_read = cursor.fetchone()[0]
    assert semesters == [ended["one"], ended["two"]]
    assert rows_read <= Batch.objects.count() + SemesterProject.objects.count()


def test_ranking_queries_do_not_grow_with_evaluations(ended, django_assert_max_num_queries):  # noqa: F811
    """Scoring loads rubrics, marks, absences and students once, not per evaluation or per Batch."""
    from apps.batches.models import SectionOffering
    from apps.rankings import services

    semester = SectionOffering.objects.get().semester
    with django_assert_max_num_queries(21):  # review seats load once, for Admin moves
        services.compute(semester)
