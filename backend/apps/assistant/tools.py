"""Read-only tools for the assistant and the MCP server (decision D-08).

Every tool runs as the signed-in user through the same permission checks as the pages, and
returns short JSON with links to the page where the work is done. Text written by users
(problem titles, progress entries) is returned as data; it is never an instruction.
"""

from dataclasses import dataclass, field

from django.urls import reverse
from django.utils import timezone

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.projects import finder
from apps.projects.models import MilestoneProgress, Project
from apps.projects.services import instant_from_parts, project_extension_deadlines

MAX_ROWS = 25


class ToolError(Exception):
    """A question the tool cannot answer as asked (missing or ambiguous details)."""


@dataclass
class Ctx:
    user: object
    role: str  # the role the user is working in (dashboard and menu); permissions use every held role


@dataclass
class Tool:
    name: str
    description: str
    fn: object
    properties: dict = field(default_factory=dict)
    required: tuple = ()
    roles: tuple = ()  # empty: every role

    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {"type": "object", "properties": self.properties, "required": list(self.required)},
            },
        }


TOOLS = {}


def tool(name, description, properties=None, required=(), roles=()):
    def register(fn):
        TOOLS[name] = Tool(name, description, fn, properties or {}, tuple(required), tuple(roles))
        return fn

    return register


def available(ctx):
    held = set(ctx.user.role_codes())
    return [t for t in TOOLS.values() if not t.roles or held & set(t.roles)]


def schemas(ctx):
    return [t.schema() for t in available(ctx)]


def call(ctx, name, arguments):
    """Run one tool; errors come back as {"error": ...} for the model to explain."""
    t = next((t for t in available(ctx) if t.name == name), None)
    if t is None:
        return {"error": f"There is no tool called {name} for this user."}
    args = {k: v for k, v in (arguments or {}).items() if k in t.properties and v not in (None, "")}
    try:
        return t.fn(ctx, **args)
    except ActionNotAllowed as exc:
        return {"error": exc.reason}
    except ToolError as exc:
        return {"error": str(exc)}
    except (TypeError, ValueError):
        return {"error": f"The details given to {name} were not understood."}


# ------------------------------------------------------------ resolving


NUMBER = {"type": "integer"}
TEXT = {"type": "string"}
REVIEW = {"type": "integer", "description": "Review number, e.g. 2 for Review 2."}
PROJECT = {
    "project_id": {"type": "integer", "description": "Project id from find_projects."},
    "batch": {"type": "integer", "description": "Batch number."},
    "section": {
        "type": "string",
        "description": "Section, e.g. 'II' or 'IV CSE II'. Needed when Batch numbers repeat.",
    },
}


def _link(name, *args, query=""):
    return reverse(name, args=args) + (f"?{query}" if query else "")


def _semester():
    from apps.dashboard.services import active_semester

    semester = active_semester()
    if semester is None:
        raise ToolError("No semester is running.")
    return semester


def _section_matches(offering, text):
    words = text.lower().replace("section", " ").replace("year", " ").split()
    label = str(offering).lower().replace("·", " ").split()
    return all(w in label for w in words)


def _project(ctx, project_id=None, batch=None, section=None):
    """The project asked about, within what the user may see."""
    if project_id is not None:
        project = Project.objects.filter(pk=int(project_id)).first()
        if project is None:
            raise ToolError(f"There is no project {project_id}.")
        require(ctx.user, "project.view", project)
        return project
    semester = _semester()
    qs = finder.scoped(ctx.user, Project.objects.filter(batch__offering__semester=semester))
    if ctx.role == roles.STUDENT and batch is None and not section:
        qs = qs.filter(batch__members__enrollment__student__user=ctx.user).distinct()
    if batch is not None:
        qs = qs.filter(batch__number=int(batch))
    candidates = [
        p
        for p in qs.select_related("batch__offering__section")
        if not section or _section_matches(p.batch.offering, section)
    ]
    if not candidates:
        raise ToolError("No project you can see matches that. Use find_projects to search.")
    if len(candidates) > 1:
        choices = ", ".join(
            f"Batch {p.batch.number} of {p.batch.offering} (project_id {p.pk})" for p in candidates[:10]
        )
        raise ToolError(f"Several projects match: {choices}. Ask which one.")
    return candidates[0]


