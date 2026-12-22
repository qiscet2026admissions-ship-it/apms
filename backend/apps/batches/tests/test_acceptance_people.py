"""Acceptance: Mentors and Batches, driven through the pages.

4. The Head assigns Mentors to each Section (year, branch, section).
5. The Mentors form and finalise the Batches; the Head watches progress.
   Reopening is a joint Mentor action.
"""

import pytest
from django.urls import reverse

from apps.batches import services
from apps.batches.models import Batch, MentorAssignment, SectionOffering
from apps.core import roles
from apps.notifications.models import Notification

ROLLS = [f"22CS0{n:02d}" for n in range(1, 7)]


def _text(response):
    return response.content.decode()


# ------------------------------------------------------------ 4. assign Mentors


@pytest.fixture
def cohort(semester, master, make_student, make_faculty):
    """Active year; IV CSE Section II has six Active students and no Mentor yet."""
    for roll in ROLLS:
        make_student(roll)
    make_student("22CS090", status="DETAINED")
    return {
        "semester": semester,
        "kumar": make_faculty("EMP1088"),
        "menon": make_faculty("EMP1090"),
        "where": {
            "year": master["years"][4].pk,
            "branch": master["cse"].pk,
            "section": master["sections"]["II"].pk,
        },
    }


def _mentors_url(semester):
    return reverse("batches:mentor_assignment") + f"?semester={semester.pk}"


def _assign(client, cohort, faculty):
    data = {"action": "assign", "faculty": faculty.pk, **cohort["where"]}
    return client.post(_mentors_url(cohort["semester"]), data, follow=True)


def test_mentors_page_needs_an_active_year(client, head):
    from apps.years import services as years

    years.create_year(head, 2026)  # still a Draft
    client.force_login(head)
    response = client.get(reverse("batches:mentor_assignment"), follow=True)
    assert "Activate an academic year before assigning Mentors." in _text(response)


def test_mentors_page_lists_each_section_with_students(client, head, cohort):
    client.force_login(head)
    page = _text(client.get(reverse("batches:mentor_assignment")))
    assert "No Mentor" in page
    assert not SectionOffering.objects.exists()  # created on the first assignment


def test_head_assigns_two_mentors_and_each_is_notified(client, head, cohort):
    client.force_login(head)
    assert "User EMP1088 assigned to IV Year · CSE · Section II." in _text(_assign(client, cohort, cohort["kumar"]))
    _assign(client, cohort, cohort["menon"])
    offering = SectionOffering.objects.get()
    assert set(offering.mentor_assignments.filter(active=True).values_list("faculty__employee_id", flat=True)) == {
        "EMP1088",
        "EMP1090",
    }
    for mentor in ("kumar", "menon"):
        assert Notification.objects.filter(user=cohort[mentor].user, notification_type="mentor.assigned").exists()


def test_the_same_mentor_cannot_be_assigned_twice(client, head, cohort):
    client.force_login(head)
    _assign(client, cohort, cohort["kumar"])
    assert "already mentors this Section" in _text(_assign(client, cohort, cohort["kumar"]))
    assert MentorAssignment.objects.count() == 1


def test_only_active_mentors_can_be_assigned(client, head, cohort, make_faculty):
    client.force_login(head)
    reviewer_only = make_faculty("EMP1102", roles=[roles.REVIEWER])
    inactive = make_faculty("EMP1103", status="INACTIVE")
    for faculty in (reviewer_only, inactive):
        assert "is not an active Mentor." in _text(_assign(client, cohort, faculty))
    assert not MentorAssignment.objects.exists()


def test_mentor_without_batches_can_be_removed(client, head, cohort):
    client.force_login(head)
    _assign(client, cohort, cohort["kumar"])
    assignment = MentorAssignment.objects.get()
    page = client.post(_mentors_url(cohort["semester"]), {"action": "remove", "assignment": assignment.pk}, follow=True)
    assert "User EMP1088 removed from IV Year · CSE · Section II." in _text(page)
    assignment.refresh_from_db()
    assert not assignment.active


def test_mentor_with_batches_is_replaced_not_removed(client, head, cohort):
    client.force_login(head)
    _assign(client, cohort, cohort["kumar"])
    offering = SectionOffering.objects.get()
    services.sync_enrollments(offering)
    ids = _ids(offering, *ROLLS[:3])
    services.create_batch(cohort["kumar"].user, offering, 1, ids, ids[0])
    assignment = MentorAssignment.objects.get()
    page = client.post(_mentors_url(cohort["semester"]), {"action": "remove", "assignment": assignment.pk}, follow=True)
    assert "Replace the Mentor instead." in _text(page)

    url = reverse("batches:replace_mentor", args=[assignment.pk])
    assert "User EMP1090" in _text(client.get(url))
    page = _text(client.post(url, {"faculty": cohort["menon"].pk}, follow=True))
    assert "User EMP1090 now mentors" in page
    assert Batch.objects.get().mentor.employee_id == "EMP1090"
    assignment.refresh_from_db()
    assert not assignment.active
    assert Notification.objects.filter(user=cohort["menon"].user, title__contains="Batch 1").exists()


