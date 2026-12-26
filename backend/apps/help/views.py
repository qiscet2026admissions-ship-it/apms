from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.files import services as files

from . import services
from .models import Article


def _acting(request):
    return roles.current_role(request)


def _form(request, article):
    data = request.POST if request.method == "POST" else None
    if data is None and article is not None:
        selected = list(article.audiences.values_list("role", flat=True))
        return {
            "title": article.title,
            "body": article.body,
            "position": str(article.position),
            "everyone": article.for_everyone,
            "roles": selected,
        }
    return {
        "title": (data or {}).get("title", ""),
        "body": (data or {}).get("body", ""),
        "position": (data or {}).get("position", "100"),
        "everyone": bool((data or {}).get("everyone")),
        "roles": (data or {}).getlist("roles") if data is not None and hasattr(data, "getlist") else [],
    }


@login_required
@require_safe
def article_list(request):
    require(request.user, "help.view")
    articles = services.published_for(request.user, _acting(request))
    return render(
        request,
        "help/list.html",
        {
            "articles": articles,
            "may_manage": can(request.user, "help.manage"),
        },
    )


@login_required
@require_safe
def article_detail(request, pk):
    require(request.user, "help.view")
    article = get_object_or_404(services.published_for(request.user, _acting(request)), pk=pk)
    return render(request, "help/detail.html", {"article": article})


@login_required
@require_safe
def article_file(request, pk):
    require(request.user, "help.view")
    article = get_object_or_404(
        services.published_for(request.user, _acting(request)).filter(file__isnull=False), pk=pk
    )
    if article.file is None:
        raise Http404("File not found.")
    return files.response(article.file)


@login_required
@require_safe
def manage(request):
    require(request.user, "help.manage")
    return render(request, "help/manage.html", {"articles": Article.objects.prefetch_related("audiences")})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit(request, pk=None):
    require(request.user, "help.manage")
    article = get_object_or_404(Article.objects.prefetch_related("audiences"), pk=pk) if pk else None
    if request.method == "POST":
        try:
            article = services.save_article(
                request.user,
                article,
                title=request.POST.get("title", ""),
                body=request.POST.get("body", ""),
                position=request.POST.get("position", ""),
                for_everyone=bool(request.POST.get("everyone")),
                selected_roles=request.POST.getlist("roles"),
                upload=request.FILES.get("file"),
                remove_file=bool(request.POST.get("remove_file")),
            )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        else:
            messages.success(request, "Article saved.")
            return redirect("help:edit", article.pk)
    return render(
        request,
        "help/form.html",
        {
            "article": article,
            "form": _form(request, article),
            "role_choices": roles.EXCEPT_CHAIRMAN,
            "role_labels": roles.LABELS,
        },
    )


@login_required
@require_POST
def publish(request, pk):
    article = get_object_or_404(Article, pk=pk)
    services.publish(request.user, article)
    messages.success(request, "Article published.")
    return redirect("help:edit", article.pk)


@login_required
@require_POST
def hide(request, pk):
    article = get_object_or_404(Article, pk=pk)
    services.hide(request.user, article)
    messages.success(request, "Article hidden.")
    return redirect("help:edit", article.pk)