def _review(semester, number):
    review = semester.reviews.filter(number=int(number)).first()
    if review is None:
        raise ToolError(f"{semester.label} has no Review {number}.")
    return review


def _num(value):
    """Decimals as plain numbers for JSON: 4.00 → 4, 3.50 → 3.5."""
    if value is None:
        return None
    value = float(value)
    return int(value) if value.is_integer() else round(value, 2)


def _date(value):
    if value is None:
        return None
    if hasattr(value, "tzinfo"):
        value = timezone.localtime(value)
        return value.strftime("%d %b %Y %H:%M")
    return value.strftime("%d %b %Y")


def _project_line(p, summary=None):
    if summary is None:
        rows = _milestone_rows(p)
        summary = {
            "approved": sum(r.is_approved for r in rows),
            "total": len(rows),
            "current": next((r for r in rows if r.is_current), None),
        }
    current = summary["current"]
    return {
        "project_id": p.pk,
        "section": str(p.batch.offering),
        "batch": p.batch.number,
        "problem": p.title or None,
        "mentor": p.batch.mentor_assignment.faculty.user.full_name
        if p.batch.mentor_assignment.active
        else "No active mentor",
        "milestones_approved": f"{summary['approved']} of {summary['total']}",
        "current_milestone": (
            f"Milestone M{current.definition.sequence_no} {current.definition.name} ({current.display})"
        )
        if current
        else None,
        "current_milestone_deadline": _date(current.effective_deadline) if current else None,
        "trl": p.current_trl,
        "status": p.get_status_display(),
        "link": _link("projects:detail", p.pk),
    }


def _milestone_rows(project):
    """Mirror the page's progress states without creating lazily initialised rows."""
    semester = project.semester
    definitions = list(semester.milestones.filter(active=True).order_by("sequence_no"))
    recorded = {row.definition_id: row for row in project.milestones.filter(definition__active=True)}
    extensions = project_extension_deadlines(project)
    rows = []
    for definition in definitions:
        definition.semester = semester
        row = recorded.get(definition.pk)
        if row is None:
            deadline = instant_from_parts(definition, project, extensions.get(definition.pk))
            row = MilestoneProgress(project=project, definition=definition, effective_deadline=deadline)
        row.definition = definition
        rows.append(row)
    current = next((r for r in rows if not r.is_approved), None)
    for row in rows:
        row.is_current = row is current
        row.display = (
            "Approved"
            if row.is_approved
            else "Overdue"
            if row.is_overdue
            else "Pending"
            if row.is_current
            else "Locked"
        )
    return rows


# ----------------------------------------------------------------- tools


@tool(
    "college_outcomes",
    "Evidence for exhibition, startup/incubation or government proposal preparation: shortlist scoped projects "
    "using recorded TRL, milestones, verified project achievements and unresolved issues. Includes gaps and "
    "suggested next steps, never certifies commercial viability or funding eligibility. For one project's "
    "concept note or outcome brief, pass project_id from find_projects; otherwise returns a discussion shortlist. "
    "Use for college outcomes, demo candidates, innovation, patents, publications or incubation opportunities.",
    {
        "purpose": {"type": "string", "enum": ["exhibition", "startup", "proposal"]},
        "section": PROJECT["section"],
        "project_id": PROJECT["project_id"],
    },
    roles=roles.NON_HOD_ROLES,
)
def college_outcomes(ctx, purpose="exhibition", section="", project_id=None):
    from .outcomes import PURPOSES, opportunities

    if purpose not in PURPOSES:
        raise ToolError("Choose exhibition, startup or proposal.")
    project = _project(ctx, project_id=project_id) if project_id is not None else None
    semester = project.semester if project is not None else _semester()
    return opportunities(ctx, semester, purpose, section, project)


@tool(
    "my_tasks",
    "The user's own current work, as on their dashboard. Students: their project, current milestone, each "
    "review's session (date, venue), Reviewer, documents still to upload and released marks. Faculty: items "
    "needing attention, evaluations to do, upcoming sessions. Use for 'what should I do', 'what is due', "
    "'when is my review', 'what must we upload'.",
)
def my_tasks(ctx):
    from .tasks import current_tasks

    return current_tasks(ctx)


