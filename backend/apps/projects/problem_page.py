"""What the Problem tab shows: who is looking, where the definition stands and which document comes first.

Members write the shared draft (or read the version with the Mentor, or the approved brief). The Mentor reads the
approved brief, or reviews a waiting version against the approved or last returned text. Everyone else reads the
approved brief. Writing hints and form fields appear only while someone writes.
"""

import uuid

from django.utils import timezone

from apps.core import roles
from apps.core.permissions import can

from . import problem
from .models import ProblemDraftConflict, ProblemVersion
from .policies import is_assigned_mentor, is_member

S, K, D = problem.S, problem.K, problem.D
ORDER, LABELS, SHORT, REQUIRED = problem.ORDER, problem.LABELS, problem.SHORT, problem.REQUIRED


def _when(moment):
    if moment is None:
        return ""
    local = timezone.localtime(moment)
    today = timezone.localdate()
    if local.date() == today:
        return f"today, {local:%H:%M}"
    return f"{local:%d %b}, {local:%H:%M}" if local.year == today.year else f"{local:%d %b %Y}"


def _name(user, viewer=None):
    if user is None:
        return ""
    return "you" if viewer is not None and user.pk == viewer.pk else user.full_name


def _sections_label(keys):
    return problem.join_words([SHORT[key].lower() for key in ORDER if key in keys]) if keys else ""


def _read_rows(doc, header_title=""):
    """The finished brief: filled sections only. The title is the page heading, so it is not repeated here."""
    rows = []
    for key in ORDER:
        text = (doc or {}).get(key) or ""
        if not text or (key == "title" and text == header_title):
            continue
        rows.append({"key": key, "label": LABELS[key], "html": problem.section_html(key, text)})
    return rows


def brief(project):
    """The approved definition for the Overview tab: filled sections only, the abstract last."""
    return [
        {"key": key, "label": LABELS[key], "html": problem.section_html(key, getattr(project, key))}
        for key in ("description", "objectives", "scope", "abstract")
        if getattr(project, key)
    ]


def _edit_sections(draft, values, viewer, current):
    """Each section as a writer sees it: the text, who last saved it, the hint and any competing text. Before
    anyone writes, the draft is the approved text (which is how the first save creates it)."""
    saved = {s.key: s for s in draft.sections.select_related("contributor")} if draft else {}
    conflicts = {}
    if draft is not None:
        for conflict in ProblemDraftConflict.objects.filter(section__draft=draft).select_related(
            "contributor", "section"
        ):
            conflicts.setdefault(conflict.section.key, []).append(
                {
                    "pk": conflict.pk,
                    "mine": conflict.contributor_id == viewer.pk,
                    "who": _name(conflict.contributor),
                    "at": _when(conflict.contributed_at),
                    "html": problem.section_html(conflict.section.key, conflict.text),
                }
            )
    sections = []
    for key in ORDER:
        row = saved.get(key)
        stored = row.text if row else current.get(key, "")
        text = values.get(key, stored) if values is not None else stored
        hint, example = problem.GUIDE[key]
        sections.append(
            {
                "key": key,
                "label": LABELS[key],
                "short": SHORT[key],
                "required": key in REQUIRED,
                "text": text,
                "unsaved": problem.clean(key, text) != stored,
                "sum": problem.text_sum(key, stored),
                "revision": row.revision if row else 0,
                "by": _name(row.contributor, viewer) if row and row.contributor_id else "",
                "at": _when(row.contributed_at) if row else "",
                "hint": hint,
                "example": example,
                "open": key in REQUIRED or bool(text) or key in conflicts,
                "conflicts": conflicts.get(key, []),
                "limit": problem.LIMITS.get(key, problem.TEXT_LIMIT),
            }
        )
    return sections


def _official_when(project):
    """When the approved text last changed, and who changed it."""
    latest = (
        project.problem_versions.filter(kind__in=(K.APPROVE, K.DEFINE))
        .select_related("actor")
        .order_by("-updated_at", "-id")
        .first()
    )
    return latest


