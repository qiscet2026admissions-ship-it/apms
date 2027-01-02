"""One project's page for the Chairman and the Principal: all APMS holds of it (BR-346)."""

import datetime
import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Student
from apps.accounts.models import User
from apps.achievements.models import Achievement
from apps.batches.models import Batch
from apps.core import roles
from apps.dashboard import chairman_project as page
from apps.dashboard import chairman_projects as listed
from apps.dashboard.tests.chairman_fixtures import (  # noqa: F401  (fixtures)
    NOW,
    allow_marks,
    at,
    chairman,
    college,
    main,
    prime_world,
    principal,
    run,
    stop_the_clock,
)
from apps.dashboard.tests.test_chairman import chosen, show  # noqa: F401  (chosen is a fixture)
from apps.dashboard.tests.test_dashboards import submit
from apps.disputes.models import Challenge
from apps.evaluations import services as evaluations
from apps.evaluations.models import ReviewSubmission, SubmissionVersion
from apps.files import services as files
from apps.files.models import FileRecord
from apps.projects import workspace, workspace_sections
from apps.projects.deliverable_models import DeliverableItemOutcome, MilestoneDecision
from apps.projects.models import (
    DeadlineExtension,
    DiscussionPost,
    MilestoneProgress,
    ProgressAttendance,
    ProgressComment,
    ProgressLog,
    Project,
    WorkspaceSection,
)
from apps.projects.problem_models import ProblemSubmission, ProblemVersion
from apps.projects.tests.test_overview_documents import _final, _store, _submit
from apps.results import services as results
from apps.results.models import ResultRelease
from apps.results.tests.test_results_rankings import marks
from apps.reviews.models import ReviewDocument, ReviewSession, SectionPublication, Venue
from apps.submissions.models import FinalSubmission
from apps.years.models import DeliverableRequirement, SemesterProject, TRLLevel

pytestmark = pytest.mark.usefixtures("file_root")
PNG = b"\x89PNG\r\n\x1a\n picture"


@pytest.fixture
def full(college, head):  # noqa: F811
    """Project A with one of everything APMS can hold of a project. Marks of both students by hand; APMS rounds what
    each evaluator gives to a whole mark:

    | Student | Mentor: own 40 %, group 60 %, of 4      | Reviewer, of 6            | Total |
    |---------|-----------------------------------------|---------------------------|-------|
    | 22CS001 | (30 x .4 + 26 x .6) / 30 x 4 = 3.68 = 4 | (27, 24) of 30 = 5.04 = 5 | 9     |
    | 22CS002 | (24 x .4 + 26 x .6) / 30 x 4 = 3.36 = 3 | (21, 24) of 30 = 4.56 = 5 | 8     |
    """
    a, mentor = college["project"]["A"], college["kumar"]
    batch, student = a.batch, {s.roll_number: s for s in Student.objects.select_related("user")}
    first, second = student["22CS001"], student["22CS002"]
    Project.objects.filter(pk=a.pk).update(
        industry_partner="Agro Systems",
        keywords="irrigation, soil",
        repository_url="https://github.com/agro/valve",
        demo_url="https://www.demo.example.edu/valve/",
        trl_updated_at=at(9, 13),
    )
    Batch.objects.filter(pk=batch.pk).update(venue=Venue.objects.create(name="Lab 3"))
    for person in (first.user, mentor):
        User.objects.filter(pk=person.pk).update(email=f"{person.login_id.lower()}@college.example")

    # Milestone 1: a statement sent twice, a link and a picture
    done = a.milestones.get(definition__sequence_no=1)
    statement, survey, photo = (
        DeliverableRequirement.objects.create(definition=done.definition, sequence_no=n, name=name)
        for n, name in enumerate(("Problem statement", "Survey", "Field photo"), 21)
    )
    old, new = (_store(first.user, f"statement-{n}.pdf") for n in (1, 2))
    picture = files.store(SimpleUploadedFile("field.png", PNG, "image/png"), first.user, "milestone-files")
    link = "https://example.test/survey"
    _submit(done, first.user, 1, [(statement, old), (survey, link)])
    _submit(done, first.user, 2, [(statement, new), (survey, link), (photo, picture)])
    for number, day in ((1, 3), (2, 5)):
        done.submissions.filter(version_no=number).update(submitted_at=at(9, day))

    # Review 1: held, slides, marks released
    r1 = college["r1"]
    allow_marks(college)
    marks_of(college, mentor, "MENTOR", [5, 10, 10, 5], [4, 8, 8, 4], [5, 9, 8, 4])
    marks_of(college, college["shah"], "REVIEWER", [5, 9, 9, 4], [3, 6, 8, 4], [4, 8, 8, 4])
    submit(college["menon"], r1, college["b2"], "MENTOR")
    submit(college["shah"], r1, college["b2"], "REVIEWER")
    results.release(head, r1, college["o"])
    hall = Venue.objects.create(name="Seminar Hall 2")
    held = {"date": datetime.date(2026, 9, 12), "start_time": datetime.time(10, 30), "end_time": datetime.time(12)}
    ReviewSession.objects.filter(review=r1, batches=batch).update(venue=hall, **held)
    slides = ReviewSubmission.objects.create(
        review=r1, batch=batch, document=ReviewDocument.objects.create(review=r1, order=90, name="Slides")
    )
    version = files.add_version(
        SubmissionVersion, "submission", slides, _store(first.user, "slides.pdf", "review-files"), first.user
    )
    SubmissionVersion.objects.filter(pk=version.pk).update(uploaded_at=at(9, 11))

    # Two Project Hours, one of them with a comment and somebody absent, and a withdrawn one
    def hour(day, work, here, **more):
        texts = {"work_completed": work, "pending_work": "Case", **more}
        log = ProgressLog.objects.create(project=a, mentor=mentor.faculty, created_at=at(9, day), **texts)
        for who in (first, second):
            ProgressAttendance.objects.create(log=log, student=who, present=who in here)
        return log

    hour(7, "Valve drawn", (first, second))
    latest = hour(14, "Valve tested", (first,), issues_blockers="Motor overheats", next_action="Add a fuse")
    latest.milestones.add(a.milestones.get(definition__sequence_no=2))
    latest.reviews.add(r1)
    ProgressComment.objects.create(log=latest, author=second.user, text="Fuse added", created_at=at(9, 15, 9))
    hour(15, "Entered by mistake", (first,), withdrawn_at=NOW)

    DiscussionPost.objects.create(project=a, author=mentor, text="Bring the valve on Friday", created_at=at(9, 9, 17))
    DiscussionPost.objects.create(project=a, author=first.user, text="It is ready", created_at=at(9, 10, 8))
    valve = Achievement.objects.get(title="Drip valve")
    valve.application_number, valve.patent_office = "202641001234", "INDIA"
    valve.proof_file = _store(first.user, "patent.pdf", "achievement-proofs")
    valve.save()
    return college


