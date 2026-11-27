import datetime

import pytest

from apps.assistant import llm
from apps.batches import services as batches
from apps.core import roles
from apps.dashboard.tests.test_dashboards import enr, submit
from apps.projects import services as projects
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as review_services
from conftest import mark_published


@pytest.fixture(autouse=True)
def no_network(request, monkeypatch):
    """Tests never call the real model (except the live evaluation); a test scripts replies with `model`."""
    if request.node.get_closest_marker("live"):
        return

    def refuse(*args, **kwargs):
        raise AssertionError("A test tried to call the real language model.")

    monkeypatch.setattr(llm, "complete", refuse)


@pytest.fixture
def model(monkeypatch):
    """model(reply, reply, …): each reply is text, or [("tool_name", {args}), …] for tool calls."""
    seen = []

    def script(*replies):
        queue = list(replies)

        def complete(messages, tools=None, max_tokens=3000):
            seen.append({"messages": [dict(m) for m in messages], "tools": tools})
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            if isinstance(reply, str):
                return {"role": "assistant", "content": reply}, 100
            calls = [
                {
                    "id": f"call_{i}",
                    "type": "function",
                    "function": {"name": n, "arguments": __import__("json").dumps(a)},
                }
                for i, (n, a) in enumerate(reply)
            ]
            return {"role": "assistant", "content": None, "tool_calls": calls}, 150

        monkeypatch.setattr(llm, "complete", complete)
        return seen

    return script


