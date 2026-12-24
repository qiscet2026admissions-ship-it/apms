import datetime
import uuid

import pytest

from apps.academics.models import Branch, Department, Faculty, Section, Student, YearDefinition
from apps.accounts.models import User
from apps.core import roles as R


@pytest.fixture
def make_user(db):
    """make_user("22CS041", roles=["STUDENT"]) -> saved User with those roles."""
    counter = {"n": 0}

    def _make(login_id=None, roles=(), full_name=None, must_change_password=False, **extra):
        counter["n"] += 1
        login_id = login_id or f"U{counter['n']:04d}"
        user = User.objects.create_user(
            login_id,
            full_name or f"User {login_id}",
            password="pass-12345",
            must_change_password=must_change_password,
            **extra,
        )
        for code in roles:
            user.grant_role(code)
        return user

    return _make


@pytest.fixture(autouse=True)
def _own_backup_folder(monkeypatch, tmp_path_factory):
    """No test reads or writes this computer's backups, nor the time of the automatic jobs kept beside them."""
    monkeypatch.setenv("APMS_BACKUP_ROOT", str(tmp_path_factory.getbasetemp() / f"backups-{uuid.uuid4().hex}"))


@pytest.fixture
def file_root(settings, tmp_path):
    settings.PROTECTED_FILE_ROOT = tmp_path / "files"
    return settings.PROTECTED_FILE_ROOT


@pytest.fixture
def master(db):
    """CSE/ECE departments and branches, Sections I–III, Years I–IV (seeded)."""
    cse = Department.objects.create(code="CSE", name="Computer Science")
    ece = Department.objects.create(code="ECE", name="Electronics")
    return {
        "cse_dept": cse,
        "ece_dept": ece,
        "cse": Branch.objects.create(department=cse, code="CSE", name="Computer Science"),
        "ece": Branch.objects.create(department=ece, code="ECE", name="Electronics"),
        "sections": {c: Section.objects.create(code=c, display_name=f"Section {c}") for c in ["I", "II", "III"]},
        "years": {y.year_number: y for y in YearDefinition.objects.all()},
    }


@pytest.fixture
def make_student(make_user, master):
    def _make(roll, year=4, semester=7, section="II", branch="cse", status="ACTIVE"):
        user = make_user(roll, roles=[R.STUDENT])
        return Student.objects.create(
            user=user,
            roll_number=roll,
            branch=master[branch],
            current_year=master["years"][year],
            current_semester_no=semester,
            current_section=master["sections"][section],
            status=status,
        )

    return _make


@pytest.fixture
def make_faculty(make_user, master):
    def _make(employee_id, roles=(R.MENTOR, R.REVIEWER), status="ACTIVE", **extra):
        user = make_user(employee_id, roles=roles, **extra)
        return Faculty.objects.create(user=user, employee_id=employee_id, department=master["cse_dept"], status=status)

    return _make


@pytest.fixture
def head(make_faculty):
    return make_faculty("EMP1021", roles=[R.HEAD]).user


@pytest.fixture
def semester(head):
    """2026–27 active, Semester I active with three milestones (M1 due 10 Aug 2026)."""
    from apps.years import services as years

    year = years.create_year(head, 2026)
    sem = year.semesters.get(semester_no=1)
    years.replace_milestones(
        head,
        sem,
        [
            ("Problem Selection", datetime.date(2026, 8, 10), ""),
            ("System Design", datetime.date(2026, 9, 10), ""),
            ("Final Project Submission", datetime.date(2026, 11, 30), ""),
        ],
    )
    years.save_final_submission(head, sem, datetime.date(2026, 11, 30), [("Report", True)])
    years.set_ranking_weights(head, sem, 60, 20, 20)
    from apps.reviews import services as reviews

    reviews.apply_preset(head, sem, "agreed-2026")
    years.activate_year(head, year)
    sem.refresh_from_db()
    return sem


@pytest.fixture
def section(master, semester, make_student, make_faculty, head):
    """IV CSE II: six Active students, Mentors Kumar and Menon, one Detained and one other-Section student."""
    from apps.batches import services as batches
    from apps.batches.models import SectionOffering

    students = [make_student(f"22CS0{n:02d}") for n in range(1, 7)]
    make_student("22CS090", status="DETAINED")
    make_student("22CS091", section="I")
    kumar, menon = make_faculty("EMP1088"), make_faculty("EMP1090")
    args = (semester, master["years"][4], master["cse"], master["sections"]["II"])
    batches.assign_mentor(head, *args, kumar)
    batches.assign_mentor(head, *args, menon)
    offering = SectionOffering.objects.get()
    batches.sync_enrollments(offering)
    return {"offering": offering, "students": students, "kumar": kumar.user, "menon": menon.user}


def enrollment_ids(offering, *rolls):
    return [offering.enrollments.get(student__roll_number=r).pk for r in rolls]


@pytest.fixture
def batch(section):
    """Batch 1 of Kumar: 22CS001 (Leader), 22CS002, 22CS003."""
    from apps.batches import services as batches

    o = section["offering"]
    return batches.create_batch(
        section["kumar"], o, 1, enrollment_ids(o, "22CS001", "22CS002", "22CS003"), enrollment_ids(o, "22CS001")[0]
    )