def test_replacing_with_the_same_mentor_is_refused(client, head, cohort):
    client.force_login(head)
    _assign(client, cohort, cohort["kumar"])
    assignment = MentorAssignment.objects.get()
    url = reverse("batches:replace_mentor", args=[assignment.pk])
    assert "Choose a different Mentor." in _text(client.post(url, {"faculty": cohort["kumar"].pk}, follow=True))


def test_mentor_and_reviewer_cannot_assign_mentors(client, cohort, make_faculty):
    client.force_login(cohort["kumar"].user)
    assert client.get(reverse("batches:mentor_assignment")).status_code == 403
    client.force_login(make_faculty("EMP1102", roles=[roles.REVIEWER]).user)
    assert _assign(client, cohort, cohort["kumar"]).status_code == 403
    assert not MentorAssignment.objects.exists()


def test_semester_two_mentors_can_be_set_up_in_advance(client, head, cohort, make_student):
    sem_two = cohort["semester"].academic_year.semesters.get(semester_no=2)
    make_student("22CS201", semester=8)
    client.force_login(head)
    page = client.post(
        _mentors_url(sem_two), {"action": "assign", "faculty": cohort["kumar"].pk, **cohort["where"]}, follow=True
    )
    assert "User EMP1088 assigned to IV Year · CSE · Section II." in _text(page)
    assert SectionOffering.objects.get(semester=sem_two).student_semester_no == 8


# ----------------------------------------------------------- 5. form Batches


def _ids(offering, *rolls):
    return [offering.enrollments.get(student__roll_number=r).pk for r in rolls]


@pytest.fixture
def section(client, head, cohort):
    """Both Mentors assigned through the Head's page."""
    client.force_login(head)
    _assign(client, cohort, cohort["kumar"])
    _assign(client, cohort, cohort["menon"])
    client.logout()
    offering = SectionOffering.objects.get()
    services.sync_enrollments(offering)  # as when a Mentor first opens the board
    return {**cohort, "offering": offering, "head": head}


def _board(offering):
    return reverse("batches:board", args=[offering.pk])


def _create(client, offering, number, rolls, leader):
    data = {"action": "create", "number": number, "members": _ids(offering, *rolls)}
    if leader:
        data["leader"] = _ids(offering, leader)[0]
    return client.post(_board(offering), data, follow=True)


def _act(client, offering, action):
    return client.post(_board(offering), {"action": action}, follow=True)


def _form_both(client, section):
    o = section["offering"]
    client.force_login(section["kumar"].user)
    _create(client, o, 1, ROLLS[:3], ROLLS[0])
    client.force_login(section["menon"].user)
    _create(client, o, 2, ROLLS[3:], ROLLS[3])


def _finalise(client, section):
    _form_both(client, section)
    for mentor in ("kumar", "menon"):
        client.force_login(section[mentor].user)
        _act(client, section["offering"], "confirm")


def test_mentor_opens_form_batches_and_sees_only_eligible_students(client, section):
    client.force_login(section["kumar"].user)
    response = client.get(reverse("batches:formation"))
    assert response.url == _board(section["offering"])
    page = _text(client.get(response.url))
    for roll in ROLLS:
        assert roll in page
    assert "22CS090" not in page  # Detained
    assert "Create Batch" in page


def test_mentor_creates_a_batch_with_a_leader(client, section):
    o = section["offering"]
    client.force_login(section["kumar"].user)
    assert "Batch 1 created." in _text(_create(client, o, 1, ROLLS[:3], ROLLS[1]))
    batch = Batch.objects.get()
    assert batch.leader.roll_number == ROLLS[1] and batch.members.count() == 3
    assert batch.mentor.employee_id == "EMP1088" and batch.formation_status == "FORMING"


@pytest.mark.parametrize(
    "number, rolls, leader, message",
    [
        (1, ROLLS[:1], ROLLS[0], "A Batch needs at least 2 students (selected 1)."),
        (1, ROLLS[:3], None, "Choose a Batch Leader."),
        (1, ROLLS[:2], ROLLS[2], "The Leader must be one of the ticked students."),
        (0, ROLLS[:2], ROLLS[0], "Batch numbers start at 1."),
    ],
)
def test_batch_rules_are_explained(client, section, number, rolls, leader, message):
    client.force_login(section["kumar"].user)
    o = section["offering"]
    if leader and leader not in rolls:  # leader outside the selection
        data = {"action": "create", "number": number, "members": _ids(o, *rolls), "leader": _ids(o, leader)[0]}
        page = _text(client.post(_board(o), data, follow=True))
    else:
        page = _text(_create(client, o, number, rolls, leader))
    assert message in page
    assert not Batch.objects.exists()