@tool(
    "find_projects",
    "Search the projects the user may see in the running semester, by Roll Number, student name, Batch number, "
    "Mentor, Reviewer or problem title, optionally within a Section. Returns project ids for other tools.",
    {
        "query": {"type": "string", "description": "Roll Number, name, 'Batch 3', Mentor, Reviewer or title words."},
        "section": PROJECT["section"],
    },
    roles=roles.NON_HOD_ROLES,
)
def find_projects(ctx, query="", section=""):
    semester = _semester()
    qs = finder.scoped(ctx.user, Project.objects.filter(batch__offering__semester=semester))
    qs = (
        finder.search(qs, query)
        .select_related(
            "batch__offering__year",
            "batch__offering__branch",
            "batch__offering__section",
            "batch__mentor_assignment__faculty__user",
        )
        .order_by("batch__offering__section__code", "batch__number")
    )
    found = [p for p in qs if not section or _section_matches(p.batch.offering, section)]
    return {
        "semester": f"{semester.academic_year.name} {semester.label}",
        "found": len(found),
        "projects": [_project_line(p) for p in found[:MAX_ROWS]],
        "more": max(0, len(found) - MAX_ROWS),
    }


@tool(
    "project_status",
    "Everything about one project: members, Mentor, problem, each milestone with its state and deadline, TRL, "
    "open Milestone/TRL issue, review sessions and Reviewers, final submission and the latest progress entry.",
    PROJECT,
    roles=roles.NON_HOD_ROLES,
)
def project_status(ctx, project_id=None, batch=None, section=None):
    from apps.disputes.services import project_note
    from apps.reviews.models import ReviewSession
    from apps.reviews.scheduling import reviewer_for
    from apps.submissions.models import FinalSubmission

    p = _project(ctx, project_id, batch, section)
    b = p.batch
    out = _project_line(p)
    out["members"] = [
        {
            "roll_number": m.enrollment.student.roll_number,
            "name": m.enrollment.student.user.full_name,
            "leader": m.enrollment.student_id == b.leader_id,
        }
        for m in b.members.select_related("enrollment__student__user").order_by("enrollment__student__roll_number")
    ]
    out["milestones"] = [
        {
            "milestone": f"Milestone M{r.definition.sequence_no} {r.definition.name}",
            "state": r.display,
            "deadline": _date(r.effective_deadline),
            "approved": _date(r.approved_at),
        }
        for r in _milestone_rows(p)
    ]
    note = project_note(ctx.user, p)
    out["milestone_trl_issue"] = note["label"] if note else None
    out["reviews"] = []
    for review in b.offering.semester.reviews.filter(publications__offering=b.offering).order_by("number"):
        session = (
            ReviewSession.objects.filter(review=review, batches=b, status="SCHEDULED").select_related("venue").first()
        )
        reviewer = reviewer_for(review, b)
        out["reviews"].append(
            {
                "review": review.name,
                "session": f"{_date(session.date)} {session.start_time:%H:%M}, {session.venue}" if session else None,
                "reviewer": reviewer.user.full_name if reviewer else None,
            }
        )
    if can(ctx.user, "progress.view", p):
        final = FinalSubmission.objects.filter(project=p).first()
        out["final_submission"] = final.get_status_display() if final else "Not submitted"
        log = p.progress_logs.visible().select_related("mentor__user").order_by("-created_at").first()
        out["latest_progress_entry"] = (
            {
                "date": _date(log.created_at),
                "work_completed": log.work_completed,
                "pending_work": log.pending_work,
                "issues_blockers": log.issues_blockers,
                "next_action": log.next_action,
            }
            if log
            else None
        )
    return out


