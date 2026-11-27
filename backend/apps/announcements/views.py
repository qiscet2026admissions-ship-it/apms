from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.academics.models import Branch
from apps.batches.models import SectionOffering
from apps.core.permissions import ActionNotAllowed, can, require
from apps.files.models import FileRecord

from . import services
from .models import Announcement, Target


def _offerings():
    return SectionOffering.objects.filter(
        semester__academic_year__status="ACTIVE", semester__status="ACTIVE"
    ).select_related("year", "branch", "section")


def _targets_from(post):
    """Checkbox values: ALL, MENTORS, REVIEWERS, BRANCH:<id>, SECTION:<id>."""
    out = []
    for value in post.getlist("target"):
        kind, _, ref = value.partition(":")
        if kind in (Target.Kind.ALL, Target.Kind.MENTORS, Target.Kind.REVIEWERS):
            out.append((kind, None, None))
        elif kind == Target.Kind.BRANCH:
            out.append((kind, get_object_or_404(Branch, pk=ref), None))
        elif kind == Target.Kind.SECTION:
            out.append((kind, None, get_object_or_404(SectionOffering, pk=ref)))
    return out


@login_required
def announcement_list(request):
    items = (
        services.with_read_flag(services.visible_to(request.user), request.user)
        .select_related("created_by")
        .prefetch_related("targets__branch", "targets__offering__year", "attachments")
    )
    return render(
        request, "announcements/list.html", {"items": items, "may_create": can(request.user, "announcement.create")}
    )


@login_required
def announcement_detail(request, pk):
    announcement = services.visible_to(request.user).filter(pk=pk).first()
    if announcement is None:
        raise Http404
    services.mark_read(announcement, request.user)  # BR-300
    return render(
        request,
        "announcements/detail.html",
        {"a": announcement, "may_edit": can(request.user, "announcement.edit", announcement)},
    )


@login_required
def announcement_form(request, pk=None):
    announcement = get_object_or_404(Announcement, pk=pk) if pk else None
    require(request.user, "announcement.edit" if announcement else "announcement.create", announcement)
    if request.method == "POST":
        try:
            announcement = services.save(
                request.user,
                announcement,
                title=request.POST.get("title", ""),
                message=request.POST.get("message", ""),
                targets=_targets_from(request.POST),
                new_files=request.FILES.getlist("files"),
                remove_files=FileRecord.objects.filter(pk__in=request.POST.getlist("remove")),
            )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        else:
            messages.success(request, "Announcement posted.")
            return redirect("announcements:detail", announcement.pk)
    chosen = set()
    if announcement:
        for t in announcement.targets.all():
            chosen.add(
                t.kind
                if t.kind not in (Target.Kind.BRANCH, Target.Kind.SECTION)
                else f"{t.kind}:{t.branch_id or t.offering_id}"
            )
    if request.method == "POST":
        chosen = set(request.POST.getlist("target"))
    elif not announcement:  # a link from the dashboard pre-ticks its audience (display only; saving is unchanged)
        chosen |= set(request.GET.getlist("target"))
    groups = [
        (
            "",
            [
                (k, label, k in chosen)
                for k, label in (("ALL", "Everyone"), ("MENTORS", "All Mentors"), ("REVIEWERS", "All Reviewers"))
            ],
        ),
        (
            "Branches (students and their Mentors)",
            [(f"BRANCH:{b.pk}", b.code, f"BRANCH:{b.pk}" in chosen) for b in Branch.objects.filter(active=True)],
        ),
    ]
    return render(
        request,
        "announcements/form.html",
        {
            "a": announcement,
            "groups": groups,
            "section_years": _section_groups(chosen),
            "post": request.POST if request.method == "POST" else None,
        },
    )


def _section_groups(chosen):
    """Running-semester Sections as [{year, chosen, branches: [{branch, chosen, options}]}], Year then Branch."""
    years = {}
    for o in _offerings().order_by("year__year_number", "branch__code", "section__code"):
        year = years.setdefault(o.year_id, {"year": o.year, "branches": {}})
        branch = year["branches"].setdefault(o.branch_id, {"branch": o.branch, "options": []})
        value = f"SECTION:{o.pk}"
        branch["options"].append((value, f"Section {o.section.code}", value in chosen))
    out = []
    for year in years.values():
        branches = list(year["branches"].values())
        for b in branches:
            b["chosen"] = sum(1 for _, _, checked in b["options"] if checked)
        out.append({"year": year["year"], "branches": branches, "chosen": sum(b["chosen"] for b in branches)})
    return out


@login_required
@require_POST
def announcement_delete(request, pk):
    announcement = get_object_or_404(Announcement, pk=pk)
    try:
        services.delete(request.user, announcement)
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
        return redirect("announcements:detail", pk)
    messages.success(request, "Announcement deleted.")
    return redirect("announcements:list")
