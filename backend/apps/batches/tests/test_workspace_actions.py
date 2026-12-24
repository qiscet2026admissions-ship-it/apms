"""Search, allocation, paste creation, exports and the 24-hour reminder window."""

from datetime import timedelta
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.academics.models import Student
from apps.batches import changes, services
from apps.batches.models import Batch, BatchConfirmation, FormationReminderConfig, MentorAssignment, SectionOffering
from apps.batches.tests.test_batches_list import _cell
from apps.core import roles
from apps.notifications.models import Notification
from conftest import enrollment_ids


def test_search_finds_a_student_without_the_section(client, section, head):
    client.force_login(head)
    html = client.get(reverse("batches:formation") + "?list=1&q=22CS003").content.decode()
    assert "22CS003" in html and "IV Year · CSE · Section II" in html
    assert "/batches/section/" in html and 'aria-label="Open User 22CS003"' in html
    assert 'id="batch-search-results"' in html and 'aria-label="Sections"' not in html


def test_admin_allocates_unassigned_students_and_resets_confirmation(client, section, make_user):
    o = section["offering"]
    ids = enrollment_ids(o, "22CS001", "22CS002")
    batch = services.create_batch(section["kumar"], o, 1, ids, ids[0])
    BatchConfirmation.objects.create(
        offering=o,
        mentor_assignment=MentorAssignment.objects.get(offering=o, faculty__user=section["kumar"]),
        confirmed=True,
        confirmed_at=timezone.now(),
    )
    admin = make_user("EMP0001", roles=[roles.ADMIN])
    client.force_login(admin)
    extra = enrollment_ids(o, "22CS004", "22CS005")
    preview = client.post(
        reverse("batches:board", args=[o.pk]),
        {"action": "allocate_preview", "batch": batch.pk, "members": extra},
    )
    assert preview.status_code == 200
    assert "Changes reset confirmations." in preview.content.decode()
    client.post(
        reverse("batches:board", args=[o.pk]),
        {"action": "allocate", "batch": batch.pk, "members": extra},
    )
    assert batch.members.count() == 4
    assert not BatchConfirmation.objects.filter(offering=o, confirmed=True).exists()


def test_head_cannot_allocate(client, section, head):
    o = section["offering"]
    ids = enrollment_ids(o, "22CS001", "22CS002")
    batch = services.create_batch(section["kumar"], o, 1, ids, ids[0])
    client.force_login(head)
    response = client.post(
        reverse("batches:board", args=[o.pk]),
        {"action": "allocate", "batch": batch.pk, "members": enrollment_ids(o, "22CS003", "22CS004")},
        follow=True,
    )
    assert batch.members.count() == 2
    assert "does not allow" in response.content.decode()


def test_pasted_lines_create_two_batches(client, section):
    o = section["offering"]
    client.force_login(section["kumar"])
    text = "22CS001 22CS002 22CS003\n22CS004 22CS005 22CS006"
    preview = client.post(
        reverse("batches:board", args=[o.pk]),
        {"action": "preview_paste", "paste": text, "first_leader": "1"},
    )
    page = preview.content.decode()
    assert "One batch per line" in page and "22CS001" in page
    # Submit the preview fields the page would post.
    data = {"action": "create_pasted", "batch_count": "2", "first_leader": "1", "paste": text}
    from apps.batches.paste import number_drafts, parse_paste

    _, drafts = parse_paste(text, first_is_leader=True)
    number_drafts(drafts, set())
    for index, draft in enumerate(drafts):
        data[f"b{index}_number"] = str(draft.number)
        ids = enrollment_ids(o, *draft.rolls)
        data[f"b{index}_members"] = ids
        data[f"b{index}_leader"] = enrollment_ids(o, draft.leader)[0]
    done = client.post(reverse("batches:board", args=[o.pk]), data)
    assert done.status_code == 302
    assert list(Batch.objects.order_by("number").values_list("number", flat=True)) == [1, 2]