@pytest.fixture
def run(section, head, make_faculty, semester):
    """Batch 1 (Kumar: 001-003), Batch 2 (Menon: 004-006). Review 1 published:
    Menon (a co-Mentor) reviews Batch 1, Shah reviews Batch 2."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002", "22CS003"), enr(o, "22CS001")[0])
    b2 = batches.create_batch(section["menon"], o, 2, enr(o, "22CS004", "22CS005", "22CS006"), enr(o, "22CS004")[0])
    projects.define(section["kumar"], b1.project, {"title": "Smart Irrigation Scheduler"})
    projects.add_progress(
        section["menon"],
        b2.project,
        {"work_completed": "Dashboard", "pending_work": "Alerts", "issues_blockers": "None", "next_action": "Demo"},
    )
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER], full_name="Dr. P. Shah")
    r1 = semester.reviews.get(number=1)
    review_services.update_settings(
        head,
        r1,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="COMMON",
        deadline=datetime.date(2099, 1, 1),
        expected_trl=None,
    )
    scheduling.assign_reviewer(head, r1, b1, section["menon"].faculty)
    scheduling.assign_reviewer(head, r1, b2, shah)
    mark_published(r1)
    student = lambda roll: next(s for s in section["students"] if s.roll_number == roll).user  # noqa: E731
    return {
        "o": o,
        "b1": b1,
        "b2": b2,
        "r1": r1,
        "head": head,
        "shah": shah.user,
        "kumar": section["kumar"],
        "menon": section["menon"],
        "priya": student("22CS001"),
        "rohan": student("22CS004"),
    }


def release(run):
    for b, mentor, reviewer in ((run["b1"], run["kumar"], run["menon"]), (run["b2"], run["menon"], run["shah"])):
        submit(mentor, run["r1"], b, "MENTOR")
        submit(reviewer, run["r1"], b, "REVIEWER")
    results.release(run["head"], run["r1"], run["o"])


@pytest.fixture
def eval_world(section, head, make_faculty, make_student, make_user, master, semester):
    """A semester with known answers for the assistant's question set (D-08).

    Section II (published, Review 1 released):
      Batch 1 · Kumar mentors, Menon (a co-Mentor) reviews · 'Smart Irrigation Scheduler'
        22CS001: M1 4,7,8,3 → Mentor 4, Reviewer 5, total 9
        22CS002: full marks → 10
        22CS003: Mentor M1 2,5,5,2 → 3; Reviewer marks absent → 4; total 7
      Batch 2 · Menon mentors, Shah reviews · full marks for everyone → 10; progress entry 'Alerts pending'
    Section I (published, nothing evaluated): Batch 1 · Iyer mentors, Kumar reviews.
    Review 1 needs 'Presentation slides'; Section II's session is in Lab 3 three days from now at 10:00.
    """
    from apps.batches.models import SectionOffering
    from apps.evaluations import services as evals
    from apps.results.tests.test_results_rankings import marks
    from apps.reviews.models import ReviewSession, Venue

    o2 = section["offering"]
    kumar, menon = section["kumar"], section["menon"]
    b1 = batches.create_batch(kumar, o2, 1, enr(o2, "22CS001", "22CS002", "22CS003"), enr(o2, "22CS001")[0])
    b2 = batches.create_batch(menon, o2, 2, enr(o2, "22CS004", "22CS005", "22CS006"), enr(o2, "22CS004")[0])
    projects.define(kumar, b1.project, {"title": "Smart Irrigation Scheduler"})
    projects.add_progress(
        menon,
        b2.project,
        {
            "work_completed": "Dashboard",
            "pending_work": "Alerts pending",
            "issues_blockers": "None",
            "next_action": "Demo",
        },
    )
    make_student("22CS092", section="I")
    make_student("22CS093", section="I")
    iyer = make_faculty("EMP1200", full_name="Dr. R. Iyer")
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], iyer)
    o1 = SectionOffering.objects.get(section__code="I")
    batches.sync_enrollments(o1)
    s1 = batches.create_batch(iyer.user, o1, 1, enr(o1, "22CS091", "22CS092", "22CS093"), enr(o1, "22CS091")[0])
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER], full_name="Dr. P. Shah")

    r1 = semester.reviews.get(number=1)
    review_services.update_settings(
        head,
        r1,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="COMMON",
        deadline=datetime.date.today() + datetime.timedelta(days=9),
        expected_trl=None,
    )
    review_services.save_documents(head, r1, [("Presentation slides", True)])
    scheduling.assign_reviewer(head, r1, b1, menon.faculty)
    scheduling.assign_reviewer(head, r1, b2, shah)
    scheduling.assign_reviewer(head, r1, s1, kumar.faculty)
    lab = Venue.objects.create(name="Lab 3")
    # Today from midnight: already started, so marks are open (T-01), and still listed as today's session.
    session = ReviewSession.objects.create(
        review=r1,
        offering=o2,
        date=datetime.date.today(),
        start_time=datetime.time(0, 0),
        end_time=datetime.time(23, 59),
        venue=lab,
    )
    session.batches.set([b1, b2])
    mark_published(r1)

    full = [5, 10, 10, 5]

    def evaluate(user, batch, kind, individual, absent=()):
        ev = evals.get_or_start(user, r1, batch, kind)
        absent_ids = [m.pk for m in evals.members(batch) if m.enrollment.student.roll_number in absent]
        evals.submit(user, ev, marks(ev, individual, full), absent_ids)

    b1_marks = {"22CS001": [4, 7, 8, 3], "22CS002": full, "22CS003": [2, 5, 5, 2]}
    evaluate(kumar, b1, "MENTOR", b1_marks)
    evaluate(menon, b1, "REVIEWER", {**b1_marks, "22CS003": [0, 0, 0, 0]}, absent=("22CS003",))
    b2_marks = {r: full for r in ("22CS004", "22CS005", "22CS006")}
    evaluate(menon, b2, "MENTOR", b2_marks)
    evaluate(shah.user, b2, "REVIEWER", b2_marks)
    results.release(head, r1, o2)

    student = {s.roll_number: s.user for s in section["students"]}
    return {
        "head": head,
        "admin": make_user("EMP0001", roles=[roles.ADMIN], full_name="Admin Office"),
        "kumar": kumar,
        "menon": menon,
        "shah": shah.user,
        "iyer": iyer.user,
        "priya": student["22CS001"],
        "aditi": student["22CS003"],
        "rohan": student["22CS004"],
        "isha": s1.leader.user,  # 22CS091, Section I: review published, slides not uploaded
        "b1": b1,
        "b2": b2,
        "s1": s1,
        "r1": r1,
    }