def marks_of(college, user, kind, first, second, group):  # noqa: F811
    sheet = evaluations.get_or_start(user, college["r1"], college["b1"], kind)
    evaluations.submit(user, sheet, marks(sheet, {"22CS001": first, "22CS002": second}, group), [])


def opened(project, **params):
    chairs = User.objects.get(login_id="CHAIRMAN")
    return page.project_page(chairs, page.projects().get(pk=project.pk), params, now=NOW)


def text_of(client, user, project):
    return main(show(client, user, roles.CHAIRMAN, reverse("dashboard:chairman_project", args=[project.pk])))


def test_the_page_has_everything_apms_holds_of_the_project(client, full, chairman, monkeypatch):  # noqa: F811
    """A golden page: what is added to it is added here. The Principal sees the same on the project's tabs."""
    # Document dates also use Django's local year outside the page module.
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    who = {u.login_id: u for u in User.objects.all()}
    ravi, asha, mentor, reviewer = (who[key] for key in ("22CS001", "22CS002", "EMP1088", "EMP1102"))
    assert text_of(client, chairman, full["project"]["A"]) == " ".join(
        [
            "‹ Projects Smart Irrigation Computer Science · IV Year · Section II · Batch 1",
            "Participant, State Expo 14 Sep 2026",
            "Patent published Drip valve 202641001234, India 1 Sep 2026 Proof of Drip valve",
            "Field photo",
            "Project brief Problem description Fields are watered by guesswork. Water runs out in May.",
            "Abstract A valve that opens when the soil is dry.",
            "Team Student Roll number Phone Email Project Hours",
            f"{ravi.full_name} Leader 22CS001 {ravi.phone} {ravi.email} 2 of 2",
            f"{asha.full_name} 22CS002 {asha.phone} 1 of 2",
            f"{mentor.full_name} Mentor EMP1088 {mentor.phone} {mentor.email}",
            "Project details Field IoT Project type Industry-sponsored Industry partner Agro Systems",
            "Technologies ESP32, moisture sensor Keywords irrigation, soil",
            "TRL 5 Technology validated in relevant environment TRL changed 13 Sep Batch room Lab 3",
            "Demo demo.example.edu/valve Repository github.com/agro/valve",
            "Milestones 2 of 3 Problem Selection completed 6 Sep, due 10 Aug Late",
            "Problem statement PDF · V2 · 5 Sep Survey Link · V1 · 3 Sep Field photo PNG · V2 · 5 Sep",
            "Earlier versions 1 Problem statement PDF · V1 · 3 Sep",
            "System Design completed 15 Sep, due 10 Sep Late Final Project Submission due 30 Nov",
            f"Review 1 Average 8.5 of 10 12 Sep 10:30–12:00 Seminar Hall 2 Reviewer {reviewer.full_name}",
            "Slides PDF · V1 · 11 Sep",
            "Student Mentor of 4 Reviewer of 6 Total of 10",
            f"{ravi.full_name} 4 5 9 {asha.full_name} 3 5 8",
            "Group Mentor Reviewer Operational Performance of 5 5 4 Performance Monitoring & Evaluation of 10 9 8",
            "Deployment Documentation of 10 8 8 Presentation of 5 4 4",
            "Marks by criterion Student Marked by Operational Knowledge of 5 System Monitoring & Analysis of 10",
            "Individual Contribution of 10 Presentation of 5",
            f"{ravi.full_name} Mentor 5 10 10 5 Reviewer 5 9 9 4 {asha.full_name} Mentor 4 8 8 4 Reviewer 3 6 8 4",
            "Project Hours 2 Date Work completed Pending work Issues Mentor advice Present",
            "System Design, Review 1 14 Sep Valve tested Case Motor overheats Add a fuse",
            f"1 of 2 Absent {asha.full_name} {asha.full_name} 15 Sep 09:00 Fuse added",
            "No milestone 7 Sep Valve drawn Case 2 of 2",
            f"Discussion 2 {mentor.full_name} 9 Sep 17:00 Bring the valve on Friday",
            f"{ravi.full_name} 10 Sep 08:00 It is ready",
            "Previous Blood Bank Finder Next Soil Sensor",
        ]
    )