def test_a_second_reminder_inside_a_day_is_skipped(client, section, head):
    o = section["offering"]
    ids = enrollment_ids(o, "22CS001", "22CS002", "22CS003", "22CS004", "22CS005", "22CS006")
    services.create_batch(section["kumar"], o, 1, ids[:3], ids[0])
    services.create_batch(section["menon"], o, 2, ids[3:], ids[3])
    client.force_login(head)
    url = reverse("batches:board", args=[o.pk])
    client.post(url, {"action": "remind"})
    first = Notification.objects.filter(notification_type="batch.remind").count()
    assert first == 2
    client.post(url, {"action": "remind"})
    assert Notification.objects.filter(notification_type="batch.remind").count() == first


def test_student_export_is_one_row_per_student(client, section, head):
    o = section["offering"]
    ids = enrollment_ids(o, "22CS001", "22CS002")
    services.create_batch(section["kumar"], o, 1, ids, ids[0])
    client.force_login(head)
    response = client.get(reverse("batches:export") + "?report=students&format=xlsx")
    sheet = load_workbook(filename=BytesIO(response.content)).active
    values = list(sheet.iter_rows(values_only=True))
    header = next(row for row in values if row and row[0] == "Roll number")
    rolls = [row[0] for row in values[values.index(header) + 1 :] if row]
    assert "22CS001" in rolls and "22CS090" not in rolls


def test_default_view_shows_section_progress_and_actions(client, section, head):
    client.force_login(head)
    html = client.get(reverse("batches:formation")).content.decode()
    assert "All sections" in html and "Year totals" in html
    assert "data-no-sno" not in html
    assert _cell(html, "IV Year · CSE · Section II", "unassigned") == "6"
    assert "Remind mentors" in html
    assert 'aria-label="Sections"' in html and 'aria-label="Section status"' in html


def test_register_is_first_when_formation_has_finished(client, section, head, batch):
    _second_batch(section)
    offering = section["offering"]
    Student.objects.filter(roll_number="22CS091").update(status=Student.Status.DETAINED)
    services.confirm_formation(section["kumar"], offering)
    services.confirm_formation(section["menon"], offering)
    client.force_login(head)
    page = client.get(reverse("batches:formation"))
    assert page.context["landing_view"] == "management"
    assert 'aria-label="Sections"' in page.content.decode()


def _assign_waiting_section(head, offering, master, mentor):
    return services.assign_mentor(
        head, offering.semester, offering.year, offering.branch, master["sections"]["I"], mentor
    ).offering


def _second_batch(section):
    offering = section["offering"]
    ids = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    return services.create_batch(section["menon"], offering, 2, ids, ids[0])


def test_unstaffed_students_are_in_the_overview_search_and_export(client, section, head):
    offering = section["offering"]
    student = Student.objects.get(roll_number="22CS091")
    client.force_login(head)
    page = client.get(reverse("batches:formation"), {"q": student.roll_number})
    assert page.context["year_totals"]["sections"] == 2
    assert page.context["year_totals"]["unassigned"] == 7
    hit = page.context["search_results"][0]
    assert hit["student"] == student
    setup_page = client.get(hit["actions"][0]["href"])
    assert "Assign a mentor" in setup_page.content.decode()
    assert not SectionOffering.objects.filter(section=student.current_section).exists()
    export = client.get(reverse("batches:export"), {"report": "students", "sec": student.current_section_id})
    assert [row[0] for row in export.context["rows"]] == [student.roll_number]
    assert offering.section_id != student.current_section_id


def test_search_and_report_see_a_student_before_opening_the_board(client, section, head, master, make_faculty):
    offering = _assign_waiting_section(head, section["offering"], master, make_faculty("EMP3001"))
    client.force_login(head)
    page = client.get(reverse("batches:formation"), {"q": "22CS091"})
    assert page.context["search_results"][0]["offering"].pk == offering.pk
    assert not offering.enrollments.exists()
    export = client.get(reverse("batches:export"), {"report": "students", "sec": offering.section_id})
    assert [row[0] for row in export.context["rows"]] == ["22CS091"]
    assert not offering.enrollments.exists()


