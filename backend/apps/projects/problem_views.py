"""Problem tab requests: the shared draft's autosave, and the posted actions the project page hands over."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.permissions import ActionNotAllowed

from . import problem
from .models import Project

ACTIONS = {
    "save_problem",
    "preview_problem",
    "submit_problem",
    "withdraw_problem",
    "resolve_problem_conflict",
    "take_official",
    "restore_problem",
    "start_revision",
    "cancel_revision",
    "approve_problem",
    "return_problem",
    "edit_proposal",
    "stop_editing",
    "define",
}
# Pages opened before whole-document review still post these.
OLD_PROPOSALS = {"propose", "propose_problem"}
OLD_DECISIONS = {"approve_proposal", "reject_proposal", "approve_all_proposals", "reject_all_proposals"}
HANDLED = ACTIONS | OLD_PROPOSALS | OLD_DECISIONS


def _int(raw):
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _values(data, prefix=""):
    """The section text a form sent; sections it did not send are left as they are."""
    return {key: data.get(prefix + key, "") for key in problem.ORDER if prefix + key in data}


def _base(data):
    base = {}
    for key in problem.ORDER:
        revision = _int(data.get(f"rev-{key}"))
        if revision is not None:
            base[key] = revision
    return base


def _picks(data):
    return {key: data[f"pick-{key}"] for key in problem.ORDER if data.get(f"pick-{key}", "") != ""}


def _leader_line(project, user):
    leader = project.batch.leader
    if leader is None:
        return "Your Batch has no Leader yet, so ask your Mentor to choose one."
    if leader.user_id == user.pk:
        return "Check it and send it to your Mentor."
    return f"{leader.user.full_name}, your Batch Leader, sends it to the Mentor."


def _summary(result):
    draft = result["draft"]
    text = problem.draft_text(draft)
    gaps = problem.missing(text)
    revisions = {s.key: s.revision for s in draft.sections.all()}
    return {
        "ok": True,
        "draft_revision": draft.revision,
        "revisions": {key: revisions[key] for key in result["changed"]},
        "conflicts": result["conflicted"],
        "missing": [{"key": key, "label": problem.SHORT[key]} for key in gaps],
        "done": len(problem.REQUIRED) - len(gaps),
        "saved_at": timezone.localtime(draft.updated_at).strftime("%H:%M"),
    }


@login_required
@require_POST
def save(request, pk):
    """Autosave: the sections a member changed since the last save, with the revisions they started from."""
    project = get_object_or_404(Project.objects.select_related("batch__offering__semester"), pk=pk)
    known = _int(request.POST.get("draft_revision"))
    try:
        result = problem.save_draft(request.user, project, _values(request.POST), base=_base(request.POST))
    except ActionNotAllowed as exc:
        return JsonResponse({"ok": False, "error": exc.reason}, status=400)
    payload = _summary(result)
    # A teammate saved since this page last heard from the server: its own changes are in, but it must reload to
    # see theirs before the Leader can send the draft.
    payload["stale"] = known is not None and known != result["before"]
    return JsonResponse(payload)


def _save_posted(request, project, *, old_page=False):
    """Save the sections a draft form changed. The form posts every section: one still matching the text its page
    loaded (its sum) is left alone, so a page that missed a teammate's save does not send their section back as a
    competing text. Pages from before shared drafts send no revisions: their text counts as written against an
    empty draft, so it never overwrites a teammate's newer text, and text equal to the approved one is no change."""
    data = request.POST
    if old_page:
        if "field_name" in data:
            values = {data["field_name"]: data.get("proposed_value", "")} if data["field_name"] in problem.ORDER else {}
        else:
            values = _values(data)
        values = {key: text for key, text in values.items() if problem.clean(key, text) != getattr(project, key)}
        base = {key: 0 for key in values}
    else:
        values = {
            key: text for key, text in _values(data).items() if data.get(f"sum-{key}") != problem.text_sum(key, text)
        }
        base = _base(data)
    if not values:
        return None
    return problem.save_draft(request.user, project, values, base=base)


def _conflict_note(request, result):
    if result and result["conflicted"]:
        names = problem.join_words([problem.SHORT[key].lower() for key in problem.ORDER if key in result["conflicted"]])
        messages.warning(request, f"A teammate changed the {names} at the same time. Both texts are kept: choose one.")
        return f"#pd-{result['conflicted'][0]}-section"
    return ""


