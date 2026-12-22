"""Project → Problem: the similarity panel as each viewer gets it (analysis/project-idea-similarity-plan.md, "Who can
see the results"). Students get a count; the Batch's Mentor, the Head of Projects and Admin get the matches, each row
showing only what that viewer may already read; nobody else gets anything."""

import datetime
import re
import time

import pytest
from django.urls import reverse

from apps.accounts import services as accounts
from apps.accounts.models import User
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.core import roles
from apps.projects import similarity, similarity_panel, similarity_worker
from apps.projects.models import SimilarityText
from apps.projects.tests import test_similarity
from apps.projects.tests.test_similarity import FakeModels, approve, brief, propose
from apps.reviews.models import ReviewSession, SectionPublication, SessionBatch, Venue
from conftest import enrollment_ids

world = test_similarity.world  # the three Batches of one Section


@pytest.fixture(autouse=True)
def worker(settings, monkeypatch):
    settings.APMS_SIMILARITY_ENABLED = True
    models = FakeModels()
    worker = similarity_worker.Worker(make_models=lambda: (models.ask, models.embed))
    monkeypatch.setattr(similarity_worker, "_worker", worker)
    return worker


def finish(worker):
    worker.kick()
    while worker.run_once():
        pass


@pytest.fixture
def people(world, section, make_user):
    users = {s.roll_number: s.user for s in section["students"]}
    return {
        "kumar": section["kumar"],
        "menon": section["menon"],
        "a_member": users["22CS002"],
        "b_member": users["22CS004"],
        "c_member": users["22CS006"],
        "admin": make_user("ADM01", roles=[roles.ADMIN]),
    }


def get(client, user, project, kind=""):
    client.force_login(user)
    query = f"?kind={kind}" if kind else ""
    return client.get(reverse("projects:similar", args=[project.pk]) + query)


def words(html):
    """What a reader sees: tags dropped, spaces collapsed."""
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def text(response):
    assert response.status_code == 200, response.status_code
    return response.content.decode()


def page(client, user, project, query=""):
    client.force_login(user)
    return client.get(reverse("projects:detail", args=[project.pk]) + "?tab=problem" + query).content.decode()


def check(client, user, project, fields, source="draft", **extra):
    client.force_login(user)
    return client.post(reverse("projects:similar_check", args=[project.pk]), {"source": source, **fields, **extra})


def token_of(response):
    html = text(response)
    return html.split('data-token="', 1)[1].split('"', 1)[0]


def polled(client, user, project, token):
    client.force_login(user)
    return client.get(reverse("projects:similar_preview", args=[project.pk, token]))


# ------------------------------------------------------------------------------------------------ what each sees


def test_the_mentor_sees_which_batches_repeat_the_idea_and_its_students_only_the_count(client, world, people, worker):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="with sensors"))
    approve(world["c"], brief("storm"))
    finish(worker)
    mentor = text(get(client, people["kumar"], world["a"]))
    assert "1 of 2 other Batches has this idea" in words(mentor)
    assert "Batch 2" in mentor and people["menon"].full_name in mentor
    assert "Parking help with sensors" in mentor
    assert reverse("projects:detail", args=[world["b"].pk]) in mentor
    response = get(client, people["a_member"], world["a"])
    student = text(response)
    assert "1 of 2 other Batches has this idea" in words(student)
    for leak in ("Batch 2", people["menon"].full_name, "with sensors", f"/projects/{world['b'].pk}/", "Storm"):
        assert leak not in student
    assert "no-store" in response["Cache-Control"]


def test_reviewers_heads_of_department_other_mentors_and_other_batches_get_nothing(
    client,
    world,
    people,
    worker,
    head,
    master,
    make_faculty,
):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    finish(worker)
    hod_faculty = make_faculty("EMP1300", roles=[roles.MENTOR])
    accounts.appoint_hod(
        head, faculty=hod_faculty, login_id="HOD_CSE", initial_password="Start-Here-2026!", branches=[master["cse"]]
    )
    hod = User.objects.get(login_id="HOD_CSE")
    hod.must_change_password = False
    hod.save()
    for outsider in (people["menon"], people["b_member"], hod):
        assert get(client, outsider, world["a"]).status_code == 403
        assert "Similar project ideas" not in page(client, outsider, world["a"])
    assert "Similar project ideas" in page(client, people["kumar"], world["a"])


def test_a_count_is_drawn_as_a_ring_that_fills_with_the_share_of_other_batches(client, world, people, worker):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="with sensors"))
    approve(world["c"], brief("storm"))
    assert "pd-ring" not in text(get(client, people["kumar"], world["a"]))  # still checking: words only, never a ring
    finish(worker)
    for viewer in (people["kumar"], people["a_member"]):
        html = text(get(client, viewer, world["a"]))
        assert 'aria-label="50% of the other Batches"' in html
        assert 'stroke-dasharray="88.0 176"' in html  # half of the ring's 175.9
        assert "1 of 2 other Batches has this idea" in words(html)
    html = text(get(client, people["kumar"], world["c"]))  # no match: an empty ring around a 0
    assert "No clear matches among 2 other Batches" in words(html)
    assert 'aria-label="0% of the other Batches"' in html and "pd-ring-fill" not in html