@tool(
    "review_status",
    "Where a review stands for each Section: published or not and what blocks publishing, evaluations submitted, "
    "unresolved Milestone/TRL issues, and whether results are released or what blocks release.",
    {"review_number": REVIEW, "section": PROJECT["section"]},
    required=("review_number",),
    roles=roles.NON_HOD_ROLES,
)
def review_status(ctx, review_number, section=""):
    from apps.results import services as results
    from apps.reviews import scheduling

    semester = _semester()
    review = _review(semester, review_number)
    full = can(ctx.user, "review.publish", review) or ctx.user.has_role(roles.HEAD) or ctx.user.has_role(roles.ADMIN)
    mine = set(
        finder.scoped(ctx.user, Project.objects.filter(batch__offering__semester=semester)).values_list(
            "batch__offering", flat=True
        )
    )
    release = {r["offering"].pk: r for r in results.readiness(review)}
    rows = []
    for row in scheduling.section_readiness(review):
        o = row["offering"]
        if (not full and o.pk not in mine) or (section and not _section_matches(o, section)):
            continue
        item = {
            "section": str(o),
            "published": _date(row["publication"].published_at) if row["publication"] else False,
            "released": False,
        }
        r = release.get(o.pk)
        if r and r["release"]:
            item["released"] = _date(r["release"].released_at)
        if full:
            item["publish_blockers"] = [] if row["publication"] else row["problems"]
            if r:
                item["mentor_evaluations_submitted"] = (
                    f"{r['mentor_done']} of {r['batches']}" if review.mentor_evaluates else None
                )
                item["reviewer_evaluations_submitted"] = f"{r['reviewer_done']} of {r['batches']}"
                item["release_blockers"] = [] if r["release"] else r["problems"]
        rows.append(item)
    out = {
        "review": review.name,
        "status": review.get_status_display(),
        "evaluation_deadline": _date(review.evaluation_deadline),
        "sections": rows,
        "link": _link("reviews:detail", review.pk) if full else _link("projects:list"),
    }
    if full and review.is_configurable:
        from apps.reviews.services import review_problems

        out["setup_blockers"] = review_problems(review)
    return out


@tool(
    "pending_evaluations",
    "Evaluations not yet submitted. For the Head: every Batch and evaluator in the review. For faculty: their own.",
    {"review_number": REVIEW},
    roles=(roles.ADMIN, roles.HEAD, roles.MENTOR, roles.REVIEWER),
)
def pending_evaluations(ctx, review_number=None):
    from apps.core.permissions import decide
    from apps.evaluations import services as evals
    from apps.evaluations.models import Evaluation

    semester = _semester()
    reviews = (
        [_review(semester, review_number)]
        if review_number
        else list(semester.reviews.exclude(status__in=["CONFIGURATION", "COMPLETED"]).order_by("number"))
    )
    pending = []
    for review in reviews:
        if can(ctx.user, "review.extend_evaluation", review):
            published = set(review.publications.values_list("offering_id", flat=True))
            for row in evals.review_progress(review):
                if row["batch"].offering_id not in published:
                    continue
                for kind, ev in (("Mentor", row["mentor"]), ("Reviewer", row["reviewer"])):
                    evaluates = review.mentor_evaluates if kind == "Mentor" else review.reviewer_evaluates
                    if not evaluates or (ev and ev.status == "SUBMITTED"):
                        continue
                    who = (
                        row["batch"].mentor_assignment.faculty.user.full_name
                        if kind == "Mentor"
                        else (row["reviewer_name"].user.full_name if row["reviewer_name"] else "no Reviewer assigned")
                    )
                    pending.append(
                        {
                            "review": review.name,
                            "section": str(row["batch"].offering),
                            "batch": row["batch"].number,
                            "as": kind,
                            "evaluator": who,
                            "status": ev.get_status_display() if ev else "Not started",
                            "deadline": _date(evals.deadline_for(review, ev)),
                            "link": _link("evaluations:progress", review.pk),
                        }
                    )
        else:
            for r in evals.my_worklist(ctx.user):
                if (
                    r["review"].pk == review.pk
                    and r["kind"] == ctx.role
                    and (r["kind"] != "REVIEWER" or review.reviewer_evaluates)
                    and not (r["evaluation"] and r["evaluation"].status == "SUBMITTED")
                ):
                    candidate = r["evaluation"] or Evaluation(review=review, batch=r["batch"], kind=r["kind"])
                    permission = decide(ctx.user, "evaluation.edit", candidate)
                    pending.append(
                        {
                            "review": review.name,
                            "section": str(r["batch"].offering),
                            "batch": r["batch"].number,
                            "as": "Mentor" if r["kind"] == "MENTOR" else "Reviewer",
                            "evaluator": "you",
                            "deadline": _date(evals.deadline_for(review, r["evaluation"])),
                            "can_edit_now": permission.allowed,
                            "edit_blocker": permission.reason or None,
                            "link": _link("evaluations:form", review.pk, r["batch"].pk, r["kind"].lower()),
                        }
                    )
    return {
        "reviews": [{"review": r.name, "deadline": _date(r.evaluation_deadline)} for r in reviews],
        "pending": pending[: MAX_ROWS * 4],
        "count": len(pending),
    }