def test_the_head_the_principal_and_admin_see_the_same_page(client, full, chairman, principal):  # noqa: F811
    url = reverse("dashboard:chairman_project", args=[full["project"]["A"].pk])
    seen = {
        main(show(client, user, role, url))
        for user, role in (
            (chairman, roles.CHAIRMAN),
            (principal, roles.PRINCIPAL),
            (full["head"], roles.HEAD),
            (full["admin"], roles.ADMIN),
        )
    }
    assert len(seen) == 1


def test_every_document_and_picture_on_the_page_opens_for_the_chairman(client, full, chairman):  # noqa: F811
    html = show(client, chairman, roles.CHAIRMAN, reverse("dashboard:chairman_project", args=[full["project"]["A"].pk]))
    held = set(re.findall(r'"(/files/[^"]+)"', html))
    assert len({url.split("/")[2] for url in held}) == 5  # statement twice, picture, slides, patent
    assert {url: client.get(url).status_code for url in held} == dict.fromkeys(held, 200)
    assert re.search(r'<img src="/files/\d+/view/"[^>]* loading="lazy"', html)


def test_the_workspace_with_its_to_dos_work_versions_and_files(client, full, chairman, principal):  # noqa: F811
    a, mentor = full["project"]["A"], full["kumar"]
    student = a.batch.leader.user
    section = WorkspaceSection.objects.create(semester=a.semester, title="Architecture")
    WorkspaceSection.objects.create(semester=a.semester, title="Untouched")
    question = section.questions.create(text="What are the main parts?")
    todos = [("Compare two databases", True), ("Order the sensor", False), ("Write three tests", False)]
    todos = [
        a.todos.create(text=text, section=section, each_student=each, by_mentor=True, author=mentor)
        for text, each in todos
    ]
    a.todos.filter(pk=todos[1].pk).update(finished_at=timezone.now(), finished_by=mentor)
    workspace_sections.save(student, a, section.pk, {"notes": "Cloud first"}, {})
    said = [("ASK", "Which queue?"), ("NOTE", "Login works")]
    asked, _ = (workspace.write(student, a, kind, {"text": text, "section": section.pk}) for kind, text in said)
    workspace.reply(mentor, a, asked.pk, "Keep it local")
    workspace.show(mentor, [a])
    design = SimpleUploadedFile("design.pdf", b"%PDF-")
    texts = {"notes": "Device first", str(question.pk): "The phone and the queue"}
    workspace_sections.save(student, a, section.pk, texts, {"notes": "1"}, [design])
    url = reverse("dashboard:chairman_project", args=[a.pk])
    html = show(client, chairman, roles.CHAIRMAN, url)
    for text in (
        'id="ch-workspace"',
        "Architecture",
        "What are the main parts?",
        "The phone and the queue",
        "Changes <b>2</b>",
        "Device first",
        "Question · Architecture",
        "Which queue?",
        "Keep it local",
        "Login works",
        "Write three tests",
        f"0 of {a.batch.members.count()} · Missing",
        "Finished to-dos <b>1</b>",
    ):
        assert text in html, text
    assert "Untouched" not in html
    file = FileRecord.objects.get(original_file_name="design.pdf")
    assert client.get(reverse("files:download", args=[file.pk])).status_code == 200
    show(client, principal, roles.PRINCIPAL, reverse("projects:detail", args=[a.pk]))
    moved = client.get(reverse("projects:detail", args=[a.pk]) + "?tab=workspace")
    assert moved.url.endswith("#ch-workspace")