def test_large_batch_can_be_created_edited_and_finalised(client, section, make_student):
    make_student("22CS007")
    make_student("22CS008")
    o = section["offering"]
    services.sync_enrollments(o)
    client.force_login(section["kumar"].user)
    rolls = [*ROLLS, "22CS007", "22CS008"]
    assert "Batch 1 created." in _text(_create(client, o, 1, rolls[:7], ROLLS[0]))
    batch = o.batches.get(number=1)
    assert batch.members.count() == 7

    edit = reverse("batches:edit", args=[batch.pk])
    data = {"number": 1, "members": _ids(o, *rolls), "leader": _ids(o, ROLLS[0])[0]}
    assert "Batch 1 saved." in _text(client.post(edit, data, follow=True))
    assert batch.members.count() == 8

    for mentor in ("kumar", "menon"):
        client.force_login(section[mentor].user)
        _act(client, o, "confirm")
    batch.refresh_from_db()
    assert batch.formation_status == Batch.Status.FINALISED


def test_numbers_and_students_cannot_be_taken_twice(client, section):
    o = section["offering"]
    client.force_login(section["kumar"].user)
    _create(client, o, 1, ROLLS[:3], ROLLS[0])
    client.force_login(section["menon"].user)
    assert "Batch 1 already exists in Section II." in _text(_create(client, o, 1, ROLLS[3:], ROLLS[3]))
    assert f"{ROLLS[0]} already belongs to Batch 1." in _text(_create(client, o, 2, ROLLS[:2], ROLLS[0]))
    assert Batch.objects.count() == 1


def test_mentor_edits_and_deletes_only_own_batch(client, section):
    o = section["offering"]
    _form_both(client, section)
    mine, theirs = Batch.objects.get(number=1), Batch.objects.get(number=2)
    client.force_login(section["kumar"].user)
    assert client.get(reverse("batches:edit", args=[theirs.pk])).status_code == 403

    edit = reverse("batches:edit", args=[mine.pk])
    data = {"number": 1, "members": _ids(o, ROLLS[0], ROLLS[1]), "leader": _ids(o, ROLLS[1])[0]}
    assert "Batch 1 saved." in _text(client.post(edit, data, follow=True))
    mine.refresh_from_db()
    assert mine.members.count() == 2 and mine.leader.roll_number == ROLLS[1]
    assert "Batch 1 deleted." in _text(client.post(edit, {"action": "delete"}, follow=True))
    assert list(Batch.objects.values_list("number", flat=True)) == [2]


def test_confirm_is_refused_while_students_are_left_out(client, section):
    o = section["offering"]
    client.force_login(section["kumar"].user)
    _create(client, o, 1, ROLLS[:3], ROLLS[0])
    assert "Cannot confirm yet: 3 eligible students are not in a Batch." in _text(_act(client, o, "confirm"))
    o.refresh_from_db()
    assert o.formation_status == "OPEN"


def test_batches_are_final_only_when_every_mentor_confirms(client, section):
    o = section["offering"]
    _form_both(client, section)
    client.force_login(section["kumar"].user)
    assert "Confirmed." in _text(_act(client, o, "confirm"))
    client.force_login(section["menon"].user)
    assert "Batches finalised." in _text(_act(client, o, "confirm"))
    o.refresh_from_db()
    assert o.formation_status == "FINALISED"
    assert set(Batch.objects.values_list("formation_status", flat=True)) == {"FINALISED"}
    assert Notification.objects.filter(notification_type="batch.finalised").count() == 2


def test_a_change_after_confirming_needs_confirming_again(client, section):
    o = section["offering"]
    _form_both(client, section)
    client.force_login(section["kumar"].user)
    _act(client, o, "confirm")
    batch = Batch.objects.get(number=1)
    edit = reverse("batches:edit", args=[batch.pk])
    client.post(edit, {"number": 1, "members": _ids(o, *ROLLS[:3]), "leader": _ids(o, ROLLS[2])[0]})
    assert not o.confirmations.filter(confirmed=True).exists()


def test_finalised_batches_cannot_be_changed(client, section):
    o = section["offering"]
    _finalise(client, section)
    client.force_login(section["kumar"].user)
    page = _text(client.get(_board(o)))
    assert "Create Batch" not in page
    batch = Batch.objects.get(number=1)
    assert client.get(reverse("batches:edit", args=[batch.pk])).status_code == 403


def test_a_finalised_section_takes_no_new_mentor(client, section, make_faculty):
    _finalise(client, section)
    client.force_login(section["head"])
    page = _text(_assign(client, section, make_faculty("EMP1095")))
    assert "already finalised. Replace a Mentor instead." in page