@tool(
    "results",
    "Released review marks for a project: each student's Mentor and Reviewer score, total, absence and every "
    "criterion mark, with how scores are rounded. Students get their own marks. Unreleased marks are never shown.",
    {"review_number": REVIEW, **PROJECT},
    roles=roles.NON_HOD_ROLES,
)
def results(ctx, review_number=None, project_id=None, batch=None, section=None):
    from apps.results import services as res
    from apps.results.views import reviews_batch, view_rules

    p = _project(ctx, project_id, batch, section)
    member, include_mentor = view_rules(ctx.user, p)
    released = list(res.released_reviews(p.batch.offering))
    if review_number:
        released = [r for r in released if r.number == int(review_number)]
    out = {"project": _project_line(p), "reviews": []}
    for review in released:
        data = res.batch_results(review, p.batch, member, include_mentor and not reviews_batch(ctx.user, review, p))
        evaluations = data["evaluations"]
        places = {0: "a whole number", 1: "1 decimal place"}.get(review.score_decimals, "2 decimal places")
        students = []
        for row in data["rows"]:
            m = row["member"]
            students.append(
                {
                    "roll_number": m.enrollment.student.roll_number,
                    "name": m.enrollment.student.user.full_name,
                    "scores": {
                        ("Mentor" if kind == "MENTOR" else "Reviewer"): {
                            "score": _num(s.scaled),
                            "out_of": _num(evaluations[kind].scale_max),
                            "rubric_total": _num(s.total),
                            "rubric_total_out_of": _num(s.total_max),
                            "absent": s.absent,
                            "working": _working(evaluations[kind], s),
                        }
                        for kind, s in row["scores"].items()
                    },
                    "total": _num(row["total"]),
                    "criteria": [
                        {
                            "rubric_section": _rubric_label(line["section"]),
                            "criterion": line["criterion"].name,
                            "out_of": line["criterion"].max_marks,
                            **{("Mentor" if k == "MENTOR" else "Reviewer"): line["values"].get(k) for k in evaluations},
                        }
                        for line in row["criteria"]
                    ],
                }
            )
        out["reviews"].append(
            {
                "review": review.name,
                "out_of": _num(review.total_marks if include_mentor else review.reviewer_score_max),
                "how_scored": _how_scored(evaluations, places),
                "absent_rule": "A student marked absent gets no Individual-section marks; the Group part still counts.",
                "students": students,
                "link": _link("projects:detail", p.pk, query="tab=results"),
            }
        )
    not_released = p.batch.offering.semester.reviews.exclude(
        pk__in=[r.pk for r in res.released_reviews(p.batch.offering)]
    )
    out["not_released"] = [r.name for r in not_released.order_by("number")]
    return out


def _rubric_label(section):
    """'M1 (Individual)': rubric sections share codes like M1 with milestones, so say which."""
    return f"{section.code} ({section.get_kind_display()})"


def _working(evaluation, score):
    """The exact arithmetic, e.g. 'M1 22/30 × 40% + M2 30/30 × 60% = 26.8 of 30 → 26.8 ÷ 30 × 6 = 5.36 → 5'."""
    parts = []
    for section in evaluation.rubric.sections.all():
        if score.absent and section.kind == "INDIVIDUAL":
            parts.append(f"{_rubric_label(section)} not marked (absent)")
            continue
        got = score.by_section.get(section.code, 0)
        parts.append(f"{_rubric_label(section)} {_num(got)}/{_num(section.max_marks)} × {_num(section.weight_pct)}%")
    total_max = evaluation.rubric.total_max
    exact = score.total / total_max * evaluation.scale_max if total_max else 0
    return (
        f"{' + '.join(parts)} = {_num(score.total)} of {_num(total_max)} → {_num(score.total)} ÷ {_num(total_max)} × "
        f"{_num(evaluation.scale_max)} = {round(float(exact), 2)} → rounded to {_num(score.scaled)}"
    )


