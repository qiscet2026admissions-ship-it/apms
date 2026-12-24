"""Shared preview token and reason check for Admin corrections."""

import hashlib
import json

from django.contrib import messages
from django.shortcuts import redirect, render

from apps.core.permissions import ActionNotAllowed


def clean_reason(reason):
    reason = (reason or "").strip()
    if not reason or len(reason) > 300:
        raise ActionNotAllowed("Enter a reason of up to 300 characters.")
    return reason


def token_for(payload):
    raw = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def serve(
    request, *, title, pretitle, back, fields, build, commit, success, page_class="", current=(), batch=None, done=""
):
    """GET shows the form. POST previews. Apply writes only when the preview still matches.

    `current` is [(label, value)] shown above the fields; `batch` names the Batch being corrected.
    `back` is where Cancel goes, and a saved correction too unless `done` names another page.
    """
    error = ""
    preview = None
    if request.method == "POST":
        try:
            built = build(request.POST)
            if request.POST.get("step") == "apply":
                if request.POST.get("token") != built["token"]:
                    error = "This record changed. Review the updated correction."
                    preview = built
                else:
                    commit(built)
                    messages.success(request, success(built))
                    return redirect(done or back)
            else:
                preview = built
        except ActionNotAllowed as exc:
            error = exc.reason
    return render(
        request,
        "corrections/form.html",
        {
            "title": title,
            "pretitle": pretitle,
            "back": back,
            "fields": fields(),
            "error": error,
            "preview": preview,
            "reason": request.POST.get("reason", "") if request.method == "POST" else "",
            "page_class": page_class,
            "current": current,
            "batch": batch,
        },
    )
