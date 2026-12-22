from itertools import zip_longest

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.years.models import AcademicYear, SemesterProject

from . import services
from .models import Resource


@login_required
@require_safe
def resource_list(request):
    if request.user.has_role(roles.HOD):
        raise ActionNotAllowed("Your role does not allow this action.")
    resources = (
        services.visible_to(request.user)
        .select_related("published_by", "semester__academic_year")
        .prefetch_related("attachments", "links")
    )
    page = Paginator(resources, 40).get_page(request.GET.get("page"))
    return render(request, "resources/list.html", {"page": page, "may_create": can(request.user, "resource.create")})


@login_required
@require_safe
def resource_detail(request, pk):
    if request.user.has_role(roles.HOD):
        raise ActionNotAllowed("Your role does not allow this action.")
    resources = services.visible_to(request.user).select_related("published_by", "semester__academic_year")
    resource = get_object_or_404(resources.prefetch_related("attachments", "links"), pk=pk)
    return render(
        request,
        "resources/detail.html",
        {"resource": resource, "may_edit": can(request.user, "resource.edit", resource)},
    )


def _semester_options(user):
    semesters = SemesterProject.objects.select_related("academic_year").order_by(
        "-academic_year__start_year", "semester_no"
    )
    if not can(user, "academic_year.view_draft"):
        semesters = semesters.exclude(academic_year__status=AcademicYear.Status.DRAFT)
    return {str(semester.pk): semester for semester in semesters}


@login_required
@require_http_methods(["GET", "POST"])
def resource_form(request, pk=None):
    user = request.user
    resource = get_object_or_404(services.visible_to(user), pk=pk) if pk is not None else None
    require(user, "resource.edit" if resource else "resource.create", resource)
    semesters = _semester_options(user)
    attachments = list(resource.attachments.all()) if resource else []
    audience_default = resource.audience if resource else Resource.Audience.BOTH
    removed = set()

    if request.method == "POST":
        post = request.POST
        form = {
            "title": post.get("title", ""),
            "summary": post.get("summary", ""),
            "audience": post.get("audience", audience_default),
            "semester_id": post.get("semester", "").strip(),
            "pinned": "pinned" in post,
        }
        links = list(zip_longest(post.getlist("link_label"), post.getlist("link_url"), fillvalue=""))
        removed = set(post.getlist("remove"))
        try:
            if form["semester_id"] and form["semester_id"] not in semesters:
                raise ActionNotAllowed("Choose an available semester.")
            if len(links) > services.MAX_LINKS:
                raise ActionNotAllowed("A resource can have at most 10 links.")
            saved = services.save(
                user,
                resource,
                title=form["title"],
                summary=form["summary"],
                audience=form["audience"],
                semester=semesters.get(form["semester_id"]),
                pinned=form["pinned"],
                links=links,
                new_files=request.FILES.getlist("files"),
                remove_files=[attachment for attachment in attachments if str(attachment.pk) in removed],
            )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        else:
            messages.success(request, "Resource updated." if resource else "Resource published.")
            return redirect("resources:detail", saved.pk)
    else:
        semester_id = str(resource.semester_id or "") if resource else request.GET.get("semester", "").strip()
        if semester_id and semester_id not in semesters:
            messages.error(request, "Choose an available semester.")
            semester_id = ""
        form = {
            "title": resource.title if resource else "",
            "summary": resource.summary if resource else "",
            "audience": audience_default,
            "semester_id": semester_id,
            "pinned": resource.pinned if resource else False,
        }
        links = [(link.label, link.url) for link in resource.links.all()] if resource else []

    links = (links + [("", "")] * services.MAX_LINKS)[: services.MAX_LINKS]
    return render(
        request,
        "resources/form.html",
        {
            "resource": resource,
            "form": form,
            "audiences": Resource.Audience.choices,
            "semesters": semesters,
            "links": links,
            "attachments": [(attachment, str(attachment.pk) in removed) for attachment in attachments],
        },
    )


@login_required
@require_POST
def withdraw(request, pk):
    resource = get_object_or_404(services.visible_to(request.user), pk=pk)
    services.withdraw(request.user, resource)
    messages.success(request, "Resource withdrawn.")
    return redirect("resources:detail", pk)


@login_required
@require_POST
def restore(request, pk):
    resource = get_object_or_404(services.visible_to(request.user), pk=pk)
    services.restore(request.user, resource)
    messages.success(request, "Resource restored.")
    return redirect("resources:detail", pk)
