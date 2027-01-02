"""One project's page for the Chairman and the Principal: all APMS holds of it (BR-346)."""

from itertools import groupby
from urllib.parse import urlsplit

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.achievements.models import Achievement
from apps.batches.models import Batch
from apps.files.services import viewable
from apps.projects import (
    overview_documents,
    problem,
    problem_page,
    services,
    workspace,
    workspace_sections,
    workspace_todos,
)
from apps.projects.deliverable_models import MilestoneDecision
from apps.projects.models import Project, WorkspaceUpdate
from apps.projects.problem_models import ProblemSubmission
from apps.reports import leader_reports
from apps.results import services as results
from apps.reviews.models import ReviewSession, RubricSection
from apps.submissions.models import FinalSubmission

from . import chairman_projects as listed
from . import progress, viz

OPEN = 5  # Project Hours and messages that stand open; the others fold
LONG_ADDRESS = 40  # characters of a link that are still worth reading
EVALUATORS = (("MENTOR", "Mentor"), ("REVIEWER", "Reviewer"))
WAITING, RETURNED = overview_documents.WAITING[0], overview_documents.RETURNED[0]
# A notification names a tab of the other roles' project page: the part of this page that holds the same
PART_OF_TAB = {
    "problem": "ch-brief",
    "workspace": "ch-workspace",
    "trl": "ch-details",
    "milestones": "ch-milestones",
    "final": "ch-milestones",
    "reviews": "ch-reviews",
    "results": "ch-reviews",
    "progress": "ch-hours",
    "discussion": "ch-talk",
}


def projects():
    """What project_page() needs loaded."""
    return Project.objects.select_related(
        "domain",
        "batch__offering__semester__academic_year",
        "batch__offering__year",
        "batch__offering__section",
        "batch__mentor_assignment__faculty__user",
        "batch__venue",
    )


def project_page(user, project, params, now=None, pages=listed.CHAIRMANS):
    now = now or timezone.now()
    batch = project.batch
    branches = listed.branches_of(Batch.objects.filter(pk=batch.pk)).get(batch.pk, [])
    documents = {group["tag"]: group for group in overview_documents.groups(user, project)}
    return {
        "title": project.title or listed.UNTITLED,
        "branches": [{"name": b.name, "url": pages.listed_url(f"branch={b.pk}")} for b in branches],
        "place": f"{batch.offering.year} · {listed.place_of(batch)}",
        "section_url": pages.section_url(batch),
        "earlier_semester": project.semester.label if project.semester.is_closed else "",
        "ended": _ended(project, now),
        "achievements": _achievements(project),
        "pictures": _pictures(documents),
        "brief": _brief(project),
        "team": _team(project),
        "facts": _facts(user, project, now, pages),
        "milestones": _milestones(project, documents, now),
        "reviews": _reviews(project, documents, now),
        "workspace": _workspace(project),
        "hours": _hours(project, now),
        "posts": _posts(project),
        **_around(user, project, params, pages),
    }


def _ended(project, now):
    if project.is_completed:
        return f"Completed {viz.day(project.completed_at, now, year=False)}"
    return project.get_status_display() if project.is_closed else ""


def _achievements(project):
    """The verified ones, and the events outside the college with where they stand: those of the project's own tab."""
    team = set(project.batch.members.values_list("enrollment__student", flat=True))
    found = (
        project.achievements.filter(Q(status=Achievement.Status.VERIFIED) | Q(outside=True))
        .select_related("proof_file")
        .prefetch_related("students__user")
    )
    rows = []
    for a in found.order_by("-achieved_on", "-pk"):
        students = list(a.students.all())
        some = students and {s.pk for s in students} != team
        about = (a.organiser, a.venue, a.identifier, a.application_number, a.get_patent_office_display())
        rows.append(
            {
                "achievement": a,
                "what": a.get_status_display() if a.outside and not a.result else listed.earned_as(a),
                "verified": a.status == a.Status.VERIFIED,
                "about": ", ".join(filter(None, about)),
                "by": a.authors or a.inventors or (", ".join(s.user.full_name for s in students) if some else ""),
            }
        )
    return rows


def _pictures(documents):
    rows = [row for group in documents.values() for row in group["rows"] if row["file"]]
    return [r for r in rows if r["file"].mime_type.startswith("image/") and viewable(r["file"].mime_type)]