def test_a_project_with_nothing_yet_has_no_empty_boxes(client, college, chairman, monkeypatch):  # noqa: F811
    stop_the_clock(monkeypatch, page)
    SectionPublication.objects.all().delete()
    name = {u.login_id: u for u in User.objects.all()}
    ravi, asha, mentor = (name[key] for key in ("25EC001", "25EC002", "EMP1088"))
    Project.objects.filter(pk=college["project"]["Y2"].pk).update(domain=None)
    TRLLevel.objects.all().delete()
    assert text_of(client, chairman, college["project"]["Y2"]).startswith(
        " ".join(
            [
                "‹ Projects attendance Kiosk Electronics · II Year · Section I · Batch 1",
                "Team Student Roll number Phone",
                f"{ravi.full_name} Leader 25EC001 {ravi.phone} {asha.full_name} 25EC002 {asha.phone}",
                f"{mentor.full_name} Mentor EMP1088 {mentor.phone}",
                "Project details TRL 1",
                "Milestones 0 of 3 Problem Selection due 10 Aug Overdue System Design due 10 Sep Overdue",
                "Final Project Submission due 30 Nov Previous",
            ]
        )
    )


def test_a_document_says_where_it_stands_with_the_mentor(full, chairman, head):  # noqa: F811
    a, first = full["project"]["A"], User.objects.get(login_id="22CS001")
    step = a.milestones.get(definition__sequence_no=3)
    report = DeliverableRequirement.objects.create(definition=step.definition, sequence_no=21, name="Report")
    _submit(step, first, 1, [(report, _store(first, "report.pdf"))])
    MilestoneProgress.objects.filter(pk=step.pk).update(student_note="The last chapter follows on Monday")

    def row():
        found = opened(a)["milestones"]["rows"][2]
        return found["state"], found["notes"]

    note = ("Batch", "The last chapter follows on Monday")
    assert row() == ("Awaiting approval", [note])
    sent = step.submissions.get()
    MilestoneDecision.objects.create(progress=step, submission=sent, kind="RETURN", actor=head, reason="See below")
    item = sent.items.get()
    DeliverableItemOutcome.objects.create(item=item, outcome="CORRECTION", feedback="Add the test results", actor=head)
    assert row() == ("Changes requested", [("Mentor", "See below"), note])
    assert opened(a)["milestones"]["rows"][2]["documents"][0]["feedback"] == "Add the test results"
    step.refresh_from_db()
    MilestoneDecision.objects.create(progress=step, submission=sent, kind="EXCEPTION", actor=head, reason="Lab closed")
    MilestoneProgress.objects.filter(pk=step.pk).update(status="APPROVED", approved_at=at(9, 15))
    assert row() == ("Approved with exception", [("Mentor", "Lab closed"), note])


def test_an_extended_milestone_says_so(full, chairman, head):  # noqa: F811
    a = full["project"]["A"]
    step = a.milestones.get(definition__sequence_no=3)
    longer = {"definition": step.definition, "new_deadline": at(12, 7), "set_by": head}
    DeadlineExtension.objects.create(project=a, **longer)
    MilestoneProgress.objects.filter(pk=step.pk).update(effective_deadline=at(12, 7))
    assert opened(a)["milestones"]["rows"][2]["when"] == "due 7 Dec (extended)"


def test_the_final_submission_is_the_last_step(full, chairman):  # noqa: F811
    a, first = full["project"]["A"], User.objects.get(login_id="22CS001")
    final = _final(a, first, "SUBMITTED")

    def row(**values):
        FinalSubmission.objects.filter(pk=final.pk).update(**values)
        found = opened(a)["milestones"]
        last = found["rows"][-1]
        names = [doc["name"] for doc in last["documents"]]
        assert (last["name"], found["done"], found["total"]) == ("Final submission", 2, 3)
        return last["done"], last["when"], last["mark"], last["state"], names, last["notes"]

    assert row(submitted_at=at(9, 12)) == (False, "12 Sep", "", "Awaiting approval", ["Report"], [])
    returned = {"status": "RETURNED", "mentor_comment": "Sign the first page"}
    asked = [("Mentor", "Sign the first page")]
    assert row(**returned) == (False, "due 30 Nov", "", "Changes requested", [], asked)
    approved = {"status": "APPROVED", "approved_at": at(9, 14), "is_late": True, "closing_note": "Well done"}
    assert row(**approved) == (True, "14 Sep, due 30 Nov", "Late", "", ["Report"], [("Mentor", "Well done")])


def test_a_review_says_when_it_is_held_and_whether_results_are_out(college, chairman):  # noqa: F811
    a, review = college["project"]["A"], college["r1"]
    offering, venue = a.batch.offering, Venue.objects.create(name="Seminar Hall 2")

    def shown():
        return [(r["name"], r["when"], r["venue"], r["state"], r["marks"]) for r in opened(a)["reviews"]]

    def hold(day, **values):
        times = {"start_time": datetime.time(10, 30), "end_time": datetime.time(12), "venue": venue}
        held = ReviewSession.objects.create(
            review=review, offering=offering, date=datetime.date(2026, 9, day), **times, **values
        )
        held.batches.add(a.batch)

    ReviewSession.objects.all().delete()
    assert shown() == [("Review 1", "", "", "Not scheduled", None)]
    hold(10, status=ReviewSession.Status.CANCELLED)
    assert shown() == [("Review 1", "10 Sep 10:30–12:00", "Seminar Hall 2", "Session cancelled", None)]
    hold(20)
    assert shown() == [("Review 1", "20 Sep 10:30–12:00", "Seminar Hall 2", "", None)]
    ReviewSession.objects.filter(status="SCHEDULED").update(date=datetime.date(2026, 9, 15))
    assert shown() == [("Review 1", "15 Sep 10:30–12:00", "Seminar Hall 2", "Results pending", None)]
    SectionPublication.objects.filter(review=review, offering=offering).delete()
    assert shown() == []