def mark_published(review):
    """Tests: publish a review for every Section with Batches, skipping the readiness checks.

    Batches without a session get one that started yesterday, as marks open only once it starts (T-01).
    """
    from apps.batches.models import SectionOffering
    from apps.reviews.models import Review, ReviewSession, SectionPublication, Venue

    Review.objects.filter(pk=review.pk).update(status="PUBLISHED")
    venue, _ = Venue.objects.get_or_create(name="Test Room", defaults={"capacity": 100})
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    for offering in SectionOffering.objects.filter(semester=review.semester_id, batches__isnull=False).distinct():
        SectionPublication.objects.get_or_create(review=review, offering=offering)
        waiting = offering.batches.exclude(review_sessions__review=review)
        if waiting.exists():
            session = ReviewSession.objects.create(
                review=review,
                offering=offering,
                date=yesterday,
                start_time=datetime.time(9, 0),
                end_time=datetime.time(10, 0),
                venue=venue,
            )
            session.batches.set(waiting)
    review.refresh_from_db()
    return review


def open_ticket(ticket_id):
    """Expected behaviour for an open ticket in TICKETS.md.

    The test is expected to fail until the ticket is fixed; once it passes, strict xfail
    turns it red, which is the cue to remove this marker and close the ticket.
    """

    def mark(fn):
        fn = pytest.mark.ticket(fn)
        return pytest.mark.xfail(strict=True, reason=f"{ticket_id} is open")(fn)

    return mark


@pytest.fixture
def review_world(section, head, semester, make_faculty, file_root):
    """Review 1 published for IV CSE II; its one session started yesterday.

    Batch 1: Kumar, 22CS001 (Leader)–003 · Batch 2: Menon, 22CS004 (Leader)–006 · finalised.
    Reviewer Shah (EMP1102) for both Batches. Deadline far ahead; documents Slides (required)
    and Demo video (optional).
    """
    from apps.batches import services as batches
    from apps.reviews import scheduling
    from apps.reviews import services as reviews

    o = section["offering"]
    ids = lambda *r: enrollment_ids(o, *r)  # noqa: E731
    b1 = batches.create_batch(section["kumar"], o, 1, ids("22CS001", "22CS002", "22CS003"), ids("22CS001")[0])
    b2 = batches.create_batch(section["menon"], o, 2, ids("22CS004", "22CS005", "22CS006"), ids("22CS004")[0])
    batches.confirm_formation(section["kumar"], o)
    batches.confirm_formation(section["menon"], o)
    shah = make_faculty("EMP1102", roles=[R.REVIEWER])
    r1 = semester.reviews.get(number=1)
    reviews.update_settings(
        head,
        r1,
        mentor_score_max=r1.mentor_score_max,
        reviewer_score_max=r1.reviewer_score_max,
        rubric_mode=r1.rubric_mode,
        deadline=datetime.date.today() + datetime.timedelta(days=30),
        expected_trl=None,
    )
    reviews.save_documents(head, r1, [("Slides", True), ("Demo video", False)])
    venue = scheduling.save_venue(head, None, "Lab 3", 60)
    session = scheduling.save_session(
        head,
        r1,
        o,
        date=datetime.date.today() - datetime.timedelta(days=1),
        start_time=datetime.time(10, 0),
        venue=venue,
        batches=[b1, b2],
    )
    for b in (b1, b2):
        scheduling.assign_reviewer(head, r1, b, shah)
    scheduling.publish(head, r1, o)
    r1.refresh_from_db()
    o.refresh_from_db()
    return {
        "o": o,
        "b1": b1,
        "b2": b2,
        "r1": r1,
        "session": session,
        "venue": venue,
        "head": head,
        "kumar": section["kumar"],
        "menon": section["menon"],
        "shah": shah,
        "students": section["students"],
        "semester": semester,
    }


def full_marks(evaluation, value=None):
    """Every mark box of an evaluation, as the form posts them (m-<criterion>-<member|g>)."""
    from apps.evaluations import services as evaluations

    data = {}
    people = evaluations.members(evaluation.batch)
    for s in evaluation.rubric.sections.all():
        for c in s.criteria.all():
            mark = c.max_marks if value is None else min(value, c.max_marks)
            if s.kind == "GROUP":
                data[f"m-{c.pk}-g"] = mark
            else:
                for m in people:
                    data[f"m-{c.pk}-{m.pk}"] = mark
    return data


def service_marks(evaluation):
    """full_marks keyed the way evaluations.services expects: {(criterion, member or None): mark}."""
    return {
        (int(k.split("-")[1]), None if k.endswith("-g") else int(k.split("-")[2])): v
        for k, v in full_marks(evaluation).items()
    }


def submit_final(w, batch):
    """Open final submission (Review 3 released for the Section) and have the Leader submit (tests only)."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.results.models import ResultRelease
    from apps.submissions import services as submissions

    last = w["semester"].reviews.order_by("-number").first()
    ResultRelease.objects.get_or_create(review=last, offering=w["o"], defaults={"released_by": w["head"]})
    leader = batch.leader.user
    for item in w["semester"].checklist_items.all():
        submissions.upload(leader, batch.project, item, SimpleUploadedFile("r.pdf", b"%PDF-1.4", "application/pdf"))
    return submissions.submit(leader, batch.project)