def test_each_matching_batch_carries_a_dot_for_its_status(client, world, people, worker):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    propose(world["b"], people["b_member"], brief("parking", words="as proposed"))
    approve(world["c"], brief("parking", words="too"))
    finish(worker)
    html = text(get(client, people["kumar"], world["a"]))
    assert html.count("pd-similar-dot is-both") == 1 and html.count("pd-similar-dot is-approved") == 1


@pytest.mark.parametrize(
    ("count", "others", "arc", "label", "digits"),
    [
        (1, 970, "3.0", "0.1% of the other Batches", 1),  # a single match still shows as a sliver
        (0, 970, "", "0% of the other Batches", 1),
        (48, 48, "175.9", "100% of the other Batches", 2),
        (120, 970, "21.8", "12% of the other Batches", 3),
    ],
)
def test_the_ring_is_drawn_from_the_count_and_the_other_batches(count, others, arc, label, digits):
    drawn = similarity_panel.ring(similarity.Result("counted", similarity.APPROVED, count=count, others=others))
    assert (drawn["arc"], drawn["label"], drawn["digits"], drawn["count"]) == (arc, label, digits, count)


def test_only_a_finished_count_is_drawn():
    for state in ("checking", "vague", "failed", "incomplete", "none"):
        assert similarity_panel.ring(similarity.Result(state, similarity.APPROVED)) is None


@pytest.mark.parametrize(
    ("count", "others", "line"),
    [
        (1, 1, "1 of 1 other Batch has this idea"),
        (1, 48, "1 of 48 other Batches has this idea"),
        (3, 48, "3 of 48 other Batches have this idea"),
        (0, 1, "No clear matches among 1 other Batch"),
        (0, 48, "No clear matches among 48 other Batches"),
    ],
)
def test_a_count_reads_as_a_plain_sentence(count, others, line):
    assert similarity_panel.say(similarity.Result("counted", similarity.APPROVED, count=count, others=others)) == (
        line,
        "",
    )


def test_a_pending_idea_stays_with_its_mentor_and_an_approved_title_never_stands_in_for_it(
    client,
    world,
    people,
    worker,
    head,
):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("storm"))
    propose(world["b"], people["b_member"], brief("parking", words="as proposed"))
    finish(worker)
    for viewer in (people["kumar"], head):
        html = text(get(client, viewer, world["a"]))
        assert "1 of 1 other Batch has this idea" in words(html)
        assert "Pending" in html and "Contact the Mentor to compare proposals." in html
        assert "pd-similar-dot is-pending" in html
        assert "Storm help" not in html and "as proposed" not in html
    assert "Parking help as proposed" in text(get(client, people["admin"], world["a"]))


def test_a_mentor_outside_the_section_sees_only_the_published_title(
    client,
    world,
    people,
    worker,
    head,
    master,
    make_student,
    make_faculty,
    semester,
):
    make_student("22CS092", section="I")
    shah = make_faculty("EMP1200")
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], shah)
    other = SectionOffering.objects.get(section=master["sections"]["I"])
    batches.sync_enrollments(other)
    pair = enrollment_ids(other, "22CS091", "22CS092")
    elsewhere = batches.create_batch(shah.user, other, 1, pair, pair[0]).project
    approve(world["a"], brief("parking"))
    approve(elsewhere, brief("parking", words="elsewhere"))
    finish(worker)
    html = text(get(client, people["kumar"], world["a"]))
    assert "Parking help elsewhere" in html and shah.user.full_name in html
    assert f"/projects/{elsewhere.pk}/" not in html
    assert "people with a parking problem" not in html  # no reason without the definition


def test_a_shared_review_venue_comes_first_and_never_changes_the_count(client, world, people, worker, semester):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    approve(world["c"], brief("parking", words="once more"))
    finish(worker)
    review = semester.reviews.get(number=1)
    offering = world["section"]["offering"]
    lab, hall = Venue.objects.create(name="Lab 3"), Venue.objects.create(name="Hall 1")
    day = datetime.date(2026, 9, 1)

    def session(venue, *projects):
        s = ReviewSession.objects.create(
            review=review,
            offering=offering,
            date=day,
            start_time=datetime.time(10),
            end_time=datetime.time(11),
            venue=venue,
        )
        for project in projects:
            SessionBatch.objects.create(session=s, batch=project.batch)
        return s

    shared = session(lab, world["a"], world["c"])
    session(hall, world["b"])

    def order():
        html = text(get(client, people["kumar"], world["a"]))
        assert "2 of 2 other Batches have this idea" in words(html)
        return html.index("Batch 3") < html.index("Batch 2"), "Same venue, Review 1" in html

    assert order() == (False, False)  # the schedule is not out yet
    SectionPublication.objects.create(review=review, offering=offering)
    assert order() == (True, True)
    shared.status = ReviewSession.Status.CANCELLED
    shared.save()
    assert order() == (False, False)


# ------------------------------------------------------------------------------------------------ private checks