def test_marks_stay_off_the_page_until_the_head_releases_them(full, chairman, client):  # noqa: F811
    ResultRelease.objects.all().delete()
    assert [review["marks"] for review in opened(full["project"]["A"])["reviews"]] == [None]


def test_the_latest_five_hours_and_posts_stand_open_and_the_others_fold(full, chairman):  # noqa: F811
    a, mentor = full["project"]["A"], full["kumar"]
    for day in range(1, 7):
        texts = {"work_completed": f"Day {day}", "pending_work": "x"}
        ProgressLog.objects.create(project=a, mentor=mentor.faculty, created_at=at(8, day), **texts)
        DiscussionPost.objects.create(project=a, author=mentor, text=f"Post {day}", created_at=at(8, day))
    hours, posts = opened(a)["hours"], opened(a)["posts"]
    assert hours["n"] == posts["n"] == 8
    open_ones, folded = (
        [log.work_completed for group in hours[part]["groups"] for log in group["logs"]]
        for part in ("latest", "earlier")
    )
    assert open_ones == ["Valve tested", "Valve drawn", "Day 6", "Day 5", "Day 4"]
    assert folded == ["Day 3", "Day 2", "Day 1"]
    assert (hours["latest"]["n"], hours["earlier"]["n"]) == (5, 3)
    assert [post.text for post in posts["earlier"]] == ["Post 1", "Post 2", "Post 3"]
    assert [post.text for post in posts["latest"]][-1] == "It is ready"  # a talk is read downwards


def test_project_hours_stand_under_the_milestone_they_were_about(client, college, chairman):  # noqa: F811
    """Its name once, whatever the number of entries; a comment and a name reach across all columns there are."""
    a, mentor = college["project"]["A"], college["kumar"]
    first, second = (a.milestones.get(definition__sequence_no=n) for n in (1, 2))

    def hour(day, *milestones, **more):
        texts = {"work_completed": f"Day {day}", "pending_work": "x", **more}
        log = ProgressLog.objects.create(project=a, mentor=mentor.faculty, created_at=at(9, day), **texts)
        log.milestones.add(*milestones)
        return log

    hour(1)
    hour(2)
    assert "No milestone" not in text_of(client, chairman, a)  # nothing to tell apart
    hour(3, first)
    ProgressComment.objects.create(log=hour(4, first), author=mentor, text="Seen", created_at=at(9, 5))
    hour(6, first, second)
    groups = [(g["about"], [log.work_completed for log in g["logs"]]) for g in opened(a)["hours"]["latest"]["groups"]]
    assert groups == [
        ("Problem Selection, System Design", ["Day 6"]),
        ("Problem Selection", ["Day 4", "Day 3"]),
        ("No milestone", ["Day 2", "Day 1"]),
    ]

    def widths():
        html = show(client, chairman, roles.CHAIRMAN, reverse("dashboard:chairman_project", args=[a.pk]))
        table = html.split("ch-hours", 2)[2].split("</table>")[0]
        return table.count('scope="col"'), {int(n) for n in re.findall(r'colspan="(\d+)"', table)}

    assert widths() == (3, {3})
    hour(7, second, issues_blockers="Pump", next_action="Clean it")
    assert widths() == (5, {5})


def test_the_final_submission_has_a_line_of_its_own_only_when_it_says_more(full, semester, chairman):  # noqa: F811
    """With nothing handed in and the date of a milestone, that milestone says it already."""
    a = full["project"]["A"]

    def last():
        row = opened(a)["milestones"]["rows"][-1]
        return row["name"], row["when"]

    assert last() == ("Final Project Submission", "due 30 Nov")
    SemesterProject.objects.filter(pk=semester.pk).update(final_submission_deadline=at(12, 5))
    assert last() == ("Final submission", "due 5 Dec")
    SemesterProject.objects.filter(pk=semester.pk).update(final_submission_deadline=None)
    assert last() == ("Final Project Submission", "due 30 Nov")


def test_a_prime_batch_has_the_branch_of_each_student(client, college, chairman):  # noqa: F811
    text = text_of(client, chairman, college["project"]["P1"])
    assert "Team Student Roll number Branch Phone" in text and " ME " in text and " ECE " in text


def test_a_definition_still_with_the_mentor_is_shown_as_such(client, college, chairman):  # noqa: F811
    b, first = college["project"]["B"], User.objects.get(login_id="22CS003")
    sent = {"title": "Rain alarm", "description": "Grain gets wet on the terrace."}
    ProblemSubmission.objects.create(project=b, number=1, text=sent, submitted_by=first)
    text = text_of(client, chairman, b)
    assert "Project brief Awaiting approval Title Rain alarm Problem description Grain gets wet on the terrace." in text
    Project.objects.filter(pk=b.pk).update(title="Rain gauge", description="Agreed text")
    assert "Project brief Problem description Agreed text Team" in text_of(client, chairman, b)