def _brief(project):
    """What the Batch wrote, in the app's own order. Until the Mentor has approved a first text, the one they have."""
    written, waiting = problem.official(project), None
    if not any(text for key, text in written.items() if key != "title"):
        waiting = project.problem_submissions.filter(state=ProblemSubmission.State.AWAITING).last()
        written = problem.sent_text(waiting) if waiting else written
    return {
        "state": WAITING if waiting else "",
        "parts": _parts(written, title=waiting is not None),
        "history": _versions(problem_page.history(project)),
    }


def _versions(entries):
    """Newest first, each with the sections that are not as in the version before it; "–" for one taken out."""
    old = {}
    for entry in reversed(entries):
        text = entry["text"]
        new = {key: text.get(key) or "–" for key in problem.ORDER if (text.get(key) or "") != (old.get(key) or "")}
        entry["parts"], old = _parts(new, title=True), text
    return entries


def _parts(text, *, title):
    keys = [key for key in problem.ORDER if text.get(key) and (title or key != "title")]
    return [{"label": problem.LABELS[key], "html": problem.section_html(key, text[key])} for key in keys]


def _team(project):
    batch = project.batch
    members = batch.members.select_related("enrollment__student__user", "enrollment__student__branch")
    students = sorted((m.enrollment.student for m in members), key=lambda s: (s.pk != batch.leader_id, s.roll_number))
    held = services.attendance_counts(project, students)
    mentor = batch.mentor_assignment.faculty
    everyone = [*(s.user for s in students), mentor.user]
    return {
        "students": [{"student": s, "leads": s.pk == batch.leader_id, "hours": held.get(s.pk)} for s in students],
        "mentor": mentor,
        "photos": any(s.photo_id for s in students),
        "branches": batch.offering.branch_id is None,
        "phones": any(user.phone for user in everyone),
        "emails": any(user.email for user in everyone),
        "hours": bool(held),
    }


def _facts(user, project, now, pages):
    """[(label, value, link, opens elsewhere)]: what is not known is left out."""
    field, level, room = project.domain, project.current_trl, project.batch.venue
    names = dict(project.semester.academic_year.trl_levels.values_list("level", "description"))
    readiness = (f"TRL {level}", names[level]) if names.get(level) else ("TRL", str(level))
    facts = [
        ("Field", field.name if field else "", pages.listed_url(f"field={field.pk}") if field else "", False),
        ("Project type", project.get_project_type_display(), "", False),
        ("Industry partner", project.industry_partner, "", False),
        ("Technologies", project.technologies, "", False),
        ("Keywords", project.keywords, "", False),
        (*readiness, "", False),
        ("TRL changed", viz.day(project.trl_updated_at, now) if project.trl_updated_at else "", "", False),
        ("Milestone/TRL", _issue(project), "", False),
        ("Batch room", room.name if room else "", "", False),
        ("Demo", _address(project.demo_url), project.demo_url, True),
        ("Repository", _address(project.repository_url), project.repository_url, True),
        ("For visitors", " · ".join(_remarks(user, project)), "", False),
    ]
    return [fact for fact in facts if fact[1]]


def _issue(project):
    """The last challenge of the Milestone and the TRL. As on the tabs, a finished project keeps it in its history."""
    issues = project.challenges.select_related("review", "final_milestone").order_by("-raised_at")
    issue = None if project.is_closed else issues.first()
    if issue is None:
        return ""
    said = [str(issue.review), issue.get_status_display()]
    if not issue.is_open:
        said += [issue.final_milestone.name if issue.final_milestone else "", f"TRL {issue.final_trl}"]
    return " · ".join(filter(None, said))


def _remarks(user, project):
    """The Head's, in the lists for visitors. As in Saved Projects, a list shared by name is read by its owner and by
    the people named."""
    entries = listed.for_visitors(project.semester).filter(project=project).exclude(remark="")
    named = Q(shortlist__owner=user) | Q(shortlist__people__user=user)
    return dict.fromkeys(entries.filter(named).values_list("remark", flat=True))