def test_search_and_exports_use_only_the_running_semester(client, head, semester, section, batch):
    second = semester.academic_year.semesters.get(semester_no=2)
    services.carry_mentors_forward(semester, second, head)
    semester.status = "COMPLETED"
    semester.save(update_fields=["status"])
    second.status = "ACTIVE"
    second.save(update_fields=["status"])
    Student.objects.filter(current_semester_no=7).update(current_semester_no=8)
    client.force_login(head)

    results = client.get(reverse("batches:formation"), {"q": "22CS002"}).context["search_results"]
    assert len(results) == 1
    assert results[0]["offering"].semester_id == second.pk and results[0]["batch"] is None
    response = client.get(reverse("batches:export"), {"report": "students", "sec": section["offering"].section_id})
    rows = response.context["rows"]
    assert len(rows) == 6 and all(row[5] == "" for row in rows)


def test_change_request_views_and_exports_share_visibility(client, section, head, batch, make_faculty, make_user):
    offering = section["offering"]
    target = _second_batch(section)
    other = make_faculty("EMP3001")
    services.assign_mentor(head, offering.semester, offering.year, offering.branch, offering.section, other)
    reason = "The student requested a project change."
    changes.transfer_student(section["kumar"], batch, target, enrollment_ids(offering, "22CS002")[0], None, reason)
    admin = make_user(roles=[roles.ADMIN])

    users = [(other.user, False), (section["kumar"], True), (section["menon"], True), (head, True), (admin, True)]
    for user, visible in users:
        client.force_login(user)
        request_page = client.get(reverse("batches:changes"))
        assert (reason in request_page.content.decode()) is visible
        report = client.get(reverse("batches:export"), {"report": "pending"})
        assert (reason in report.content.decode()) is visible
        if user in (other.user, admin):
            excel = client.get(reverse("batches:export"), {"report": "pending", "format": "xlsx"})
            rows = load_workbook(BytesIO(excel.content)).active.values
            assert any(reason in row for row in rows) is visible
    client.force_login(head)
    overview = client.get(reverse("batches:formation"), {"view": "management"})
    assert overview.context["year_totals"]["changes"] == 1

    SectionOffering.objects.filter(pk=offering.pk).update(formation_status=SectionOffering.Status.FINALISED)
    pending_url = reverse("batches:formation") + "?focus=pending"
    client.force_login(section["menon"])
    rows = client.get(pending_url).context["section_page"].object_list
    assert [(row.pk, row.action["label"]) for row in rows] == [(offering.pk, "Review request")]
    client.force_login(other.user)
    assert not client.get(pending_url).context["section_page"].object_list


def test_individual_reminder_only_reaches_the_selected_mentor(client, section, head):
    client.force_login(head)
    data = {"action": "remind_user", "user": section["kumar"].pk}
    response = client.post(reverse("batches:formation"), data, follow=True)
    reminder = Notification.objects.get(notification_type="batch.remind")
    assert reminder.user_id == section["kumar"].pk
    assert "Place 6 students" in reminder.message and "Confirm" not in reminder.message
    assert "Recent reminders" in response.content.decode()


def test_automatic_and_manual_reminders_share_the_same_task_window(client, section, head, master, batch):
    offering = section["offering"]
    _second_batch(section)
    services.confirm_formation(section["menon"], offering)
    first = timezone.localtime().replace(hour=9, minute=0, second=0, microsecond=0)
    assert services.send_scheduled_formation_reminders(now=first) == 1
    second = _assign_waiting_section(head, offering, master, section["kumar"].faculty)

    client.force_login(head)
    client.post(reverse("batches:formation"), {"action": "remind_user", "user": section["kumar"].pk})
    messages = list(Notification.objects.filter(user=section["kumar"], notification_type="batch.remind"))
    assert len(messages) == 2
    assert sum(f"Confirm the Batches of {offering}." in note.message for note in messages) == 1
    assert any(f"Place 1 student into Batches in {second}." in note.message for note in messages)
    assert services.send_scheduled_formation_reminders(now=first + timedelta(days=1)) == 0
    FormationReminderConfig.objects.update(paused=True)
    assert services.send_scheduled_formation_reminders(now=first + timedelta(days=3)) == 0