def history(project, *, member=False, viewer=None):
    """Every version and decision, newest first. The Batch's own edits and restores are for its members."""
    rows = project.problem_versions.select_related("actor", "submission", "restored_from").order_by(
        "-updated_at", "-id"
    )
    if not member:
        rows = rows.exclude(kind__in=ProblemVersion.DRAFT_KINDS)
    entries = []
    for version in rows[:60]:
        number = f"V{version.submission.number}" if version.submission_id else ""
        title = {
            K.EDIT: "Edited",
            K.RESTORE: "Restored an earlier version",
            K.SUBMIT: f"Sent {number} to the Mentor",
            K.WITHDRAW: f"Withdrew {number}",
            K.RETURN: f"Returned {number} for revision",
            K.APPROVE: f"Approved {number}".strip(),
            K.DEFINE: "Mentor edited the approved definition",
        }[version.kind]
        detail = []
        if version.kind in (K.EDIT, K.RESTORE, K.DEFINE, K.SUBMIT) and version.sections:
            detail.append(", ".join(SHORT[key] for key in ORDER if key in version.sections))
        if version.mentor_sections:
            detail.append(f"edited {_sections_label(version.mentor_sections)} before approving")
        if version.kind == K.RESTORE and version.restored_from_id:
            detail.append(f"from {_when(version.restored_from.updated_at)}")
        entries.append(
            {
                "pk": version.pk,
                "kind": version.kind,
                "title": title,
                "who": _name(version.actor, viewer),
                "at": _when(version.updated_at),
                "detail": "; ".join(detail),
                "feedback": version.submission.feedback if version.kind in (K.RETURN, K.APPROVE) else "",
                "text": version.text,
            }
        )
    return entries


def _version(project, raw, member):
    if not raw:
        return None
    try:
        pk = int(raw)
    except (TypeError, ValueError):
        return None
    rows = project.problem_versions.select_related("actor", "submission")
    if not member:
        rows = rows.exclude(kind__in=ProblemVersion.DRAFT_KINDS)
    return rows.filter(pk=pk).first()


def _comparisons(project, waiting, current, complete):
    """What a waiting version can be compared with: the approved text first, then the text last returned."""
    options = []
    if complete:
        when = _official_when(project)
        options.append(
            {"key": "approved", "label": "Approved", "when": _when(when.updated_at) if when else "", "text": current}
        )
    returned = (
        project.problem_submissions.filter(state=S.RETURNED, number__lt=waiting.number).order_by("-number").first()
    )
    if returned is not None:
        options.append(
            {
                "key": "returned",
                "label": f"Returned V{returned.number}",
                "when": _when(returned.closed_at),
                "text": returned.text,
            }
        )
    return options


def _review_rows(waiting, against, layout, values=None, picks=None, *, every=False):
    """Each section of a waiting version, marked against the chosen comparison. `every` keeps empty sections, so
    the Mentor can write one while editing."""
    proposed, _ = problem.chosen_text(waiting, picks)
    choices = waiting.choices or {}
    rows = []
    for key in ORDER:
        new = (values or {}).get(key, proposed[key]) if key not in choices else ""
        old = (against or {}).get(key, "") if against is not None else None
        if not new and not old and key not in choices and not every:
            continue
        changed = key in choices or (old is not None and new != old)
        row = {
            "key": key,
            "label": LABELS[key],
            "short": SHORT[key],
            "changed": changed,
            "text": new,
            "required": key in REQUIRED,
            "limit": problem.LIMITS.get(key, problem.TEXT_LIMIT),
        }
        if key in choices:
            row["choices"] = [
                {
                    "index": index,
                    "html": problem.section_html(key, option["text"]),
                    "at": option.get("at", ""),
                    "checked": str((picks or {}).get(key, "")) == str(index),
                }
                for index, option in enumerate(choices[key])
            ]
        elif not changed or old is None:
            row["html"] = problem.section_html(key, new)
        elif layout == "side":
            row["left"], row["right"] = problem.diff_sides(old, new)
        else:
            row["html"] = problem.diff_html(old, new)
        rows.append(row)
    return rows


