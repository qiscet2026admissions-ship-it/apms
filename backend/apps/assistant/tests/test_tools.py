"""The assistant sees exactly what each user may see on the pages (D-08). Leak tests first."""

from apps.assistant import tools
from apps.assistant.tools import Ctx
from apps.batches import services as batches
from apps.core import roles
from apps.dashboard.tests.test_dashboards import enr, submit

from .conftest import release


def ask(user, role, name, **args):
    return tools.call(Ctx(user, role), name, args)


def names(user):
    return {t["function"]["name"] for t in tools.schemas(Ctx(user, roles.STUDENT))}


# ------------------------------------------------------------------ students


def test_student_sees_only_their_own_batch(run):
    priya = run["priya"]
    found = ask(priya, roles.STUDENT, "find_projects", query="")
    assert [p["batch"] for p in found["projects"]] == [1]
    assert ask(priya, roles.STUDENT, "find_projects", query="22CS004")["found"] == 0
    assert "error" in ask(priya, roles.STUDENT, "project_status", batch=2)
    assert "error" in ask(priya, roles.STUDENT, "project_status", project_id=run["b2"].project.pk)
    assert "pending_evaluations" not in names(priya)
    status = ask(priya, roles.STUDENT, "project_status")
    assert status["batch"] == 1 and status["problem"] == "Smart Irrigation Scheduler"


def test_student_marks_only_after_release_and_only_their_own(run):
    priya = run["priya"]
    before = ask(priya, roles.STUDENT, "results")
    assert before["reviews"] == [] and "Review 1" in before["not_released"]
    release(run)
    after = ask(priya, roles.STUDENT, "results", review_number=1)
    (review,) = after["reviews"]
    assert [s["roll_number"] for s in review["students"]] == ["22CS001"]  # never classmates
    assert review["students"][0]["total"] == 10
    assert set(review["students"][0]["scores"]) == {"Mentor", "Reviewer"}
    assert any("rounded half-up to a whole number" in line for line in review["how_scored"])
    assert "error" in ask(priya, roles.STUDENT, "results", project_id=run["b2"].project.pk)


def test_student_ranking_without_the_formula(run):
    release(run)
    mine = ask(run["priya"], roles.STUDENT, "ranking")
    assert mine["ranked"] and mine["who"].startswith("22CS001") and "formula" not in mine  # BR-245
    other = ask(run["priya"], roles.STUDENT, "ranking", roll_number="22CS004")
    assert other["ranked"]  # the rankings page is open to students too (BR-242)
    head = ask(run["head"], roles.HEAD, "ranking", roll_number="22CS001")
    assert "Final = Review %" in head["formula"]


# ---------------------------------------------------------------- reviewers


def test_reviewer_sees_assigned_batches_and_never_mentor_marks(run):
    shah = run["shah"]
    assert [p["batch"] for p in ask(shah, roles.REVIEWER, "find_projects")["projects"]] == [2]
    assert "error" in ask(shah, roles.REVIEWER, "project_status", batch=1)
    release(run)
    (review,) = ask(shah, roles.REVIEWER, "results", batch=2)["reviews"]
    assert all(set(s["scores"]) == {"Reviewer"} for s in review["students"])  # BR-184


def test_co_mentor_reviewing_a_batch_gets_no_mentor_marks_for_it(run):
    release(run)
    menon = run["menon"]
    (as_reviewer,) = ask(menon, roles.MENTOR, "results", batch=1)["reviews"]
    assert all(set(s["scores"]) == {"Reviewer"} for s in as_reviewer["students"])
    (own,) = ask(menon, roles.MENTOR, "results", batch=2)["reviews"]
    assert set(own["students"][0]["scores"]) == {"Mentor", "Reviewer"}


# ------------------------------------------------------------------ mentors


def test_mentor_sees_section_batches_but_not_their_progress_log(run):
    kumar = run["kumar"]
    assert [p["batch"] for p in ask(kumar, roles.MENTOR, "find_projects")["projects"]] == [1, 2]
    other = ask(kumar, roles.MENTOR, "project_status", batch=2)
    assert other["batch"] == 2 and "latest_progress_entry" not in other  # same Section, read only
    own_by_menon = ask(run["menon"], roles.MENTOR, "project_status", batch=2)
    assert own_by_menon["latest_progress_entry"]["next_action"] == "Demo"
    pending = ask(kumar, roles.MENTOR, "pending_evaluations")
    assert [(p["batch"], p["as"], p["evaluator"]) for p in pending["pending"]] == [(1, "Mentor", "you")]