def test_a_private_check_is_seen_only_by_whoever_asked_and_counts_for_nobody_else(client, world, people, worker):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    finish(worker)
    started = check(client, people["c_member"], world["c"], brief("parking", words="our draft"))
    assert "Private preview" in text(started) and "Checking" in text(started)
    token = token_of(started)
    finish(worker)
    html = text(polled(client, people["c_member"], world["c"], token))
    assert "2 of 2 other Batches have this idea" in words(html)
    assert 'class="pd-ring is-small"' in html and 'aria-label="100% of the other Batches"' in html
    assert "Batch 1" not in html and people["kumar"].full_name not in html
    assert polled(client, User.objects.get(login_id="22CS007"), world["c"], token).status_code == 404
    assert polled(client, people["kumar"], world["c"], token).status_code == 404
    assert not SimilarityText.objects.filter(fields__title="Parking help our draft").exists()
    assert "1 of 1 other Batch has this idea" in words(text(get(client, people["kumar"], world["a"])))


def test_only_those_who_may_edit_the_text_can_check_it_unsaved(client, world, people, worker):
    approve(world["a"], brief("parking"))
    draft = brief("storm")
    assert check(client, people["menon"], world["c"], draft, source="define").status_code == 403
    assert check(client, people["b_member"], world["c"], draft).status_code == 403
    assert check(client, people["c_member"], world["c"], draft, source="define").status_code == 403
    assert check(client, people["kumar"], world["c"], draft, source="define").status_code == 200


def test_the_mentor_can_check_edits_to_a_waiting_proposal(client, world, people, worker):
    approve(world["b"], brief("storm"))
    propose(world["a"], people["a_member"], brief("parking"))
    finish(worker)
    edits = {f"edit-{key}": value for key, value in brief("storm", words="instead").items()}
    started = check(client, people["kumar"], world["a"], edits, source="review", editing="1")
    finish(worker)
    html = text(polled(client, people["kumar"], world["a"], token_of(started)))
    assert "1 of 1 other Batch has this idea" in words(html)


def test_an_incomplete_check_names_what_is_missing(client, world, people, worker):
    approve(world["a"], brief("parking"))
    html = text(check(client, people["c_member"], world["c"], {"title": "Parking help"}))
    assert "Add the problem description and objectives" in html


# ------------------------------------------------------------------------------------------------------- states


def test_an_unfinished_check_never_reads_as_zero(client, world, people, worker):
    approve(world["a"], {"title": "Parking help", "description": "", "objectives": ""})
    approve(world["b"], brief("parking"))
    approve(world["c"], brief("storm"))
    waiting = text(get(client, people["menon"], world["b"]))
    assert "Checking" in waiting and "0%" not in waiting
    finish(worker)
    assert "No clear matches among 1 other Batch" in words(text(get(client, people["menon"], world["b"])))
    assert "Add the problem description and objectives" in text(get(client, people["kumar"], world["a"]))


def test_a_failed_check_offers_a_retry_that_reads_it_again(client, world, people, worker):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    finish(worker)
    SimilarityText.objects.update(state=SimilarityText.State.FAILED, failures=3)
    html = text(get(client, people["kumar"], world["a"]))
    assert "Check unavailable" in html and "Retry" in html
    client.post(reverse("projects:similar_retry", args=[world["a"].pk]), {"kind": "approved"})
    assert "Checking" in text(get(client, people["kumar"], world["a"]))
    finish(worker)
    assert "1 of 1 other Batch has this idea" in words(text(get(client, people["kumar"], world["a"])))


def test_the_problem_tab_opens_on_the_proposed_idea_and_can_switch_to_the_approved_one(client, world, people, worker):
    approve(world["a"], brief("storm"))
    propose(world["a"], people["a_member"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    finish(worker)
    for viewer in (people["kumar"], people["a_member"]):
        html = page(client, viewer, world["a"])
        assert "Similar project ideas" in html and "1 of 1 other Batch has this idea" in words(html)
        assert "No clear matches among 1 other Batch" in words(text(get(client, viewer, world["a"], "approved")))
        assert "No clear matches among 1 other Batch" in words(page(client, viewer, world["a"], "&similar=approved"))


def test_the_panel_stays_away_while_the_check_is_off_or_the_semester_is_closed(client, world, people, worker, settings):
    approve(world["a"], brief("parking"))
    settings.APMS_SIMILARITY_ENABLED = False
    assert "Similar project ideas" not in page(client, people["kumar"], world["a"])
    assert get(client, people["kumar"], world["a"]).status_code == 404
    settings.APMS_SIMILARITY_ENABLED = True
    semester = world["a"].semester
    semester.status = semester.Status.COMPLETED
    semester.save()
    assert "Similar project ideas" not in page(client, people["kumar"], world["a"])
    assert get(client, people["kumar"], world["a"]).status_code == 403


def test_a_paused_check_says_when_it_resumes_instead_of_waiting_silently(client, world, people, worker):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    worker.paused_until, worker.limited = time.time() + 3600, True
    for response in (
        get(client, people["kumar"], world["a"]),
        check(client, people["c_member"], world["c"], brief("storm")),
    ):
        html = text(response)
        assert "Checking" in html and "Resumes at" in html and "data-poll" not in html