def test_every_version_of_the_definition_folds_under_the_brief(client, college, chairman, monkeypatch):  # noqa: F811
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    a, mentor = college["project"]["A"], college["kumar"]
    sent = ProblemSubmission.objects.create(
        project=a, number=1, text={"title": "x"}, submitted_by=mentor, state="RETURNED", feedback="Name the farm"
    )
    sent_back = {"kind": "RETURN", "text": {"title": "x"}, "submission": sent, "updated_at": at(9, 3)}
    ProblemVersion.objects.create(project=a, actor=mentor, **sent_back)
    ProblemVersion.objects.create(project=a, kind="EDIT", actor=mentor, updated_at=at(9, 4))  # the Batch's own draft
    text = text_of(client, chairman, a)
    mentor.refresh_from_db()
    entry = f"Returned V1 for revision {mentor.full_name} · 03 Sep, 12:00 Mentor Name the farm Title x"
    assert f"Version history 1 {entry} Team" in text


def test_a_version_shows_what_is_new_in_it(client, college, chairman):  # noqa: F811
    """The rest stands in the version before it: a text is read once, and a decision that changes nothing is a line."""
    a, mentor = college["project"]["A"], college["kumar"]
    first = {"title": "Drip", "description": "Fields dry out", "scope": "One farm"}
    second = {**first, "description": "Fields dry out in May", "scope": ""}
    for number, sent, approved in ((1, first, first), (2, second, {**second, "title": "Drip valve"})):
        by = {"text": sent, "submitted_by": mentor, "state": "APPROVED"}
        made = ProblemSubmission.objects.create(project=a, number=number, **by)
        for kind, text, day in (("SUBMIT", sent, number * 2), ("APPROVE", approved, number * 2 + 1)):
            row = {"kind": kind, "text": text, "submission": made, "updated_at": at(9, day)}
            ProblemVersion.objects.create(project=a, actor=mentor, **row)
    history = opened(a)["brief"]["history"]
    shown = [[(part["label"], re.sub(r"<[^>]+>", "", part["html"]).strip()) for part in h["parts"]] for h in history]
    assert shown == [
        [("Title", "Drip valve")],
        [("Problem description", "Fields dry out in May"), ("Scope", "–")],
        [],
        [("Title", "Drip"), ("Problem description", "Fields dry out"), ("Scope", "One farm")],
    ]
    html = show(client, chairman, roles.CHAIRMAN, reverse("dashboard:chairman_project", args=[a.pk]))
    assert html.count('<details class="ch-version">') == 3 and html.count('<p class="ch-version">') == 1


def test_an_achievement_is_named_by_what_it_is(college, chairman):  # noqa: F811
    a, mentor = college["project"]["Y2"], college["kumar"]
    kinds = [("COMPETITION", {}), ("COMPETITION", {"result": "WINNER", "level": "STATE"}), ("OTHER", {}), ("PAPER", {})]
    for day, (kind, values) in enumerate(kinds, 1):
        Achievement.objects.create(
            kind=kind,
            scope="PROJECT",
            project=a,
            status="VERIFIED",
            academic_year=a.semester.academic_year,
            title="x",
            achieved_on=datetime.date(2026, 9, day),
            submitted_by=mentor,
            **values,
        )
    assert [row["what"] for row in opened(a)["achievements"]] == ["Paper", "", "Winner, State", "Competition"]


def test_an_event_outside_the_college_shows_where_it_stands(client, college, chairman):  # noqa: F811
    a = college["project"]["A"]
    event = Achievement.objects.create(
        kind="COMPETITION",
        scope="PROJECT",
        project=a,
        outside=True,
        status="ATTENDING",
        academic_year=a.semester.academic_year,
        title="Robo Cup",
        organiser="IIT Madras",
        achieved_on=datetime.date(2026, 9, 20),
        submitted_by=college["kumar"],
    )
    event.students.set([a.batch.leader])
    leader = User.objects.get(login_id="22CS001").full_name
    assert f"Attending Robo Cup IIT Madras {leader} 20 Sep 2026" in text_of(client, chairman, a)


def test_the_brief_has_all_the_batch_wrote_in_the_apps_own_order(college, chairman):  # noqa: F811
    def labels(name):
        return [part["label"] for part in opened(college["project"][name])["brief"]["parts"]]

    assert labels("P1") == ["Objectives"] and labels("P2") == []
    Project.objects.filter(pk=college["project"]["P1"].pk).update(description="d", abstract="a", scope="s")
    assert labels("P1") == ["Problem description", "Objectives", "Abstract", "Scope"]