def test_mentor_review_status_hides_section_counts(run):
    status = ask(run["kumar"], roles.MENTOR, "review_status", review_number=1)
    (row,) = status["sections"]
    assert row["published"] and "release_blockers" not in row and "mentor_evaluations_submitted" not in row


# --------------------------------------------------------------------- head


def test_head_sees_blockers_and_who_has_not_submitted(run):
    submit(run["kumar"], run["r1"], run["b1"], "MENTOR")
    status = ask(run["head"], roles.HEAD, "review_status", review_number=1)
    (row,) = status["sections"]
    assert row["mentor_evaluations_submitted"] == "1 of 2"
    assert any("evaluation" in b for b in row["release_blockers"])
    pending = ask(run["head"], roles.HEAD, "pending_evaluations", review_number=1)["pending"]
    assert {(p["batch"], p["as"], p["evaluator"]) for p in pending} == {
        (1, "Reviewer", "User EMP1090"),
        (2, "Mentor", "User EMP1090"),
        (2, "Reviewer", "Dr. P. Shah"),
    }
    tasks = ask(run["head"], roles.HEAD, "my_tasks")
    assert "needs_attention" in tasks and tasks["counts"]["Batches"] == 2


# ------------------------------------------------------------------ the tool layer


def test_bad_calls_return_errors_not_exceptions(run):
    head = run["head"]
    assert "no tool called" in ask(head, roles.HEAD, "drop_tables")["error"]
    assert "error" in ask(head, roles.HEAD, "review_status", review_number="two")
    assert "has no Review 9" in ask(head, roles.HEAD, "review_status", review_number=9)["error"]
    assert ask(head, roles.HEAD, "find_projects", query="Batch 1", unknown="x")["found"] == 1  # extra args ignored


def test_ambiguous_batch_asks_which_one(run, head, semester, master, make_student, make_faculty):
    from apps.batches.models import SectionOffering

    make_student("22CS092", section="I")
    make_student("22CS093", section="I")
    iyer = make_faculty("EMP1200")
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], iyer)
    o1 = SectionOffering.objects.get(section__code="I")
    batches.sync_enrollments(o1)
    batches.create_batch(iyer.user, o1, 1, enr(o1, "22CS091", "22CS092", "22CS093"), enr(o1, "22CS091")[0])
    error = ask(head, roles.HEAD, "project_status", batch=1)["error"]
    assert "Several projects match" in error and "Section I" in error and "Section II" in error
    assert ask(head, roles.HEAD, "project_status", batch=1, section="II")["section"] == "IV Year · CSE · Section II"


# ------------------------------------------------------------------ rules


def test_explain_rule_quotes_rules_and_decisions(run):
    found = ask(run["priya"], roles.STUDENT, "explain_rule", query="batch lock review")
    assert found["passages"][0]["id"] == "BR-70"
    rounding = ask(run["priya"], roles.STUDENT, "explain_rule", query="rounding")
    assert rounding["passages"][0]["id"] == "D-06"
    by_id = ask(run["priya"], roles.STUDENT, "explain_rule", query="What does D-7 say?")
    assert by_id["passages"][0]["id"] == "D-07"


def test_ranking_formula_rules_are_for_head_and_admin_only(run):
    """BR-245: the formula and weightages are visible only to the Head and Admin."""
    hidden = {"D-05", "UC-16", "BR-230", "BR-231", "BR-232", "BR-233", "BR-234"}
    for query in ("ranking formula weightage", "D-05", "UC-16", "BR-230 ranking weightage"):
        student = {p["id"] for p in ask(run["priya"], roles.STUDENT, "explain_rule", query=query).get("passages", [])}
        mentor = {p["id"] for p in ask(run["kumar"], roles.MENTOR, "explain_rule", query=query).get("passages", [])}
        assert not (student | mentor) & hidden
    head = {p["id"] for p in ask(run["head"], roles.HEAD, "explain_rule", query="D-05")["passages"]}
    assert "D-05" in head
    release(run)
    assert "parts_percent" not in ask(run["priya"], roles.STUDENT, "ranking")
    assert "parts_percent" in ask(run["head"], roles.HEAD, "ranking", roll_number="22CS001")
