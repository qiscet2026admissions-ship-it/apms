from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods


@login_required
@require_http_methods(["GET", "POST"])
def updates(request):
    """Fetch updates; acknowledge display separately, after the modal actually opens."""
    from . import roles
    from .permissions import require
    from .updates import SEEN_KEY, feed

    require(request.user, "updates.view")
    role = roles.current_role(request)
    if not request.user.is_active or request.user.must_change_password or role is None:
        return JsonResponse({"error": "Updates are not available."}, status=403)
    seen = request.session.get(SEEN_KEY, [])
    if request.method == "POST":
        shown_role = request.POST.get("role", role)
        if shown_role not in request.user.role_codes():
            return JsonResponse({"error": "This role is not available."}, status=403)
        request.session[SEEN_KEY] = list(dict.fromkeys([*seen, shown_role]))
        return JsonResponse({"ok": True})
    data = feed(request.user, role)
    data["auto_show"] = role not in seen and role not in roles.MANUAL_UPDATES
    response = JsonResponse(data)
    response["Cache-Control"] = "no-store, private"
    return response


def healthz(request):
    """Liveness/readiness probe for the reverse proxy and monitoring."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        db = "ok"
    except Exception:  # noqa: BLE001 - report any DB failure as unhealthy
        db = "error"
    status = 200 if db == "ok" else 503
    return JsonResponse({"status": "ok" if status == 200 else "error", "database": db}, status=status)


@login_required
def not_built(request):
    """Placeholder for menu entries whose module is built in a later step."""
    return render(request, "core/not_built.html", {"page": request.GET.get("page", "This page")[:80]})


@login_required
def backups(request):
    """Admin creates and downloads full backups (BR-307, Permission Matrix §31)."""
    import re

    from django.contrib import messages
    from django.http import FileResponse, Http404
    from django.shortcuts import redirect

    from apps.audit.services import record

    from . import backup, lockdown
    from .navigation import safe_next
    from .permissions import require

    require(request.user, "backup.manage")
    name = request.GET.get("download")
    if name:
        if not re.fullmatch(r"apms-backup-\d{8}-\d{6}\.tar\.gz", name):
            raise Http404
        path = backup.backup_root() / name
        if not path.is_file():
            raise Http404
        record(request.user, "backup.download", ("backup", None), new={"file": name})
        return FileResponse(open(path, "rb"), as_attachment=True, filename=name)
    if request.method == "POST":
        try:
            archive = backup.create_backup(created_by=request.user.login_id)
        except Exception as exc:  # noqa: BLE001 - show any dump/archive failure to the Admin
            messages.error(request, f"Backup failed: {exc}")
        else:
            record(request.user, "backup.create", ("backup", None), new={"file": archive.name})
            messages.success(request, f"Backup {archive.name} created.")
        return redirect(safe_next(request) or "core:backups")
    import datetime

    items = []
    for p in backup.list_backups():
        stat = p.stat()
        when = datetime.datetime.fromtimestamp(stat.st_mtime, tz=datetime.UTC)
        items.append({"name": p.name, "size": stat.st_size, "when": when})
    return render(request, "core/backups.html", {"items": items, "locked": lockdown.is_locked()})


@login_required
@require_http_methods(["GET", "POST"])
def restore_backup(request, name):
    """Admin replaces all live data with a backup, after typing its name and their password (BR-309)."""
    import datetime

    from django.contrib import messages
    from django.http import Http404
    from django.shortcuts import redirect

    from . import backup, lockdown, restore
    from .permissions import require

    require(request.user, "backup.restore")
    if lockdown.is_locked():
        messages.error(request, restore.LOCKED)
        return redirect("core:backups")
    if not restore.valid_name(name):
        raise Http404
    try:
        manifest = restore.read_manifest(backup.backup_root() / name)
    except restore.RestoreError as exc:
        messages.error(request, str(exc))
        return redirect("core:backups")
    created_at = datetime.datetime.fromisoformat(manifest["created_at"])
    short_name = name.removesuffix(".tar.gz")
    typed = request.POST.get("name", "").strip()
    error = ""
    if request.method == "POST":
        if typed.removesuffix(".tar.gz") != short_name:
            error = "The backup name does not match."
        elif not request.user.check_password(request.POST.get("password", "")):
            error = "The password is not correct."
        else:
            try:
                safety = restore.restore_backup(name, request.user.login_id)
            except restore.RestoreError as exc:
                error = f"Restore failed. {exc}"
            else:
                request.session.flush()  # its row went with the old data; saving it again would fail
                request.user = AnonymousUser()
                return render(request, "core/restored.html", {"created_at": created_at, "safety": safety.name})
    now = backup.current_counts()
    labels = {
        "accounts.User": "Users",
        "academics.Student": "Students",
        "academics.Faculty": "Faculty",
        "batches.Batch": "Batches",
        "projects.Project": "Projects",
        "evaluations.Evaluation": "Evaluations",
        "files.FileRecord": "Uploaded files",
    }
    context = {
        "created_at": created_at,
        "short_name": short_name,
        "typed": typed,
        "error": error,
        "counts": [(label, manifest["counts"].get(key, "–"), now[key]) for key, label in labels.items()],
    }
    return render(request, "core/restore.html", context)