def _confirm_rows(waiting, final, rewritten, picks):
    proposed, _ = problem.chosen_text(waiting, picks)
    rows = []
    for key in ORDER:
        if not final.get(key):
            continue
        rows.append(
            {
                "key": key,
                "label": LABELS[key],
                "changed": key in rewritten,
                "html": problem.diff_html(proposed[key], final[key])
                if key in rewritten
                else problem.section_html(key, final[key]),
            }
        )
    return rows


def _approved_meta(project, viewer):
    latest = _official_when(project)
    if latest is None:
        return ""
    verb = "Approved" if latest.kind == K.APPROVE else "Edited"
    return f"{verb} by {_name(latest.actor, viewer)} · {_when(latest.updated_at)}"


def _status(stage, waiting, latest, project, viewer, member, complete, draft, reader=False):
    """The pill and one line of facts at the top of the tab. Members see their draft's state; everyone else sees
    the approved definition's, with the Batch's revision named beside it."""
    if stage == "awaiting" and reader and complete:  # they read the approved text, not the version under review
        return {
            "label": "Approved",
            "tone": "tone-ok",
            "meta": _approved_meta(project, viewer),
            "extra": f"V{waiting.number} awaiting review",
        }
    if stage == "awaiting":
        sent = f"Sent by {_name(waiting.submitted_by, viewer)} · {_when(waiting.submitted_at)}"
        return {"label": "Awaiting review", "tone": "tone-wait", "meta": f"V{waiting.number} · {sent}"}
    if stage == "returned":
        meta = f"V{latest.number} returned by {_name(latest.closed_by, viewer)} · {_when(latest.closed_at)}"
        return {"label": "Returned for revision", "tone": "tone-bad", "meta": meta}
    if stage in ("draft", "revising"):
        if latest is not None and latest.state == S.WITHDRAWN:
            meta = f"V{latest.number} withdrawn by {_name(latest.closed_by, viewer)} · {_when(latest.closed_at)}"
        elif draft is not None and draft.revision and problem.has_text(problem.draft_text(draft)):
            meta = f"Last saved {_when(draft.updated_at)}"
        else:
            meta = ""
        if member:
            return {
                "label": "Revision in progress" if stage == "revising" else "Draft",
                "tone": "tone-role",
                "meta": meta,
            }
        if complete:
            return {
                "label": "Approved",
                "tone": "tone-ok",
                "meta": _approved_meta(project, viewer),
                "extra": "Revision in progress",
            }
        return {"label": "Draft in progress" if meta else "Not defined yet", "tone": "tone-quiet", "meta": meta}
    if stage == "approved":
        return {"label": "Approved", "tone": "tone-ok", "meta": _approved_meta(project, viewer)}
    return {"label": "Not defined yet", "tone": "tone-quiet", "meta": ""}


def standing(project):
    """Where the definition stands: its stage, the approved text and the records behind it."""
    current = problem.official(project)
    has_official = problem.has_text(current)
    complete = has_official and not problem.missing(current)  # a title alone is not a brief to revise
    draft = problem.draft_of(project)
    waiting = problem.awaiting(project)
    latest = project.problem_submissions.select_related("submitted_by", "closed_by").order_by("-number").first()
    if waiting is not None:
        stage = "awaiting"
    elif (draft is not None and draft.state != D.CLOSED) or not complete:
        returned = latest is not None and latest.state == S.RETURNED
        stage = "returned" if returned else "revising" if complete else "draft"
    else:
        stage = "approved" if has_official else "draft"
    return {
        "stage": stage,
        "current": current,
        "has_official": has_official,
        "complete": complete,
        "draft": draft,
        "waiting": waiting,
        "latest": latest,
    }