def test_paste_preview_keeps_the_manually_selected_leader_and_number(client, section):
    offering = section["offering"]
    client.force_login(section["kumar"])
    url = reverse("batches:board", args=[offering.pk])
    text = "22CS001 22CS002 22CS003"
    response = client.post(url, {"action": "preview_paste", "paste": text})
    assert "Choose a Batch Leader." in response.content.decode()
    members = enrollment_ids(offering, "22CS001", "22CS002", "22CS003")
    edits = {"paste": text, "b0_number": 9, "b0_members": members, "b0_leader": members[1]}
    checked = client.post(url, {"action": "check_paste", **edits})
    assert "Choose a Batch Leader." not in checked.content.decode()
    assert f'<option value="{members[1]}" selected>22CS002</option>' in checked.content.decode()
    assert client.post(url, {"action": "create_pasted", **edits}).status_code == 302
    assert Batch.objects.get(number=9).leader.roll_number == "22CS002"


def test_a_summary_count_scopes_the_print_and_excel_exports(client, section, head, master, batch):
    offering = section["offering"]
    _second_batch(section)
    _assign_waiting_section(head, offering, master, section["kumar"].faculty)
    client.force_login(head)
    page = client.get(reverse("batches:formation"), {"open": offering.year_id, "focus": "awaiting"})
    params = {**{k: v[0] for k, v in parse_qs(page.context["selection_query"]).items()}, "report": "students"}
    printed = client.get(reverse("batches:export"), params)
    assert len(printed.context["rows"]) == 6
    assert "focus=awaiting" in printed.context["back_url"]
    excel = client.get(reverse("batches:export"), {**params, "format": "xlsx"})
    assert "22CS091" not in {r[0] for r in load_workbook(BytesIO(excel.content)).active.values}
    batches = client.get(reverse("batches:export"), {"report": "batches"})
    assert "Mentor" in batches.context["headers"]


def test_unassigned_count_and_admin_search_open_the_selected_student(client, section, batch, make_user):
    offering = section["offering"]
    admin = make_user(roles=[roles.ADMIN])
    client.force_login(admin)
    rows = client.get(reverse("batches:formation")).context["section_page"]
    row = next(row for row in rows if row.pk == offering.pk)
    assert row.action["label"] == "Assign students"
    assert urlsplit(row.action["url"]).fragment == "assign-students"
    page = client.get(reverse("batches:formation"), {"open": offering.year_id, "focus": "unassigned", "q": "22CS005"})
    assert "22CS005" in [row["student"].roll_number for row in page.context["selection_rows"]]
    hit = page.context["search_results"][0]
    link = next(action["href"] for action in hit["actions"] if action["label"] == "Assign")
    assert urlsplit(link).fragment == "assign-students"
    board = client.get(link)
    assert board.context["picked"] == set(enrollment_ids(offering, "22CS005"))
    assert "q=22CS005" in board.context["back_url"] and board.context["section_view"] == "batches"


def test_number_search_keeps_exact_batch_hits_ahead_of_student_matches(client, section, head, batch, make_student):
    for i in range(40):
        make_student(f"22CS1{i:02d}")
    client.force_login(head)
    results = client.get(reverse("batches:formation"), {"q": "1"}).context["search_results"]
    assert results[0]["title"] == "Batch 1"
    board = client.get(results[0]["actions"][0]["href"])
    assert board.context["section_view"] == "batches"
    assert board.context["open_pane"] == board.context["batches"][0].pane


def test_locked_student_tab_offers_leader_change_without_a_blocked_edit(client, review_world):
    w = review_world
    client.force_login(w["kumar"])
    board = client.get(reverse("batches:board", args=[w["o"].pk]), {"view": "students"})
    assert reverse("batches:edit", args=[w["b1"].pk]) not in board.content.decode()
    assert "Make leader" in board.content.decode()