def handle(request, project, action):
    """Run one posted Problem tab action. Returns (query, bound): what to add to ?tab=problem when redirecting, or
    the posted text to show again on the tab instead of redirecting."""
    user, data = request.user, request.POST
    if action in OLD_DECISIONS:
        messages.error(request, "Proposals are now decided as one document. Check it below, then approve or return it.")
        return "", None

    if action in OLD_PROPOSALS or action in ("save_problem", "preview_problem", "submit_problem"):
        try:
            result = _save_posted(request, project, old_page=action in OLD_PROPOSALS)
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
            values = _values(data)
            return (None, {"kind": "edit", "values": values}) if values else ("", None)
        anchor = _conflict_note(request, result)
        if action in OLD_PROPOSALS:
            if not anchor:
                messages.success(request, f"Your text is in the shared draft. {_leader_line(project, user)}")
            return anchor, None
        if action == "save_problem":
            if not anchor:
                messages.success(request, "Draft saved.")
            return anchor, None
        if action == "preview_problem":
            return anchor or "&view=preview#pd-top", None
        expected = _int(data.get("draft_revision"))
        if result and result["changed"] and expected == result["before"]:
            expected = result["draft"].revision  # the Leader's own text, saved just now
        try:
            submission = problem.submit(
                user,
                project,
                expected_revision=expected,
                basis_seen=data.get("basis_seen", ""),
                request_key=data.get("request_key", ""),
            )
        except problem.MissingSections as exc:
            messages.error(request, exc.reason)
            return f"#pd-{exc.keys[0]}", None
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
            return anchor, None
        messages.success(request, f"V{submission.number} sent to your Mentor.")
        return "", None

    try:
        if action == "withdraw_problem":
            submission = problem.withdraw(user, project, data.get("submission"))
            messages.success(request, f"V{submission.number} withdrawn. Edit the draft, then send it again.")
        elif action == "resolve_problem_conflict":
            key = problem.resolve_conflict(user, project, data.get("conflict"), data.get("keep", "current"))
            messages.success(request, f"{problem.SHORT[key]} kept.")
            return f"#pd-{key}-section", None
        elif action == "take_official":
            key = data.get("section", "")
            problem.take_official(user, project, key)
            messages.success(request, f"The approved {problem.SHORT.get(key, 'text').lower()} is in the draft.")
            return f"#pd-{key}-section", None
        elif action == "restore_problem":
            changed = problem.restore(
                user, project, data.get("version"), expected_revision=_int(data.get("draft_revision"))
            )
            names = problem.join_words([problem.SHORT[key].lower() for key in problem.ORDER if key in changed])
            messages.success(request, f"Restored: the draft has the earlier {names}.")
        elif action == "start_revision":
            problem.start_revision(user, project)
        elif action == "cancel_revision":
            problem.cancel_revision(user, project)
        elif action in ("approve_problem", "return_problem", "edit_proposal", "stop_editing"):
            return _decide(request, project, action)
        elif action == "define":
            return _define(request, project)
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    return "", None


def _decide(request, project, action):
    data = request.POST
    editing = data.get("editing") == "1"
    confirmed = data.get("confirmed") == "1"
    edits = _values(data, "edit-") if editing or confirmed or action == "edit_proposal" else None
    picks = _picks(data)
    feedback = data.get("feedback", "")
    if action == "edit_proposal":  # open the editor, or go back to it from the final text, keeping what was typed
        return None, {"kind": "review_edit", "values": edits, "feedback": feedback, "picks": picks}
    if action == "stop_editing":
        return None, {"kind": "review", "feedback": feedback, "picks": picks}
    try:
        submission = problem.decide(
            request.user,
            project,
            data.get("submission"),
            "approve" if action == "approve_problem" else "return",
            feedback=feedback,
            edits=edits,
            picks=picks,
            confirmed=confirmed,
            close_key=data.get("close_key", ""),
        )
    except problem.NeedsConfirmation as exc:
        return None, {
            "kind": "confirm",
            "final": exc.final,
            "rewritten": exc.rewritten,
            "values": exc.final,
            "feedback": feedback,
            "picks": picks,
        }
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
        if problem.awaiting(project) is None:
            return "", None
        return None, {
            "kind": "review_edit" if editing else "review",
            "values": edits,
            "feedback": feedback,
            "picks": picks,
        }
    if submission.state == problem.S.APPROVED:
        messages.success(request, f"V{submission.number} approved.")
    else:
        messages.success(request, f"V{submission.number} returned to the Batch.")
    return "", None


def _define(request, project):
    values = _values(request.POST)
    after = {**problem.official(project), **{key: problem.clean(key, value) for key, value in values.items()}}
    gaps = problem.missing(after)
    if gaps:
        messages.error(request, problem.MissingSections(gaps, verb="save it").reason)
        return None, {"kind": "define", "values": values}
    try:
        changed = problem.define(request.user, project, values)
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
        return None, {"kind": "define", "values": values}
    messages.success(request, "Problem definition saved." if changed else "Nothing changed.")
    return "", None