def test_the_facts_leave_out_what_is_not_known(college, semester, chairman):  # noqa: F811
    field = college["project"]["P2"].domain
    assert opened(college["project"]["P2"])["facts"] == [
        ("Field", field.name, f"{reverse('dashboard:chairman_projects')}?field={field.pk}", False),
        ("TRL 4", "Technology validated in lab", "", False),
    ]
    Project.objects.filter(pk=college["project"]["P2"].pk).update(domain=None)
    TRLLevel.objects.all().delete()
    assert opened(college["project"]["P2"])["facts"] == [("TRL", "4", "", False)]


def test_the_heads_remark_is_read_by_those_the_list_is_shared_with(college, chairman, principal, chosen):  # noqa: F811
    def remark(user, which="A"):
        project = page.projects().get(pk=college["project"][which].pk)
        facts = page.project_page(user, project, {}, now=NOW)["facts"]
        return [value for label, value, *_ in facts if label == "For visitors"]

    assert remark(chairman) == remark(college["head"]) == ["Waters a field by itself · An old line"]
    assert remark(principal) == []  # not named in either list
    assert [remark(chairman, which) for which in ("P1", "Y2", "P2")] == [
        [],
        [],
        [],
    ]  # no remark, or not of a list for them


def test_the_last_milestone_trl_issue_stands_in_the_details(college, chairman):  # noqa: F811
    """What the tabs say under the title, for as long as they say it."""
    a = college["project"]["A"]

    def issue():
        return {label: value for label, value, _, _ in opened(a)["facts"]}.get("Milestone/TRL")

    assert issue() is None
    raised = Challenge.objects.create(review=college["r1"], project=a, reviewer=college["shah"].faculty, original_trl=5)
    assert issue() == "Review 1 · Unresolved"
    first = a.milestones.get(definition__sequence_no=1).definition
    Challenge.objects.filter(pk=raised.pk).update(status="RESOLVED", final_milestone=first, final_trl=4)
    assert issue() == f"Review 1 · Resolved · {first.name} · TRL 4"
    Challenge.objects.filter(pk=raised.pk).update(final_milestone=None)
    assert issue() == "Review 1 · Resolved · TRL 4"
    Project.objects.filter(pk=a.pk).update(status=Project.Status.COMPLETED, completed_at=NOW)
    assert issue() is None


def test_a_project_of_three_branches_links_to_each(client, college, chairman):  # noqa: F811
    url = reverse("dashboard:chairman_project", args=[college["project"]["P1"].pk])
    html = show(client, chairman, roles.CHAIRMAN, url)
    for branch in ("cse", "ece", "me"):
        found = college["master"][branch]
        assert f'href="{reverse("dashboard:chairman_projects")}?branch={found.pk}">{found.name}</a>' in html
    assert "Computer Science · Electronics · Mechanical Engineering · IV Year · Prime" in main(html)


def test_each_milestone_has_its_date_and_says_when_it_is_late(college, semester, chairman):  # noqa: F811
    def milestones(name):
        found = opened(college["project"][name])["milestones"]
        return found["done"], [(row["done"], row["when"], row["mark"]) for row in found["rows"][:3]]

    late = (True, "6 Sep, due 10 Aug", "Late"), (True, "15 Sep, due 10 Sep", "Late")
    assert milestones("A") == (2, [*late, (False, "due 30 Nov", "")])
    assert milestones("P1") == (3, [(True, "20 Jul", ""), (True, "27 Jul", ""), (True, "3 Aug", "")])
    assert milestones("P2") == (
        1,
        [(True, "10 Sep, due 10 Aug", "Late"), (False, "due 10 Sep", "Overdue"), (False, "due 30 Nov", "")],
    )
    # A date given to this Batch alone comes before the general one
    college["project"]["P2"].milestones.filter(definition__sequence_no=2).update(effective_deadline=at(9, 25))
    assert milestones("P2")[1][1] == (False, "due 25 Sep", "")
    # A Batch whose milestones were never opened has no rows of its own
    college["project"]["Y2"].milestones.all().delete()
    assert milestones("Y2") == (
        0,
        [(False, "due 10 Aug", "Overdue"), (False, "due 10 Sep", "Overdue"), (False, "due 30 Nov", "")],
    )
    # Nothing is due in a project that has ended
    Project.objects.filter(title="Soil Sensor").update(status=Project.Status.COMPLETED, completed_at=at(9, 14))
    assert milestones("P2") == (1, [(True, "10 Sep, due 10 Aug", "Late"), (False, "", ""), (False, "", "")])
    assert opened(college["project"]["P2"])["ended"] == "Completed 14 Sep"


def test_nothing_is_due_once_the_semester_is_closed(college, semester, chairman):  # noqa: F811
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    semester.refresh_from_db()
    rows = opened(college["project"]["Y2"])["milestones"]["rows"]
    assert [(row["when"], row["mark"]) for row in rows] == [("", "")] * 3


def test_a_project_of_an_earlier_semester_names_it(client, college, chairman, semester):  # noqa: F811
    a, place = college["project"]["A"], "Computer Science · IV Year · Section II · Batch 1"
    assert f"{place} Participant" in text_of(client, chairman, a)
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    assert f"{place} · Semester I Participant" in text_of(client, chairman, a)