def _address(url):
    """ "github.com/team/app": a link as people read it, or its site when the rest is long."""
    parts = urlsplit(url)
    site = parts.netloc.removeprefix("www.")
    whole = (site + parts.path).rstrip("/")
    return whole if len(whole) <= LONG_ADDRESS else site


# ------------------------------------------------------------------ milestones


def _milestones(project, documents, now):
    """Every milestone with the day it was completed or is due, its documents and what was said about it; then the
    final submission. Nothing is due once the project or the semester has ended."""
    own = {m.definition_id: m for m in project.milestones.all()}
    decisions = {d.progress_id: d for d in MilestoneDecision.objects.filter(progress__project=project)}  # the last ones
    extended = services.project_extension_deadlines(project)
    ended = project.is_closed or project.semester.is_closed
    rows = []
    for definition, due in progress.milestone_dates(project.semester):
        mine, group = own.get(definition.pk), documents.get(f"M{definition.sequence_no}", {})
        done = mine is not None and mine.is_approved
        if done:
            when, mark = _past(mine.approved_at, mine.effective_deadline, mine.approved_late, now)
        else:
            when, mark = _due(None if ended else mine.effective_deadline if mine else due, now)
            when += " (extended)" if when and definition.pk in extended else ""
        state, reason = _standing(mine, group, decisions.get(mine.pk)) if mine else ("", "")
        notes = [("Mentor", reason), ("Batch", mine.student_note if mine else "")]
        rows.append(_step(definition.name, done, when, mark, state, group, notes))
    counted = {"done": sum(row["done"] for row in rows), "total": len(rows)}
    final = _final(project, documents.get("Final", {}), ended, now, {row["when"] for row in rows})
    return {"rows": [*rows, final] if final else rows, **counted}


def _step(name, done, when, mark, state, group, notes):
    return {
        "name": name,
        "done": done,
        "when": when,
        "mark": mark,
        "state": state,
        "returned": state == RETURNED,
        "documents": group.get("rows", []),
        "earlier": group.get("earlier", []),
        "notes": [note for note in notes if note[1]],
    }


def _past(moment, deadline, late, now):
    when = viz.day(moment, now, year=False)
    if not late:
        return when, ""
    return (f"{when}, due {viz.day(deadline, now, year=False)}" if deadline else when), "Late"


def _due(deadline, now):
    if deadline is None:
        return "", ""
    return f"due {viz.day(deadline, now, year=False)}", "Overdue" if deadline < now else ""


def _standing(mine, group, decision):
    """(where the milestone stands with the Mentor, their reason for it)."""
    kind = MilestoneDecision.Kind
    if mine.is_approved:
        excepted = decision and decision.kind == kind.EXCEPTION
        return (kind.EXCEPTION.label, decision.reason) if excepted else ("", "")
    if mine.submissions_suspended:
        return "Paused", ""
    if any(row["status"] == overview_documents.WAITING for row in group.get("rows", [])):
        return WAITING, ""
    if decision and decision.kind in (kind.RETURN, kind.REVOKE):
        return RETURNED, decision.reason
    return "", ""


def _final(project, group, ended, now, dates):
    """Its line, unless nothing is handed in and a milestone of the same day says that already."""
    deadline = project.semester.final_submission_deadline
    final = FinalSubmission.objects.filter(project=project).first() or FinalSubmission(project=project)
    if deadline is None and final.pk is None:
        return None
    done, returned = final.status == final.Status.APPROVED, final.status == final.Status.RETURNED
    if final.editable_by_students:
        when, mark = _due(None if ended else deadline, now)
    else:
        when, mark = _past(final.approved_at if done else final.submitted_at, deadline, final.is_late, now)
    if final.status == final.Status.DRAFT and when in dates:
        return None
    state = WAITING if final.awaiting_mentor else RETURNED if returned else ""
    notes = [("Mentor", final.mentor_comment if returned else ""), ("Mentor", final.closing_note)]
    return _step("Final submission", done, when, mark, state, group, notes)


# ------------------------------------------------------------------ reviews