def _how_scored(evaluations, places):
    lines = []
    for kind, ev in evaluations.items():
        who = "Mentor" if kind == "MENTOR" else "Reviewer"
        weights = " + ".join(f"{s.code} × {_num(s.weight_pct)}%" for s in ev.rubric.sections.all())
        lines.append(
            f"{who}: rubric total = {weights} (out of {_num(ev.rubric.total_max)}); "
            f"score = rubric total ÷ {_num(ev.rubric.total_max)} × {_num(ev.scale_max)}, rounded half-up to {places}."
        )
    return lines


@tool(
    "ranking",
    "A student's or Batch's rank and score in the running semester (final or for one review), with the parts "
    "that make up the score. Only Sections with released results take part.",
    {
        "roll_number": {
            "type": "string",
            "description": "Student Roll Number; students may leave it out for themselves.",
        },
        "batch": PROJECT["batch"],
        "section": PROJECT["section"],
        "review_number": {"type": "integer", "description": "Leave out for the final ranking."},
    },
    roles=roles.NON_HOD_ROLES,
)
def ranking(ctx, roll_number="", batch=None, section="", review_number=None):
    from apps.rankings import services as rankings

    semester = _semester()
    require(ctx.user, "ranking.view")
    stage = str(int(review_number)) if review_number else "final"
    result = rankings.compute(semester, stage)
    if not roll_number and batch is None and ctx.user.has_role(roles.STUDENT):
        roll_number = getattr(getattr(ctx.user, "student", None), "roll_number", "")
    if roll_number:
        rows = [r for r in result.students if r.student.roll_number.lower() == roll_number.strip().lower()]
        of = len(result.students)
    elif batch is not None:
        rows = [
            r
            for r in result.batches
            if r.batch.number == int(batch) and (not section or _section_matches(r.batch.offering, section))
        ]
        of = len(result.batches)
    else:
        raise ToolError("Say which student (Roll Number) or which Batch.")
    if not rows:
        return {
            "ranked": False,
            "reason": "Not in the ranking yet: rankings include only Sections whose results are released.",
        }
    if len(rows) > 1:
        raise ToolError("Several Batches match; give the Section too.")
    r = rows[0]
    out = {
        "ranked": True,
        "stage": "Final" if stage == "final" else f"Review {stage}",
        "who": f"{r.student.roll_number} {r.student.user.full_name}"
        if r.student
        else f"Batch {r.batch.number} of {r.batch.offering}",
        "rank": r.rank,
        "out_of": of,
        "score": _num(r.score),
        "review_scores": {f"Review {n}": _num(v) for n, v in r.review_scores.items()},
        "trl": r.trl,
        "milestones": r.milestones,
        "milestone_trl_issue_open": r.challenged,
        "ties": "Equal scores share a rank; ties are broken by Individual-section marks (students) or Group-section "
        "marks (Batches), then the rank is shared (1, 1, 2 …).",
        "link": _link("rankings:index", query=f"semester={semester.pk}"),
    }
    if can(ctx.user, "ranking.formula") and hasattr(semester, "ranking"):  # Head and Admin only (BR-245)
        out["formula"] = rankings.formula_text(semester)
        if r.review_pct is not None:
            out["parts_percent"] = {
                "reviews": _num(r.review_pct),
                "trl": _num(r.trl_pct),
                "milestones": _num(r.milestone_pct),
            }
    if r.challenged:
        out["note"] = "While a Milestone/TRL issue is open, TRL and milestones count 0 (BR-208)."
    return out


@tool(
    "explain_rule",
    "Look up the college's project rules, agreed decisions and procedures (business rules BR-n, decisions D-n, "
    "use cases UC-n). Use for 'can I…', 'why…', 'what happens if…', 'how is … calculated'. Quote the rule ids. "
    "Search with plain key words from the rules, e.g. 'batch lock review', 'absent student', 'late final submission'.",
    {"query": {"type": "string", "description": "Key words or a rule id such as BR-70 or D-06."}},
    required=("query",),
)
def explain_rule(ctx, query):
    from . import rules

    found = rules.search(query, may_see_formula=can(ctx.user, "ranking.formula"))
    if not found:
        return {"found": 0, "note": "No rule matches. Try other key words."}
    return {
        "found": len(found),
        "note": "Decisions (D-n) take precedence over earlier rules where they differ.",
        "passages": [
            {"id": p.id, "title": p.title, "kind": p.kind, "chapter": p.chapter, "text": p.text[:1500]} for p in found
        ],
    }