def test_a_finished_project_says_when_it_was_completed(client, college, chairman):  # noqa: F811
    a = college["project"]["A"]
    Project.objects.filter(pk=a.pk).update(status=Project.Status.COMPLETED, completed_at=at(9, 14))
    text = main(show(client, chairman, roles.CHAIRMAN, reverse("dashboard:chairman_project", args=[a.pk])))
    assert "Computer Science · IV Year · Section II · Batch 1 · Completed 14 Sep" in text


def test_previous_and_next_follow_the_list_it_was_opened_from(college, semester, master, monkeypatch, chairman):  # noqa: F811
    monkeypatch.setattr(listed, "ROWS", 3)
    project = college["project"]
    pages = reverse("dashboard:chairman_projects")

    def way(name, **params):
        ctx = opened(project[name], **{key: str(value) for key, value in params.items()})
        around = [
            (found["title"], found["url"].partition("?")[2]) if found else None
            for found in (ctx["previous"], ctx["next"])
        ]
        assert ctx["back"]["label"] == "Projects"
        return *around, ctx["back"]["url"]

    assert way("P1") == (None, ("Smart Irrigation", ""), pages)
    untitled = "Untitled project Section II · Batch 2"
    by_title = "order=title"
    assert way("P2", order="title") == (
        ("Smart Irrigation", by_title),
        (untitled, by_title),
        f"{pages}?{by_title}&page=2",
    )
    ece = f"branch={master['ece'].pk}&order=title"
    assert way("P1", branch=master["ece"].pk, order="title") == (
        ("attendance Kiosk", ece),
        ("Soil Sensor", ece),
        f"{pages}?{ece}",
    )
    # Opened from a list it is not in: no neighbours, and the way back still works
    assert way("Y2", tab="earned") == (None, None, f"{pages}?tab=earned")


def test_from_the_heads_choice_previous_and_next_follow_that_list(college, chosen, semester, chairman):  # noqa: F811
    ctx = opened(college["project"]["A"], list="visitors")
    assert ctx["previous"]["title"] == "Untitled project Section II · Batch 2"
    assert ctx["next"]["title"] == "Blood Bank Finder"
    assert ctx["next"]["url"].endswith("?list=visitors")
    assert ctx["back"] == {"url": f"{reverse('dashboard:chairman')}#ch-show", "label": "Student projects"}


def test_every_project_of_the_year_opens_and_no_other_address_does(client, college, chairman, semester):  # noqa: F811
    client.force_login(chairman)

    def status(pk):
        return client.get(reverse("dashboard:chairman_project", args=[pk])).status_code

    assert {name: status(project.pk) for name, project in college["project"].items()} == dict.fromkeys(
        ("A", "B", "P1", "P2", "P3", "Y2"), 200
    )
    assert [status(pk) for pk in (999999, 10**25)] == [404, 404]
    # What APMS closes to the Principal is closed here too: a semester that has not started
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.CONFIGURATION)
    assert status(college["project"]["A"].pk) == 403


def test_markup_in_a_project_is_shown_as_text(client, college, chairman):  # noqa: F811
    bad = "<script>alert(1)</script>"
    Project.objects.exclude(title="").update(title=bad, description=bad, abstract=bad, technologies=bad)
    listed_url = reverse("dashboard:chairman_projects")
    for url in (listed_url, f"{listed_url}?q=script", f"{listed_url}{college['project']['A'].pk}/"):
        html = show(client, chairman, roles.CHAIRMAN, url)
        assert bad not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html, url


def test_more_projects_and_more_work_take_no_more_queries(full, chairman, semester):  # noqa: F811
    a, mentor = full["project"]["A"], full["kumar"]

    def queries(work):
        with CaptureQueriesContext(connection) as caught:
            work()
        return len(caught)

    def pages():
        return queries(lambda: listed.projects_page(semester, {"q": "s"})), queries(lambda: opened(a))

    Project.objects.filter(title__in=["Blood Bank Finder", "Soil Sensor"]).update(title="")
    few = pages()
    Project.objects.filter(title="").update(title="Another", description="s")
    statement = DeliverableRequirement.objects.get(name="Problem statement")
    for day in range(1, 5):
        texts = {"work_completed": "x", "pending_work": "x"}
        log = ProgressLog.objects.create(project=a, mentor=mentor.faculty, created_at=at(8, day), **texts)
        ProgressAttendance.objects.create(log=log, student=a.batch.leader, present=False)
        ProgressComment.objects.create(log=log, author=mentor, text="x")
        DiscussionPost.objects.create(project=a, author=mentor, text="x")
        done = (
            statement.definition.progress_rows.get(project=a)
            if hasattr(statement.definition, "progress_rows")
            else None
        )
        done = done or a.milestones.get(definition=statement.definition)
        _submit(done, mentor, 2 + day, [(statement, _store(mentor, f"s-{day}.pdf"))])
    assert pages() == few and few[0] <= 13 and few[1] <= 66, few