def _reviews(project, documents, now):
    """The reviews published for the Section: when and where, the Reviewer, the documents and the released marks."""
    batch, offering = project.batch, project.batch.offering
    released = set(results.released_reviews(offering).values_list("pk", flat=True))
    reviewers = {a.review_id: a.reviewer.user for a in batch.reviewer_assignments.select_related("reviewer__user")}
    sessions = list(batch.review_sessions.select_related("venue"))
    rows = []
    for review in project.semester.reviews.filter(publications__offering=offering).order_by("number"):
        held = min((s for s in sessions if s.review_id == review.pk), key=_soonest, default=None)
        group = documents.get(f"R{review.number}", {})
        rows.append(
            {
                "id": review.pk,
                "name": review.name,
                "when": _held(held, now) if held else "",
                "venue": held.venue.name if held else "",
                "reviewer": reviewers.get(review.pk),
                "state": "" if review.pk in released else _awaited(held, now),
                "documents": group.get("rows", []),
                "earlier": group.get("earlier", []),
                "marks": _marks(review, batch) if review.pk in released else None,
            }
        )
    return rows


def _soonest(session):
    """A cancelled session counts only while no other is set."""
    return session.status == ReviewSession.Status.CANCELLED, session.date, session.start_time


def _held(session, now):
    day, year = session.date, "" if session.date.year == timezone.localtime(now).year else f" {session.date.year}"
    return f"{day.day} {day:%b}{year} {session.start_time:%H:%M}–{session.end_time:%H:%M}"


def _awaited(session, now):
    if session is None:
        return "Not scheduled"
    if session.status == ReviewSession.Status.CANCELLED:
        return "Session cancelled"
    return "Results pending" if session.date <= timezone.localdate(now) else ""


def _marks(review, batch):
    """The released marks: every student's total, the marks of the whole Batch, and each student's own by criterion."""
    found = results.batch_results(review, batch)
    kinds = [(kind, name) for kind, name in EVALUATORS if kind in found["evaluations"]]
    rows = [row for row in found["rows"] if row["scores"]]
    if not rows:
        return None
    lines = max(rows, key=lambda row: len(row["criteria"]))["criteria"]
    group = [line for line in lines if line["section"].kind == RubricSection.Kind.GROUP]
    own = [_criterion(line) for line in lines if line["section"].kind == RubricSection.Kind.INDIVIDUAL]
    return {
        "of": review.total_marks,
        "average": sum(row["total"] for row in rows) / len(rows),
        "evaluators": [{"name": name, "of": found["evaluations"][kind].scale_max} for kind, name in kinds],
        "students": [
            {
                "name": row["member"].enrollment.student.user.full_name,
                "scores": [row["scores"].get(kind) for kind, _ in kinds],
                "total": row["total"],
            }
            for row in rows
        ],
        "group": [
            {
                "name": line["criterion"].name,
                "of": line["criterion"].max_marks,
                "marks": [line["values"].get(kind) for kind, _ in kinds],
                "share": _share(line),
            }
            for line in group
        ],
        "own": [{"name": name, "of": most} for _, name, most in own],
        "sheet": [
            {
                "name": row["member"].enrollment.student.user.full_name,
                "marks": [(name, _own_marks(row, kind, own)) for kind, name in kinds],
            }
            for row in rows
        ]
        if own
        else [],
    }


def _criterion(line):
    return line["section"].code, line["criterion"].name, line["criterion"].max_marks


def _own_marks(row, kind, own):
    given = {_criterion(line): line["values"].get(kind) for line in row["criteria"]}
    return [given.get(criterion) for criterion in own]


def _share(line):
    """What the evaluators gave of what they could give, in percent."""
    given = [mark for mark in line["values"].values() if mark is not None]
    return viz.percent(sum(given), len(given) * line["criterion"].max_marks) if given else 0


# ------------------------------------------------------------------ the Workspace


def _workspace(project):
    """The to-dos, the Batch's work with its questions and the Mentor's replies, and each section with what the Batch
    has in it now and how it changed."""
    todos, changed, work = workspace_todos.listed(project), {}, []
    for entry in workspace.present(workspace.stream(project)):
        if entry.kind == WorkspaceUpdate.Kind.SAVE:
            changed.setdefault(entry.section_id, []).append(entry)
        else:
            work.append(entry)
    if not (todos or changed or work):
        return None
    sections = [section for section in workspace.sections(project) if section.pk in changed]
    boxes, files = workspace_sections.boxes(project, sections), workspace_sections.files(project, sections)
    return {
        "open": [todo for todo in todos if todo.is_open],
        "finished": [todo for todo in reversed(todos) if not todo.is_open],
        "latest": work[:OPEN],
        "earlier": work[OPEN:],
        "sections": [
            {
                "title": section.title,
                "boxes": [box for box in boxes[section.pk] if box["text"]],
                "files": files[section.pk],
                "changes": changed[section.pk],
            }
            for section in sections
        ],
    }


