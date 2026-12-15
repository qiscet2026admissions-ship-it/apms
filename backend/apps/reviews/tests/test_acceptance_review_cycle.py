"""Acceptance: one review from set-up to released results, driven through the pages.

6. Set the evaluation deadline, the documents Batches upload and the rubric.
7. Schedule sessions (date, time, venue) for every Batch.
8. Assign a Reviewer to every Batch; never the Batch's own Mentor.
9. Publish the review for each Section.
10. While it runs: watch evaluations and Milestone/TRL issues.
11. Release results once evaluations are submitted.
12. Repeat for the later reviews.
"""

import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.batches import services as batches
from apps.core import roles
from apps.disputes.models import Challenge
from apps.evaluations import services as evaluations
from apps.evaluations.models import Evaluation
from apps.notifications.models import Notification
from apps.results.models import ResultRelease
from apps.reviews.models import ReviewSession, Venue
from apps.reviews.services import plain as services_plain


def _text(response):
    return response.content.decode()


def _days(n):
    return (timezone.localdate() + datetime.timedelta(days=n)).isoformat()


def _ids(offering, *rolls):
    return [offering.enrollments.get(student__roll_number=r).pk for r in rolls]


@pytest.fixture
def world(client, section, head, semester, make_faculty, file_root):
    """Finalised Batches: Batch 1 (Kumar; 22CS001–003), Batch 2 (Menon; 22CS004–006). Reviewer Shah."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, _ids(o, "22CS001", "22CS002", "22CS003"), _ids(o, "22CS001")[0])
    b2 = batches.create_batch(section["menon"], o, 2, _ids(o, "22CS004", "22CS005", "22CS006"), _ids(o, "22CS004")[0])
    batches.confirm_formation(section["kumar"], o)
    batches.confirm_formation(section["menon"], o)
    client.force_login(head)
    return {
        "o": o,
        "b1": b1,
        "b2": b2,
        "head": head,
        "kumar": section["kumar"],
        "menon": section["menon"],
        "shah": make_faculty("EMP1102", roles=[roles.REVIEWER]),
        "r1": semester.reviews.get(number=1),
        "r2": semester.reviews.get(number=2),
        "r3": semester.reviews.get(number=3),
        "students": section["students"],
    }


# --------------------------------------------------------------------- helpers


def _detail(review):
    return reverse("reviews:detail", args=[review.pk])


def _settings(client, review, **values):
    data = {
        "action": "settings",
        "mentor_score_max": review.mentor_score_max,
        "reviewer_score_max": review.reviewer_score_max,
        "rubric_mode": review.rubric_mode,
        "score_decimals": 2,
        "deadline": _days(14),
        "expected_trl": "",
        "ranking_weight": "",
        **values,
    }
    return client.post(_detail(review), data, follow=True)


def _documents(client, review, names):
    data = {"action": "documents", "doc-TOTAL_FORMS": len(names), "doc-INITIAL_FORMS": 0}
    for i, name in enumerate(names):
        data[f"doc-{i}-name"], data[f"doc-{i}-required"] = name, "on"
    return client.post(_detail(review), data, follow=True)


def _sessions_url(review):
    return reverse("reviews:sessions") + f"?review={review.pk}"


def _venue(client, review, name="Lab 3"):
    client.post(_sessions_url(review), {"action": "venue", "name": name, "capacity": 40})
    return Venue.objects.get(name=name)


def _session(client, review, offering, batch_list, venue, day=-1, start="10:00", minutes=120):
    data = {
        "action": "session",
        "offering": offering.pk,
        "batches": [b.pk for b in batch_list],
        "date": _days(day),
        "start_time": start,
        "minutes": minutes,
        "venue": venue.pk,
    }
    return client.post(_sessions_url(review), data, follow=True)


def _reviewers_url(review):
    return reverse("reviews:reviewer_assignment") + f"?review={review.pk}"


def _reviewer(client, review, batch, faculty):
    data = {"action": "batch", "batch": batch.pk, "reviewer": faculty.pk}
    return client.post(_reviewers_url(review), data, follow=True)


def _publish(client, review, section="ready"):
    return client.post(reverse("reviews:publish", args=[review.pk]), {"section": section}, follow=True)


def _configure(client, w, review, documents=("Presentation slides",)):
    _settings(client, review)
    if documents:
        _documents(client, review, list(documents))


def _ready(client, w, review, day=-1):
    """Steps 6–8 for one review: settings, documents, one session, a Reviewer per Batch."""
    _configure(client, w, review)
    venue = Venue.objects.filter(name="Lab 3").first() or _venue(client, review)
    _session(client, review, w["o"], [w["b1"], w["b2"]], venue, day=day)
    _reviewer(client, review, w["b1"], w["shah"])
    _reviewer(client, review, w["b2"], w["shah"])


def _form_url(review, batch, kind):
    return reverse("evaluations:form", args=[review.pk, batch.pk, kind])


def _marks(evaluation, leave_out=0):
    data = {}
    people = evaluations.members(evaluation.batch)
    for section in evaluation.rubric.sections.all():
        for c in section.criteria.all():
            if section.kind == "GROUP":
                data[f"m-{c.pk}-g"] = c.max_marks
            else:
                for m in people:
                    data[f"m-{c.pk}-{m.pk}"] = c.max_marks
    for key in list(data)[:leave_out]:
        data.pop(key)
    return data


def _evaluate(client, user, review, batch, kind, action="submit", leave_out=0):
    client.force_login(user)
    url = _form_url(review, batch, kind)
    client.get(url)  # opening shows the form; the first save starts the evaluation (T-04)
    evaluation = evaluations.find_or_new(user, review, batch, kind.upper())
    return client.post(url, {"action": action, **_marks(evaluation, leave_out)}, follow=True)


def _evaluate_all(client, w, review):
    for batch, mentor in ((w["b1"], w["kumar"]), (w["b2"], w["menon"])):
        if review.mentor_evaluates:
            _evaluate(client, mentor, review, batch, "mentor")
        _evaluate(client, w["shah"].user, review, batch, "reviewer")
    client.force_login(w["head"])


def _release(client, review, offering):
    url = reverse("results:release") + f"?review={review.pk}"
    return client.post(url, {"offering": offering.pk}, follow=True)


# ------------------------------------------------------------ 6. configure


def test_new_review_lists_what_it_still_needs(client, world):
    page = _text(client.get(_detail(world["r1"])))
    assert "Set the evaluation deadline." in page
    assert "Add the documents Batches must upload." in page
    assert "1 Section</strong> needs sessions and Reviewers." in page  # same count: one line, both links


def test_head_sets_marks_deadline_and_documents(client, world):
    r1 = world["r1"]
    assert "Settings saved." in _text(_settings(client, r1, mentor_score_max=5, reviewer_score_max=5, expected_trl=3))
    r1.refresh_from_db()
    assert (r1.mentor_score_max, r1.reviewer_score_max, r1.expected_trl) == (5, 5, 3)
    assert timezone.localtime(r1.evaluation_deadline).date().isoformat() == _days(14)
    assert "Document checklist saved." in _text(_documents(client, r1, ["Presentation slides", "Design document"]))
    assert list(r1.documents.values_list("name", flat=True)) == ["Presentation slides", "Design document"]
    page = _text(client.get(_detail(r1)))
    assert "Set the evaluation deadline." not in page and "Add the documents" not in page


def test_someone_must_give_marks(client, world):
    page = _text(_settings(client, world["r1"], mentor_score_max=0, reviewer_score_max=0))
    assert "Give the Mentor or the Reviewer some marks." in page


def test_rubric_weights_must_total_100(client, world):
    r1 = world["r1"]
    section = r1.rubrics.get().sections.order_by("order").first()
    criteria = list(section.criteria.all())
    data = {
        "action": "section",
        "rubric": section.rubric_id,
        "section": section.pk,
        "code": section.code,
        "name": section.name,
        "kind": section.kind,
        "weight_pct": 10,
        "cr-TOTAL_FORMS": len(criteria),
        "cr-INITIAL_FORMS": len(criteria),
    }
    for i, c in enumerate(criteria):
        data[f"cr-{i}-name"], data[f"cr-{i}-max_marks"] = c.name, c.max_marks
    assert "Part saved." in _text(client.post(_detail(r1), data, follow=True))
    assert "they must total 100%" in _text(client.get(_detail(r1)))


def test_mentor_and_reviewer_cannot_configure(client, world):
    for user in (world["kumar"], world["shah"].user):
        client.force_login(user)
        page = _text(_settings(client, world["r1"], deadline=_days(30)))
        assert "Your role does not allow this action." in page
    world["r1"].refresh_from_db()
    assert world["r1"].evaluation_deadline is None


# -------------------------------------------------------------- 7. sessions


def test_head_adds_a_venue_and_schedules_every_batch(client, world):
    r1 = world["r1"]
    venue = _venue(client, r1)
    page = _text(_session(client, r1, world["o"], [world["b1"], world["b2"]], venue))
    assert "Session saved." in page
    session = ReviewSession.objects.get()
    assert set(session.batches.values_list("number", flat=True)) == {1, 2}
    assert session.end_time == datetime.time(12, 0)  # 120 minutes


def test_session_needs_a_batch(client, world):
    venue = _venue(client, world["r1"])
    assert "Choose at least one Batch." in _text(_session(client, world["r1"], world["o"], [], venue))


def test_a_batch_gets_one_session_per_review(client, world):
    r1, venue = world["r1"], _venue(client, world["r1"])
    _session(client, r1, world["o"], [world["b1"]], venue)
    page = _text(_session(client, r1, world["o"], [world["b1"]], venue, day=-2))
    assert "Batch 1 already has a Review 1 session." in page


def test_venue_and_people_cannot_be_double_booked(client, world):
    r1 = world["r1"]
    lab, hall = _venue(client, r1, "Lab 3"), _venue(client, r1, "Seminar Hall")
    _session(client, r1, world["o"], [world["b1"]], lab, start="10:00")
    assert "Lab 3 is already booked 10:00–12:00" in _text(
        _session(client, r1, world["o"], [world["b2"]], lab, start="11:00")
    )
    _reviewer(client, r1, world["b1"], world["shah"])
    _reviewer(client, r1, world["b2"], world["shah"])
    page = _text(_session(client, r1, world["o"], [world["b2"]], hall, start="11:00"))
    assert "User EMP1102 is already in Review 1" in page
    assert ReviewSession.objects.count() == 1


def test_session_can_be_cancelled(client, world):
    r1, venue = world["r1"], _venue(client, world["r1"])
    _session(client, r1, world["o"], [world["b1"]], venue)
    session = ReviewSession.objects.get()
    page = client.post(_sessions_url(r1), {"action": "cancel", "session": session.pk}, follow=True)
    assert "Session cancelled." in _text(page)
    session.refresh_from_db()
    assert session.status == "CANCELLED"


# ------------------------------------------------------------- 8. reviewers


def test_head_assigns_a_reviewer_to_each_batch(client, world):
    r1 = world["r1"]
    assert "Reviewer saved for Batch 1." in _text(_reviewer(client, r1, world["b1"], world["shah"]))
    assert r1.reviewer_assignments.get(batch=world["b1"]).reviewer == world["shah"]


def test_a_mentor_never_reviews_own_batch(client, world):
    r1 = world["r1"]
    kumar = world["kumar"].faculty
    page = _text(_reviewer(client, r1, world["b1"], kumar))
    assert "mentors Batch 1 and cannot review it." in page
    assert "Reviewer saved for Batch 2." in _text(_reviewer(client, r1, world["b2"], kumar))  # another Mentor's Batch


def test_reviewer_for_all_of_a_mentors_batches(client, world):
    r1 = world["r1"]
    data = {"action": "mentor", "mentor": world["menon"].faculty.pk, "reviewer": world["kumar"].faculty.pk}
    assert "Reviewer saved for 1 Batch." in _text(client.post(_reviewers_url(r1), data, follow=True))
    assert r1.reviewer_assignments.get(batch=world["b2"]).reviewer.user == world["kumar"]


def test_reviewers_copied_to_the_next_review(client, world):
    r1, r2 = world["r1"], world["r2"]
    _reviewer(client, r1, world["b1"], world["shah"])
    _reviewer(client, r1, world["b2"], world["shah"])
    page = client.post(_reviewers_url(r2), {"action": "copy", "source": r1.pk}, follow=True)
    assert "2 assignments copied from Review 1." in _text(page)
    assert r2.reviewer_assignments.count() == 2


# --------------------------------------------------------------- 9. publish


def test_publish_is_refused_until_ready(client, world):
    page = _text(_publish(client, world["r1"]))
    assert "No Section is ready to schedule" in page
    world["r1"].refresh_from_db()
    assert world["r1"].status == "CONFIGURATION"


def test_head_publishes_and_everyone_is_told(client, world):
    r1 = world["r1"]
    _ready(client, world, r1)
    assert "Publish Review 1 schedule" in _text(client.get(reverse("dashboard:home")))
    page = _text(_publish(client, r1))
    assert "Its students, Mentors and Reviewers are notified." in page
    r1.refresh_from_db()
    assert r1.status == "PUBLISHED" and r1.is_published_for(world["o"])
    for user in (world["students"][0].user, world["kumar"], world["shah"].user):
        assert Notification.objects.filter(user=user, notification_type="review.session").exists()
    assert "already scheduled" in _text(_publish(client, r1, section=world["o"].pk))


def test_scoring_is_fixed_once_published(client, world):
    r1 = world["r1"]
    _ready(client, world, r1)
    _publish(client, r1)
    assert "its scoring and rubric are fixed" in _text(_settings(client, r1, mentor_score_max=8))


def test_mentor_cannot_publish(client, world):
    _ready(client, world, world["r1"])
    client.force_login(world["kumar"])
    _publish(client, world["r1"])
    world["r1"].refresh_from_db()
    assert world["r1"].status == "CONFIGURATION"


# ------------------------------------------------ 10. evaluations and issues


@pytest.fixture
def running(client, world):
    _ready(client, world, world["r1"])
    _publish(client, world["r1"])
    world["r1"].refresh_from_db()
    return world


def test_students_upload_the_review_documents(client, running):
    r1, b1 = running["r1"], running["b1"]
    client.force_login(running["students"][0].user)
    document = r1.documents.get()
    page = client.post(
        reverse("projects:detail", args=[b1.project.pk]) + "?tab=reviews",
        {
            "action": "upload",
            "review": r1.pk,
            "document": document.pk,
            "file": SimpleUploadedFile("slides.pdf", b"%PDF-1.4", content_type="application/pdf"),
        },
        follow=True,
    )
    assert "Presentation slides uploaded (version 1)." in _text(page)
    assert evaluations.missing_documents(r1, b1) == []


def test_evaluators_submit_and_marks_lock(client, running):
    r1, b1 = running["r1"], running["b1"]
    page = _text(_evaluate(client, running["kumar"], r1, b1, "mentor", leave_out=1))
    assert "required mark is missing." in page
    assert "Evaluation submitted and locked." in _text(_evaluate(client, running["kumar"], r1, b1, "mentor"))
    again = _text(_evaluate(client, running["kumar"], r1, b1, "mentor", action="save"))
    assert "submitted and locked" in again


def test_reviewer_never_sees_mentor_marks_and_head_never_edits(client, running):
    r1, b1 = running["r1"], running["b1"]
    _evaluate(client, running["kumar"], r1, b1, "mentor", action="save")
    client.force_login(running["shah"].user)
    assert client.get(_form_url(r1, b1, "mentor")).status_code == 403
    client.force_login(running["head"])
    assert client.get(_form_url(r1, b1, "mentor")).status_code == 200
    evaluation = Evaluation.objects.get(kind="MENTOR", batch=b1)
    before = evaluation.marks.count()
    client.post(_form_url(r1, b1, "mentor"), {"action": "submit", **_marks(evaluation)})
    evaluation.refresh_from_db()
    assert evaluation.status != "SUBMITTED" and evaluation.marks.count() == before


def test_head_watches_progress(client, running):
    r1 = running["r1"]
    _evaluate(client, running["kumar"], r1, running["b1"], "mentor")
    client.force_login(running["head"])
    page = client.get(reverse("evaluations:progress", args=[r1.pk]))
    assert page.status_code == 200
    assert page.context["pending"] == 3  # 2 Batches × Mentor + Reviewer, one submitted
    client.force_login(running["kumar"])
    assert client.get(reverse("evaluations:progress", args=[r1.pk])).status_code == 403


def test_late_evaluations_are_flagged_and_the_head_extends_the_deadline(client, running):
    r1 = running["r1"]
    type(r1).objects.filter(pk=r1.pk).update(evaluation_deadline=timezone.now() - datetime.timedelta(days=1))
    page = _text(_evaluate(client, running["kumar"], r1, running["b1"], "mentor"))
    assert "The evaluation deadline for Review 1 has passed." in page
    client.force_login(running["head"])
    home = _text(client.get(reverse("dashboard:home")))
    assert "Review 1: follow up missing evaluations" in home and "Mentor marks past deadline" in home
    url = reverse("evaluations:progress", args=[r1.pk])
    assert "Evaluation deadline set to" in _text(client.post(url, {"date": _days(3)}, follow=True))
    assert "Evaluation submitted and locked." in _text(_evaluate(client, running["kumar"], r1, running["b1"], "mentor"))


def test_head_reopens_a_submitted_evaluation_for_correction(client, running):
    r1, b1 = running["r1"], running["b1"]
    _evaluate(client, running["kumar"], r1, b1, "mentor")
    evaluation = Evaluation.objects.get(kind="MENTOR", batch=b1)
    client.force_login(running["head"])
    url = reverse("evaluations:progress", args=[r1.pk])
    page = client.post(url, {"action": "reopen", "evaluation": evaluation.pk, "date": _days(2)}, follow=True)
    assert "reopened until" in _text(page)
    assert Notification.objects.filter(user=running["kumar"], notification_type="evaluation.reopened").exists()
    assert "Evaluation submitted and locked." in _text(_evaluate(client, running["kumar"], r1, b1, "mentor"))


def test_reviewer_raises_an_issue_and_it_blocks_release_until_agreed(client, running):
    r1, b1 = running["r1"], running["b1"]
    milestone = r1.semester.milestones.order_by("sequence_no").first()
    client.force_login(running["shah"].user)
    page = client.post(
        reverse("disputes:raise", args=[b1.project.pk]),
        {"review": r1.pk, "milestone": milestone.pk, "trl": 3},
        follow=True,
    )
    assert "Challenge raised. The Mentor has been notified." in _text(page)
    challenge = Challenge.objects.get()

    client.force_login(running["head"])
    assert "Set resolution deadline" in _text(
        client.get(reverse("dashboard:home"))
    )
    detail = reverse("disputes:detail", args=[challenge.pk])
    assert "Resolve-by date saved." in _text(client.post(detail, {"action": "deadline", "date": _days(3)}, follow=True))
    assert "Reminder sent" in _text(client.post(detail, {"action": "remind"}, follow=True))

    _evaluate_all(client, running, r1)
    assert "1 unresolved Milestone/TRL issue." in _text(_release(client, r1, running["o"]))

    client.force_login(running["kumar"])
    assert "Values agreed. The issue is resolved." in _text(client.post(detail, {"action": "accept"}, follow=True))
    b1.project.refresh_from_db()
    assert b1.project.current_trl == 3
    client.force_login(running["head"])
    assert "results released" in _text(_release(client, r1, running["o"]))


# ---------------------------------------------------------------- 11. results


def test_release_waits_for_every_evaluation(client, running):
    r1 = running["r1"]
    _evaluate(client, running["kumar"], r1, running["b1"], "mentor")
    client.force_login(running["head"])
    page = _text(_release(client, r1, running["o"]))
    assert "1 Mentor evaluation pending." in page and "2 Reviewer evaluations pending." in page
    assert not ResultRelease.objects.exists()


def test_head_releases_results_and_the_review_completes(client, running):
    r1 = running["r1"]
    _evaluate_all(client, running, r1)
    assert "Release Review 1 results" in _text(client.get(reverse("dashboard:home")))
    page = _text(_release(client, r1, running["o"]))
    assert "Review 1 results released for" in page
    r1.refresh_from_db()
    assert r1.status == "COMPLETED"
    assert Notification.objects.filter(user=running["students"][0].user, notification_type="result.released").exists()
    assert Notification.objects.filter(user=running["kumar"], notification_type="result.released").exists()
    assert "already released" in _text(_release(client, r1, running["o"]))

    evaluation = Evaluation.objects.filter(review=r1).first()
    url = reverse("evaluations:progress", args=[r1.pk])
    client.post(url, {"action": "reopen", "evaluation": evaluation.pk, "date": _days(2)})
    evaluation.refresh_from_db()
    assert evaluation.status == "SUBMITTED"  # released results are final


def test_only_head_or_admin_release(client, running):
    _evaluate_all(client, running, running["r1"])
    client.force_login(running["kumar"])
    assert client.get(reverse("results:release")).status_code == 403
    assert not ResultRelease.objects.exists()


# ------------------------------------------------------------ 12. next reviews


def test_review_two_reuses_reviewers_and_runs_the_same_way(client, running):
    r1, r2 = running["r1"], running["r2"]
    _evaluate_all(client, running, r1)
    _release(client, r1, running["o"])

    _configure(client, running, r2)
    client.post(_reviewers_url(r2), {"action": "copy", "source": r1.pk})
    venue = r1.sessions.get(offering=running["o"]).venue
    _session(client, r2, running["o"], [running["b1"], running["b2"]], venue, day=-3)
    assert "Scheduled " in _text(_publish(client, r2))
    _evaluate_all(client, running, r2)
    assert "Review 2 results released" in _text(_release(client, r2, running["o"]))


def test_review_three_is_marked_by_the_reviewer_only(client, running):
    r3 = running["r3"]
    assert not r3.mentor_evaluates and r3.reviewer_evaluates
    _ready(client, running, r3, day=-4)
    _publish(client, r3)
    r3.refresh_from_db()
    client.force_login(running["kumar"])
    assert client.get(_form_url(r3, running["b1"], "mentor")).status_code in (403, 404)
    _evaluate_all(client, running, r3)
    assert Evaluation.objects.filter(review=r3, kind="MENTOR").count() == 0
    assert "Review 3 results released" in _text(_release(client, r3, running["o"]))


def test_head_opens_a_rubric_section_to_edit_and_adds_one(client, world):
    r1 = world["r1"]
    rubric = r1.rubrics.get()
    section = rubric.sections.order_by("order").first()
    page = client.get(_detail(r1) + f"?section={section.pk}")
    assert page.status_code == 200 and 'name="cr-0-name"' in _text(page)
    page = client.get(_detail(r1) + f"?add_section={rubric.pk}")
    assert page.status_code == 200 and 'name="cr-0-max_marks"' in _text(page)


def _section_data(section, criteria, **over):
    data = {
        "action": "section",
        "rubric": section.rubric_id,
        "section": section.pk,
        "code": section.code,
        "name": section.name,
        "kind": section.kind,
        "weight_pct": section.weight_pct,
        "cr-TOTAL_FORMS": len(criteria),
        "cr-INITIAL_FORMS": 0,
        **over,
    }
    for i, (name, max_marks) in enumerate(criteria):
        data[f"cr-{i}-name"], data[f"cr-{i}-max_marks"] = name, max_marks
    return data


def test_criteria_rows_added_on_the_page_are_saved(client, world):
    r1 = world["r1"]
    section = r1.rubrics.get().sections.order_by("order").first()
    rows = [("Problem understanding", 5), ("Literature", 5), ("Design", 10), ("Demo", 10), ("Viva", 5)]
    client.post(_detail(r1), _section_data(section, rows), follow=True)
    assert list(section.criteria.values_list("name", "max_marks")) == rows
    assert section.max_marks == 35


def test_removed_and_empty_criterion_rows_are_dropped(client, world):
    r1 = world["r1"]
    section = r1.rubrics.get().sections.order_by("order").first()
    data = _section_data(section, [("Keep", 5), ("Drop", 5), ("", "")])
    data["cr-1-DELETE"] = "on"
    client.post(_detail(r1), data)
    assert list(section.criteria.values_list("name", flat=True)) == ["Keep"]


def test_section_form_carries_what_the_live_totals_need(client, world):
    r1 = world["r1"]
    rubric = r1.rubrics.get()
    first, second = rubric.sections.order_by("order")
    page = _text(client.get(_detail(r1) + f"?section={first.pk}"))
    assert f'data-other-weight="{services_plain(second.weight_pct)}"' in page
    assert "data-section-total" in page and "data-add-row" in page and "cr-__prefix__-name" in page
    page = _text(client.get(_detail(r1) + f"?add_section={rubric.pk}"))
    assert 'data-other-weight="100"' in page


def test_head_reorders_sections(client, world):
    r1 = world["r1"]
    rubric = r1.rubrics.get()
    first, second = rubric.sections.order_by("order")
    client.post(_detail(r1), {"action": "move_down", "section": first.pk})
    assert list(rubric.sections.order_by("order").values_list("pk", flat=True)) == [second.pk, first.pk]
    client.post(_detail(r1), {"action": "move_down", "section": first.pk})  # already last: no change
    client.post(_detail(r1), {"action": "move_up", "section": first.pk})
    assert list(rubric.sections.order_by("order").values_list("pk", flat=True)) == [first.pk, second.pk]
    assert r1.rubrics.get().sections.get(pk=first.pk).order == 1


def test_sections_cannot_be_reordered_once_published(client, world):
    r1 = world["r1"]
    _ready(client, world, r1)
    _publish(client, r1)
    first, second = r1.rubrics.get().sections.order_by("order")
    page = _text(client.post(_detail(r1), {"action": "move_down", "section": first.pk}, follow=True))
    assert "its scoring and rubric are fixed" in page
    assert list(r1.rubrics.get().sections.order_by("order")) == [first, second]


def test_document_rows_added_on_the_page_are_saved_with_required_toggle(client, world):
    r1 = world["r1"]
    page = _text(client.get(_detail(r1)))
    assert "Add document" in page and "doc-__prefix__-name" in page
    data = {"action": "documents", "doc-TOTAL_FORMS": 4, "doc-INITIAL_FORMS": 0}
    for i, (name, required) in enumerate([("Slides", True), ("Report", True), ("Demo video", False), ("", True)]):
        data[f"doc-{i}-name"] = name
        if required:
            data[f"doc-{i}-required"] = "on"
    assert "Document checklist saved." in _text(client.post(_detail(r1), data, follow=True))
    assert list(r1.documents.values_list("name", "required")) == [
        ("Slides", True),
        ("Report", True),
        ("Demo video", False),
    ]
    data = {"action": "documents", "doc-TOTAL_FORMS": 2, "doc-INITIAL_FORMS": 0}
    data.update({"doc-0-name": "Slides", "doc-0-required": "on", "doc-1-name": "Report", "doc-1-DELETE": "on"})
    client.post(_detail(r1), data)
    assert list(r1.documents.values_list("name", flat=True)) == ["Slides"]


def test_missing_required_uploads_warn_but_never_block(client, world):
    r1 = world["r1"]
    _settings(client, r1)
    _documents(client, r1, ["Presentation slides"])
    data = {"action": "documents", "doc-TOTAL_FORMS": 2, "doc-INITIAL_FORMS": 0}
    data.update({"doc-0-name": "Slides", "doc-0-required": "on", "doc-1-name": "Demo video"})
    client.post(_detail(r1), data)  # Demo video optional
    _ready(client, world, r1)
    client.post(_detail(r1), data)
    _publish(client, r1)

    client.force_login(world["kumar"])
    page = _text(client.get(_form_url(r1, world["b1"], "mentor")))
    assert "Missing: Slides</span>" in page and "never stops marking" in page  # optional video not listed
    assert "1 document missing" in _text(client.get(reverse("evaluations:list")))
    assert "Evaluation submitted and locked." in _text(_evaluate(client, world["kumar"], r1, world["b1"], "mentor"))