def context(request, project, *, bound=None):
    """Everything the Problem tab needs, as `pd`. `bound` re-shows posted text after a refusal or before approval."""
    user, params, bound = request.user, request.GET, bound or {}
    member = is_member(user, project)
    staff = not member and (is_assigned_mentor(user, project) or user.has_role(roles.ADMIN))
    may = {
        "edit": member and can(user, "project.propose", project),
        "submit": member and can(user, "project.submit_proposal", project),
        "withdraw": member and can(user, "project.withdraw_proposal", project),
        "review": can(user, "project.review_proposal", project),
        "define": can(user, "project.define", project),
    }
    now = standing(project)
    stage, current, has_official, complete = now["stage"], now["current"], now["has_official"], now["complete"]
    draft, waiting, latest = now["draft"], now["waiting"], now["latest"]

    leader = project.batch.leader
    header_title = project.title or ""
    pd = {
        "stage": stage,
        "may": may,
        "member": member,
        "staff": staff,
        "has_official": has_official,
        "status": _status(
            stage, waiting, latest, project, user, member, complete, draft, reader=not member and not staff
        ),
        "callouts": [],
        "leader": leader,
        "is_leader": leader is not None and leader.user_id == user.pk,
        "waiting": waiting,
        "request_key": uuid.uuid4().hex,
        "close_key": uuid.uuid4().hex,
        "basis_fingerprint": problem.fingerprint(current),
        "history": history(project, member=member, viewer=user),
        "earlier": list(
            project.definition_changes.exclude(decision="PENDING").select_related("proposed_by", "reviewed_by")[:30]
        ),
        "history_open": params.get("history") == "1",
        "links": [],
    }

    version = _version(project, params.get("version"), member)
    view = params.get("view", "")
    editing_draft = stage in ("draft", "revising", "returned")
    if version is not None:
        mode = "version"
    elif member:
        if view == "approved" and has_official:
            mode = "approved"
        elif waiting is not None:
            mode = "submitted"
        elif editing_draft and may["edit"]:
            mode = "preview" if view == "preview" else "edit"
        else:
            mode = "official"
    elif staff and waiting is not None:
        mode = "review"
    elif staff and may["define"] and (params.get("edit") == "1" or bound.get("kind") == "define"):
        mode = "define"
    else:
        mode = "official"
    pd["mode"] = mode

    # -- the document
    if mode == "version":
        pd["version"] = version
        pd["version_title"] = next((h["title"] for h in pd["history"] if h["pk"] == version.pk), "")
        pd["version_who"] = _name(version.actor, user)
        pd["version_at"] = _when(version.updated_at)
        pd["rows"] = _read_rows(version.text)
        pd["may_restore"] = member and may["edit"] and editing_draft
        pd["draft_revision"] = draft.revision if draft else 0
    elif mode == "approved":
        pd["rows"] = _read_rows(current)
    elif mode == "submitted":
        pd["rows"] = _read_rows(problem.sent_text(waiting), header_title)
    elif mode == "preview":
        pd["rows"] = _read_rows(problem.draft_text(draft) if draft else current)
    elif mode == "edit":
        values = bound.get("values") if bound.get("kind") == "edit" else None
        sections = _edit_sections(draft, values, user, current)
        text = {s["key"]: s["text"] for s in sections}
        gaps = problem.missing(text)
        pd.update(
            sections=sections,
            draft_revision=draft.revision if draft else 0,
            missing=[{"key": key, "label": SHORT[key]} for key in gaps],
            done=len(REQUIRED) - len(gaps),
            total=len(REQUIRED),
            submit_label="Resubmit" if stage == "returned" else "Send revision" if complete else "Send to Mentor",
            may_cancel=stage == "revising" and not problem.changed_sections(current, text) and draft is not None,
        )
        changes = problem.mentor_changes(project, draft)
        if changes:
            pd["basis_changes"] = [
                {
                    "key": key,
                    "label": LABELS[key],
                    "short": SHORT[key],
                    "html": problem.diff_html((draft.basis or {}).get(key, ""), current[key]),
                }
                for key in changes
            ]
            who = _official_when(project)
            pd["basis_who"] = _name(who.actor) if who else "Your Mentor"
    elif mode == "review":
        layout = "side" if params.get("layout") == "side" else "inline"
        options = _comparisons(project, waiting, current, complete)  # a title alone is no baseline
        chosen = next((o for o in options if o["key"] == params.get("against")), options[0] if options else None)
        picks = bound.get("picks") or {}
        editing = may["review"] and (bound.get("kind") == "review_edit" or (params.get("edit") == "1" and not bound))
        values = bound.get("values") if bound.get("kind") in ("review_edit", "confirm") else None
        pd.update(
            layout=layout,
            comparisons=options,
            against=chosen,
            editing=editing,
            picks=picks,
            feedback=bound.get("feedback", ""),
            rows=_review_rows(waiting, chosen["text"] if chosen else None, layout, values, picks, every=editing),
            first=chosen is None,
        )
        pd["changed"] = [row for row in pd["rows"] if row["changed"]] if chosen else []
        if bound.get("kind") == "confirm":
            pd.update(
                confirm=True,
                final=bound["final"],
                rewritten=bound["rewritten"],
                rewritten_label=_sections_label(bound["rewritten"]),
                confirm_rows=_confirm_rows(waiting, bound["final"], bound["rewritten"], picks),
            )
    elif mode == "define":
        values = bound.get("values") if bound.get("kind") == "define" else current
        pd["sections"] = [
            {
                "key": key,
                "label": LABELS[key],
                "short": SHORT[key],
                "required": key in REQUIRED,
                "text": values.get(key, ""),
                "limit": problem.LIMITS.get(key, problem.TEXT_LIMIT),
                "open": True,
            }
            for key in ORDER
        ]
    else:  # the approved brief
        pd["rows"] = _read_rows(current, header_title)

    # -- what needs saying first
    if bound.get("kind") == "edit" and mode != "edit":  # the draft closed meanwhile: keep the text to copy
        saved_text = problem.draft_text(draft) if draft else {}
        pd["unsaved"] = [
            {"key": key, "label": LABELS[key], "text": text}
            for key, text in bound["values"].items()
            if key in LABELS and problem.clean(key, text) and problem.clean(key, text) != saved_text.get(key, "")
        ]
    if stage == "returned" and (member or staff) and mode in ("edit", "preview", "official"):
        mine = latest.closed_by_id == user.pk
        source = "Your feedback" if mine else f"Mentor feedback · {_name(latest.closed_by)}"
        pd["callouts"].append(
            {
                "kind": "feedback",
                "tone": "tone-bad",
                "from": f"{source} · {_when(latest.closed_at)}",
                "text": latest.feedback,
            }
        )
    if leader is None and stage != "approved" and (member or staff) and mode not in ("version",):
        pd["no_leader"] = True

    # -- the outline beside the document
    outline = []
    if mode == "edit":
        outline = [
            {"key": s["key"], "label": s["short"], "done": bool(s["text"]), "required": s["required"]}
            for s in pd["sections"]
        ]
        pd["outline_head"] = f"{pd['done']} of {pd['total']} required"
    elif mode == "review" and not pd.get("confirm"):
        outline = [{"key": row["key"], "label": row["short"]} for row in (pd["changed"] or pd["rows"])]
        if pd["against"] is not None:
            n = len(pd["changed"])
            pd["outline_head"] = f"{n} section{'s' if n != 1 else ''} changed" if n else "No sections changed"
        else:
            pd["outline_head"] = "First version"
    elif pd.get("rows"):
        outline = [{"key": row["key"], "label": SHORT[row["key"]]} for row in pd["rows"]]
    pd["outline"] = outline
    links = []
    if member and mode in ("edit", "preview") and complete:
        links.append({"href": "?tab=problem&view=approved#pd-top", "label": "View approved"})
    if pd["history"] or pd["earlier"]:
        links.append({"href": "#pd-history", "label": "Version history", "opens": "pd-history"})
    links.append({"href": "#project-profile", "label": "Project profile", "opens": "project-profile"})
    pd["links"] = links
    return pd