# ------------------------------------------------------------------ Project Hours and the discussion


def _hours(project, now):
    """Every Project Hour, the latest first, under the milestones and reviews it was about."""
    batch = project.batch
    logs = list(
        services.prepare_attendance(
            project.progress_logs.visible()
            .select_related("mentor__user")
            .prefetch_related("comments__author", "attendance__student__user", "milestones__definition", "reviews"),
            batch.leader_id,
        )
    )
    for log in logs:
        log.about = ", ".join(
            [*(m.definition.name for m in log.milestones.all()), *(r.name for r in log.reviews.all())]
        )
        log.led_by = "" if log.mentor_id == batch.mentor_assignment.faculty_id else log.mentor.user.full_name
        log.day, log.absent = viz.day(log.created_at, now, year=False), len(log.absent_names)
    optional = {
        "issues": any(log.issues_blockers for log in logs),
        "advice": any(log.next_action for log in logs),
        "attendance": any(log.has_attendance for log in logs),
    }
    unnamed = "No milestone" if any(log.about for log in logs) else ""
    return {
        "n": len(logs),
        "latest": _under_milestones(logs[:OPEN], unnamed),
        "earlier": _under_milestones(logs[OPEN:], unnamed),
        "columns": 3 + sum(optional.values()),
        **optional,
    }


def _under_milestones(logs, unnamed):
    groups = groupby(logs, key=lambda log: log.about)
    return {"n": len(logs), "groups": [{"about": about or unnamed, "logs": list(rows)} for about, rows in groups]}


def _posts(project):
    """The Batch's discussion with its Mentor, oldest first, as a talk is read."""
    posts = list(project.discussion.select_related("author"))
    return {"n": len(posts), "earlier": posts[:-OPEN], "latest": posts[-OPEN:]}


# ------------------------------------------------------------------ the projects around it


def _around(user, project, params, pages):
    """The projects before and after this one in the list it was opened from, and the way back to that list."""
    if params.get("list") == "visitors":
        rows = [(entry.project_id, entry.project.title) for entry in listed.to_show(project.semester)]
        query = "list=visitors"
        back = {"url": f"{reverse('dashboard:chairman')}#ch-show", "label": "Student projects"}
    elif params.get("list") == "section" and pages.section:
        beside = Project.objects.filter(batch__offering=project.batch.offering_id).order_by("batch__number")
        rows, query = list(beside.values_list("pk", "title")), "list=section"
        back = {"url": pages.section_url(project.batch), "label": listed.section_of(project.batch.offering)}
    elif grid := leader_reports.opened_from(user, params):
        rows = [(row.project, row.title) for row in grid.rows]
        query = grid.project_query()
        number = listed.page_number(max(_position(rows, project), 0) // leader_reports.ROWS + 1)
        back = {"url": grid.url(page=number), "label": "Reports"}
    else:
        choices = listed.Choices(project.semester, params, pages)
        rows, query = list(choices.projects().values_list("pk", "title")), choices.query()
        number = listed.page_number(_position(rows, project) // listed.ROWS + 1)
        back = {"url": choices.url(page=number), "label": "Projects"}
    at = _position(rows, project)
    if at < 0:  # its own list has changed, or the address was typed
        return {"previous": None, "next": None, "back": back}
    before, after = rows[max(at - 1, 0) : at], rows[at + 1 : at + 2]
    return {"previous": _neighbour(before, query, pages), "next": _neighbour(after, query, pages), "back": back}


def _neighbour(rows, query, pages):
    for pk, title in rows:
        name = title or f"{listed.UNTITLED} {listed.place_of(projects().get(pk=pk).batch)}"
        return {"title": name, "url": pages.project_url(pk, query)}
    return None


def _position(rows, project):
    return next((i for i, (pk, _) in enumerate(rows) if pk == project.pk), -1)
