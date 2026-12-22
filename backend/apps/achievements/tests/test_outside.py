"""Outside events: file, two-step approval, then one result on the same row."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Student
from apps.accounts import services as accounts
from apps.achievements import outside, services
from apps.achievements.models import Achievement, OutsideDecision
from apps.core import roles
from apps.core.navigation import menu_for
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification

pytestmark = pytest.mark.django_db

INIT_PW = "Init#Hod2026"


def _today(offset=0):
    return timezone.localdate() + datetime.timedelta(days=offset)


def _data(**extra):
    data = {
        "title": "Smart India Hackathon",
        "achieved_on": _today(1),
        "organiser": "AICTE",
        "level": Achievement.Level.NATIONAL,
    }
    data.update(extra)
    return data


def _hod(head, faculty, login_id, branches):
    appointment = accounts.appoint_hod(
        head, faculty=faculty, login_id=login_id, initial_password=INIT_PW, branches=branches
    )
    user = appointment.user
    user.must_change_password = False
    user.save(update_fields=["must_change_password"])
    return user


def _approve_both(row, mentor, hod):
    outside.approve(mentor, row)
    outside.approve(hod, row)
    row.refresh_from_db()
    return row


@pytest.fixture
def cse_hod(head, make_faculty, master):
    return _hod(head, make_faculty("EMP2101"), "HODCSE", [master["cse"]])


def test_result_waits_for_both_approvals_and_the_date(section, batch, cse_hod, client):
    student = Student.objects.get(roll_number="22CS001")
    row = outside.file_outside(student.user, _data(), [student])
    assert row.status == Achievement.Status.AWAITING_MENTOR
    assert row.outside is True
    assert row.kind == Achievement.Kind.COMPETITION

    client.force_login(student.user)
    page = client.get(reverse("achievements:detail", args=[row.pk])).content.decode()
    assert "Save result" not in page
    assert "The result can be saved on or after" not in page

    outside.approve(section["kumar"], row)
    row.refresh_from_db()
    assert row.status == Achievement.Status.AWAITING_HOD
    with pytest.raises(ActionNotAllowed, match="once the outside event is approved"):
        outside.save_result(student.user, row, Achievement.Result.WINNER, proof_url="https://x.org/w")

    outside.approve(cse_hod, row)
    row.refresh_from_db()
    page = client.get(reverse("achievements:detail", args=[row.pk])).content.decode()
    when = outside.result_when(row)
    assert f"The result can be saved on or after {when}" in page
    assert "Save result" not in page
    with pytest.raises(ActionNotAllowed, match="on or after"):
        outside.save_result(student.user, row, Achievement.Result.WINNER, proof_url="https://x.org/w")


def test_past_date_is_refused_on_the_outside_form_and_accepted_on_add_achievement(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    with pytest.raises(ActionNotAllowed, match="cannot be in the past"):
        outside.file_outside(student.user, _data(achieved_on=_today(-1)), [student])
    saved = services.submit(
        student.user,
        {
            "kind": Achievement.Kind.COMPETITION,
            "title": "College fest",
            "achieved_on": _today(-1),
            "organiser": "QIS",
            "level": Achievement.Level.COLLEGE,
            "result": Achievement.Result.WINNER,
            "proof_url": "https://x.org/c",
        },
        [student],
        project=batch.project,
    )
    assert saved.status == Achievement.Status.SUBMITTED
    assert saved.outside is False
    assert saved.verifier.user == section["kumar"]


def _mixed(master):
    second = Student.objects.get(roll_number="22CS002")
    second.branch = master["ece"]
    second.save(update_fields=["branch"])
    filer = Student.objects.get(roll_number="22CS001")
    return filer, second


def test_one_refusal_returns_the_whole_row(section, batch, head, make_faculty, master):
    filer, second = _mixed(master)
    row = outside.file_outside(filer.user, _data(), [filer, second], project=batch.project)
    outside.approve(section["kumar"], row)
    assert set(OutsideDecision.objects.filter(achievement=row).values_list("branch__code", flat=True)) == {
        "CSE",
        "ECE",
    }
    cse = _hod(head, make_faculty("EMP2102"), "HODCSE2", [master["cse"]])
    outside.approve(cse, row)
    row.refresh_from_db()
    assert row.status == Achievement.Status.AWAITING_HOD
    assert not Notification.objects.filter(notification_type="outside_event.approved").exists()
    ece = _hod(head, make_faculty("EMP2103"), "HODECE", [master["ece"]])
    outside.send_back(ece, row, "The names are wrong.")
    row.refresh_from_db()
    assert row.status == Achievement.Status.RETURNED
    assert OutsideDecision.objects.filter(achievement=row).count() == 0
    outside.revise_outside(filer.user, row, _data(), [filer, second])
    row.refresh_from_db()
    assert row.status == Achievement.Status.AWAITING_MENTOR
    assert row.decided_by_id is None
    assert row.decided_at is None


def test_one_head_of_department_covers_both_branches(section, batch, head, make_faculty, master):
    filer, second = _mixed(master)
    row = outside.file_outside(filer.user, _data(), [filer, second], project=batch.project)
    outside.approve(section["kumar"], row)
    both = _hod(head, make_faculty("EMP2104"), "HODBOTH", [master["cse"], master["ece"]])
    outside.approve(both, row)
    row.refresh_from_db()
    assert row.status == Achievement.Status.ATTENDING
    assert OutsideDecision.objects.filter(achievement=row, decided_at__isnull=True).count() == 0


def test_approved_names_stay_locked_and_the_result_can_be_replaced(section, batch, cse_hod):
    student = Student.objects.get(roll_number="22CS001")
    row = outside.file_outside(student.user, _data(achieved_on=_today()), [student])
    _approve_both(row, section["kumar"], cse_hod)

    with pytest.raises(ActionNotAllowed, match="cannot be withdrawn"):
        outside.withdraw_outside(student.user, row)
    with pytest.raises(ActionNotAllowed, match="sent back"):
        outside.revise_outside(student.user, row, _data(title="Renamed", achieved_on=_today()), [student])

    outside.save_result(student.user, row, Achievement.Result.PARTICIPANT, proof_url="https://x.org/p")
    outside.save_result(student.user, row, Achievement.Result.WINNER, proof_url="https://x.org/w")
    row.refresh_from_db()
    assert row.result == Achievement.Result.WINNER
    assert row.proof_url == "https://x.org/w"
    assert row.status == Achievement.Status.ATTENDING
    assert row.title == "Smart India Hackathon"


def test_a_winner_counts_and_is_not_labelled_verified(section, batch, cse_hod, client):
    student = Student.objects.get(roll_number="22CS001")
    row = outside.file_outside(student.user, _data(achieved_on=_today()), [student])
    _approve_both(row, section["kumar"], cse_hod)
    outside.save_result(student.user, row, Achievement.Result.WINNER, proof_url="https://x.org/w")

    assert services.totals(Achievement.objects.all())["wins"] == 1
    assert services.showcase(Achievement.objects.all()) == []

    client.force_login(section["kumar"])
    page = client.get(reverse("achievements:list")).content.decode()
    outside_card, verified_card = page.split('id="outside-events"', 1)[1].split(">Verified<", 1)
    assert "Smart India Hackathon" in outside_card
    assert "Smart India Hackathon" not in verified_card
    assert "Attending" in outside_card


def test_add_achievement_still_ends_with_the_mentor(section, batch, client):
    from apps.achievements.forms import AchievementForm

    student = Student.objects.get(roll_number="22CS001")
    client.force_login(student.user)
    form_page = client.get(reverse("achievements:new")).content.decode()
    assert "Add achievement" in form_page
    with pytest.raises(ActionNotAllowed, match="proof"):
        services.submit(
            student.user,
            {
                "kind": Achievement.Kind.OTHER,
                "title": "Talk",
                "achieved_on": _today(-1),
                "proof_url": "",
            },
            [student],
        )
    form = AchievementForm(
        {
            "kind": Achievement.Kind.OTHER,
            "title": "Talk",
            "achieved_on": _today(3),
            "proof_url": "https://x.org/t",
        },
        student=student,
    )
    assert not form.is_valid()
    assert "future" in form.errors["achieved_on"][0]


def test_hod_page_has_no_achievement_report_or_verify_button(client, cse_hod, section, batch):
    labels = [item["label"] for item in menu_for(roles.HOD, "/achievements/outside/")]
    assert "Register events" in labels
    assert "Achievements" not in labels
    student = Student.objects.get(roll_number="22CS001")
    row = outside.file_outside(student.user, _data(), [student])
    outside.approve(section["kumar"], row)
    client.force_login(cse_hod)
    page = client.get(reverse("achievements:detail", args=[row.pk])).content.decode()
    assert "Approve" in page
    assert "Send back" in page
    assert "Verify" not in page
    assert "Download reports" not in page
    listing = client.get(reverse("achievements:outside")).content.decode()
    assert "To approve" in listing
    assert "Your branches" in listing
    assert "Nothing to approve." not in listing


def test_closed_semester_blocks_every_change(section, batch, cse_hod):
    student = Student.objects.get(roll_number="22CS001")
    row = outside.file_outside(student.user, _data(achieved_on=_today()), [student], project=batch.project)
    semester = batch.project.semester
    semester.status = "COMPLETED"
    semester.save(update_fields=["status"])
    with pytest.raises(ActionNotAllowed, match="closed and read-only"):
        outside.file_outside(
            student.user,
            _data(title="Another", achieved_on=_today()),
            [student],
            project=batch.project,
        )
    with pytest.raises(ActionNotAllowed, match="closed and read-only"):
        outside.approve(section["kumar"], row)
    with pytest.raises(ActionNotAllowed, match="closed and read-only"):
        outside.send_back(section["kumar"], row, "Too late")
    with pytest.raises(ActionNotAllowed, match="closed and read-only"):
        outside.withdraw_outside(student.user, row)
    semester.status = "ACTIVE"
    semester.save(update_fields=["status"])
    _approve_both(row, section["kumar"], cse_hod)
    semester.status = "COMPLETED"
    semester.save(update_fields=["status"])
    with pytest.raises(ActionNotAllowed, match="closed and read-only"):
        outside.save_result(student.user, row, Achievement.Result.WINNER, proof_url="https://x.org/w")


def test_a_head_of_department_appointed_later_sees_the_waiting_row(section, batch, head, make_faculty, master, client):
    student = Student.objects.get(roll_number="22CS001")
    row = outside.file_outside(student.user, _data(), [student])
    outside.approve(section["kumar"], row)
    hod = _hod(head, make_faculty("EMP2105"), "HODLATER", [master["cse"]])
    client.force_login(hod)
    page = client.get(reverse("achievements:outside")).content.decode()
    assert "Smart India Hackathon" in page
    assert "Nothing to approve." not in page


def test_outside_form_is_the_short_one(client, section, batch):
    student = Student.objects.get(roll_number="22CS001")
    client.force_login(student.user)
    page = client.get(reverse("achievements:outside_new"), {"project": batch.project.pk}).content.decode()
    assert "The day the event starts." in page
    assert "Kind" not in page
    assert "Proof" not in page
    assert ">Result<" not in page
    assert "Register event" in page
    listed = client.get(reverse("achievements:list")).content.decode()
    assert "Add achievement" in listed
    assert "Register event" in listed


def test_a_batch_mate_can_open_an_outside_event_on_the_project(client, section, batch):
    filer = Student.objects.get(roll_number="22CS001")
    row = outside.file_outside(filer.user, _data(), [filer], project=batch.project)
    mate = Student.objects.get(roll_number="22CS002")
    client.force_login(mate.user)
    tab = client.get(reverse("projects:detail", args=[batch.project.pk]) + "?tab=achievements").content.decode()
    assert "Smart India Hackathon" in tab
    page = client.get(reverse("achievements:detail", args=[row.pk]))
    assert page.status_code == 200
    assert "Smart India Hackathon" in page.content.decode()
    client.force_login(section["menon"])
    assert client.get(reverse("achievements:detail", args=[row.pk])).status_code == 200


def test_an_admin_who_mentors_sees_an_orphan_outside_event(client, section, make_user):
    student = Student.objects.get(roll_number="22CS001")
    outside.file_outside(student.user, _data(), [student])
    admin = make_user("ADM88", roles=[roles.ADMIN, roles.MENTOR])
    client.force_login(admin)
    page = client.get(reverse("achievements:list")).content.decode()
    assert "Smart India Hackathon" in page
    assert "To approve" in page


def test_a_result_without_proof_stays_on_the_form(client, section, batch, cse_hod):
    from django.core.files.uploadedfile import SimpleUploadedFile

    student = Student.objects.get(roll_number="22CS001")
    row = outside.file_outside(student.user, _data(achieved_on=_today()), [student])
    _approve_both(row, section["kumar"], cse_hod)
    client.force_login(student.user)
    url = reverse("achievements:detail", args=[row.pk])
    missing = client.post(url, {"action": "save_result", "result": Achievement.Result.WINNER, "proof_url": ""})
    assert missing.status_code == 200
    body = missing.content.decode()
    assert "Add a proof file or a link." in body
    row.refresh_from_db()
    assert row.result == ""
    upload = SimpleUploadedFile("proof.pdf", b"%PDF-1.4", content_type="application/pdf")
    saved = client.post(
        url,
        {"action": "save_result", "result": Achievement.Result.WINNER, "proof": upload, "proof_url": ""},
    )
    assert saved.status_code == 302
    row.refresh_from_db()
    assert row.result == Achievement.Result.WINNER
    replaced = client.post(url, {"action": "save_result", "result": Achievement.Result.RUNNER_UP, "proof_url": ""})
    assert replaced.status_code == 302
    row.refresh_from_db()
    assert row.result == Achievement.Result.RUNNER_UP


def test_report_status_includes_an_attending_outside_event(client, section, batch, cse_hod, head):
    student = Student.objects.get(roll_number="22CS001")
    outside.file_outside(student.user, _data(achieved_on=_today()), [student])
    row = Achievement.objects.get()
    _approve_both(row, section["kumar"], cse_hod)
    services.submit(
        student.user,
        {
            "kind": Achievement.Kind.COMPETITION,
            "title": "College fest",
            "achieved_on": _today(-1),
            "organiser": "QIS",
            "level": Achievement.Level.COLLEGE,
            "result": Achievement.Result.WINNER,
            "proof_url": "https://x.org/c",
        },
        [student],
    )
    verified = Achievement.objects.get(title="College fest")
    services.verify(section["kumar"], verified)
    client.force_login(head)
    url = reverse("achievements:report", args=["competitions"])
    default = client.get(url)
    chosen = client.get(url, {"status": Achievement.Status.ATTENDING})
    assert [row[0] for row in default.context["rows"]] == ["College fest"]
    assert default.context["print_note"].startswith("Verified achievements only.")
    assert [row[0] for row in chosen.context["rows"]] == ["Smart India Hackathon"]
    assert chosen.context["rows"][0][-1] == "Attending"
    assert "print_note" not in chosen.context
    index = client.get(reverse("reports:index")).content.decode()
    assert "Blank status counts verified achievements." in index
    assert "Every report counts verified ones" not in index