def test_reopen_needs_every_mentor(client, section):
    o = section["offering"]
    _finalise(client, section)
    client.force_login(section["kumar"].user)
    assert "Reopen requested." in _text(_act(client, o, "reopen"))

    client.force_login(section["head"])
    page = _text(client.get(reverse("dashboard:home")))
    assert "Review request to reopen batches" in page and str(o) in page

    client.force_login(section["menon"].user)
    assert "Batches reopened." in _text(_act(client, o, "reopen"))
    o.refresh_from_db()
    assert o.formation_status == "OPEN" and not o.confirmations.filter(confirmed=True).exists()
    assert client.get(reverse("batches:edit", args=[Batch.objects.get(number=2).pk])).status_code == 200


def test_batches_lock_when_review_one_begins(client, section):
    o = section["offering"]
    _finalise(client, section)
    services.lock_formation(o)
    client.force_login(section["kumar"].user)
    assert "Review 1 has begun" in _text(_act(client, o, "reopen"))
    o.refresh_from_db()
    assert o.formation_status == "LOCKED"
    assert set(Batch.objects.values_list("formation_status", flat=True)) == {"LOCKED"}


def test_late_student_joins_while_open_but_not_after_finalising(client, section, make_student):
    o = section["offering"]
    client.force_login(section["kumar"].user)
    make_student("22CS007")
    assert "22CS007" in _text(client.get(_board(o)))
    _create(client, o, 1, [*ROLLS[:3], "22CS007"], ROLLS[0])
    client.force_login(section["menon"].user)
    _create(client, o, 2, ROLLS[3:], ROLLS[3])
    for mentor in ("kumar", "menon"):
        client.force_login(section[mentor].user)
        _act(client, o, "confirm")
    make_student("22CS008")
    client.get(_board(o))
    assert not o.enrollments.filter(student__roll_number="22CS008").exists()


def test_students_and_other_mentors_cannot_open_the_board(client, section, make_student, make_faculty):
    o = section["offering"]
    client.force_login(o.enrollments.first().student.user)
    assert client.get(_board(o)).status_code == 403
    client.force_login(make_faculty("EMP3000").user)
    assert client.get(_board(o)).status_code == 403


# --------------------------------------------------- the Head watches progress


def test_head_sees_every_section_and_watches_the_board(client, section):
    o = section["offering"]
    client.force_login(section["kumar"].user)
    _create(client, o, 1, ROLLS[:3], ROLLS[0])
    client.force_login(section["head"])
    overview = client.get(reverse("batches:formation"))
    assert overview.status_code == 200 and _board(o) in _text(overview)
    board = client.get(_board(o))
    assert board.status_code == 200
    page = _text(board)
    assert "Batch 1" in page and ROLLS[3] in page
    assert "Create Batch" not in page and "Confirm Batches</button>" not in page


def test_head_cannot_form_confirm_or_reopen(client, section):
    o = section["offering"]
    client.force_login(section["head"])
    _create(client, o, 1, ROLLS[:3], ROLLS[0])
    _act(client, o, "confirm")
    assert not Batch.objects.exists()
    _finalise(client, section)
    client.force_login(section["head"])
    _act(client, o, "reopen")
    o.refresh_from_db()
    assert o.formation_status == "FINALISED"


def test_head_dashboard_tracks_formation(client, section):
    client.force_login(section["head"])
    rows = client.get(reverse("dashboard:home")).context["tasks"]["rows"]
    assert [r["detail"] for r in rows if r["text"] == "Finalise Batches"][0].startswith("IV Year · CSE · Section II")
    _finalise(client, section)
    client.force_login(section["head"])
    assert "Finalise Batches" not in _text(client.get(reverse("dashboard:home")))


def test_head_login_is_not_offered_or_assignable_as_mentor(client, head, cohort):
    client.force_login(head)
    page = _text(client.get(_mentors_url(cohort["semester"])))
    select = page[page.index('name="faculty"') : page.index("</select>", page.index('name="faculty"'))]
    assert f'<option value="{head.faculty.pk}">' not in select
    assert f'<option value="{cohort["kumar"].pk}">' in page
    assert "is not an active Mentor." in _text(_assign(client, cohort, head.faculty))
    assert not MentorAssignment.objects.exists()


def test_head_login_cannot_be_a_reviewer(section):
    from apps.core.permissions import ActionNotAllowed
    from apps.reviews import scheduling

    o = section["offering"]
    ids = _ids(o, *ROLLS[:3])
    batch = services.create_batch(section["kumar"].user, o, 1, ids, ids[0])
    review = section["semester"].reviews.get(number=1)
    with pytest.raises(ActionNotAllowed, match="not an active Reviewer"):
        scheduling.assign_reviewer(section["head"], review, batch, section["head"].faculty)
