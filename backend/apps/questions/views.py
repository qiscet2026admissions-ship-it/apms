from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, Count, IntegerField, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require

from . import services
from .models import Answer, Question, Tag, Vote


def _back(question, fragment=""):
    url = reverse("questions:detail", args=[question.pk])
    return redirect(f"{url}#{fragment}" if fragment else url)


def _or_deny(request, action, obj, exc):
    if not can(request.user, action, obj):
        raise exc
    messages.error(request, exc.reason)


def _role(request):
    return roles.current_role(request) or ""


def _question(pk):
    return get_object_or_404(
        Question.objects.select_related("author")
        .annotate(vote_count=Count("votes"))
        .prefetch_related("tags", "revisions"),
        pk=pk,
    )


def _answers(question, user):
    replies = list(
        question.answers.select_related("author")
        .annotate(
            vote_count=Count("votes"),
            is_accepted=Case(
                When(pk=question.accepted_answer_id, then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            ),
        )
        .order_by("-is_accepted", "-vote_count", "created_at", "id")
        .prefetch_related("revisions")
    )
    voted = set(Vote.objects.filter(user=user, answer__in=replies).values_list("answer_id", flat=True))
    for reply in replies:
        reply.voted = reply.pk in voted
        reply.may_edit = can(user, "question.edit", reply)
        reply.may_vote = can(user, "question.vote", reply)
        reply.may_accept = can(user, "question.accept", reply)
        reply.may_delete = can(user, "question.delete", reply)
    return replies


def _detail_context(request, question, answer_body=""):
    user = request.user
    return {
        "question": question,
        "answers": _answers(question, user),
        "tags": question.tags.all(),
        "voted": Vote.objects.filter(user=user, question=question).exists(),
        "may_edit": can(user, "question.edit", question),
        "may_vote": can(user, "question.vote", question),
        "may_delete": can(user, "question.delete", question),
        "may_answer": can(user, "question.answer"),
        "answer_body": answer_body,
    }


@login_required
@require_safe
def question_list(request):
    require(request.user, "question.view")
    query = request.GET.get("q", "")
    tag = request.GET.get("tag", "")
    page = Paginator(services.questions_for(query, tag), 40).get_page(request.GET.get("page"))
    paging = request.GET.copy()
    paging.pop("page", None)
    chosen = Tag.objects.filter(key=tag.strip().casefold()).first() if tag.strip() else None
    return render(
        request,
        "questions/list.html",
        {
            "page": page,
            "query": query.strip()[:200],
            "tag": chosen,
            "querystring": paging.urlencode(),
            "may_ask": can(request.user, "question.ask"),
        },
    )


@login_required
@require_safe
def question_detail(request, pk):
    require(request.user, "question.view")
    return render(request, "questions/detail.html", _detail_context(request, _question(pk)))


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def ask(request):
    user = request.user
    require(user, "question.ask")
    form = {"title": "", "body": "", "tags": ""}
    if request.method == "POST":
        form = {key: request.POST.get(key, "") for key in form}
        try:
            question = services.ask(user, author_role=_role(request), **form)
        except ActionNotAllowed as exc:
            _or_deny(request, "question.ask", None, exc)
        else:
            messages.success(request, "Question posted.")
            return redirect("questions:detail", question.pk)
    return render(request, "questions/form.html", {"form": form, "question": None})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit_question(request, pk):
    question = _question(pk)
    user = request.user
    require(user, "question.edit", question)
    if request.method == "POST":
        form = {key: request.POST.get(key, "") for key in ("title", "body", "tags")}
        try:
            services.edit_question(user, question, **form)
        except ActionNotAllowed as exc:
            _or_deny(request, "question.edit", question, exc)
        else:
            messages.success(request, "Question updated.")
            return redirect("questions:detail", question.pk)
    else:
        form = {
            "title": question.title,
            "body": question.body,
            "tags": ", ".join(question.tags.order_by("name").values_list("name", flat=True)),
        }
    return render(request, "questions/form.html", {"form": form, "question": question})


@login_required
@require_POST
def answer(request, pk):
    question = _question(pk)
    body = request.POST.get("body", "")
    try:
        reply = services.answer(request.user, question, body, author_role=_role(request))
    except ActionNotAllowed as exc:
        _or_deny(request, "question.answer", None, exc)
        return render(request, "questions/detail.html", _detail_context(request, question, answer_body=body))
    messages.success(request, "Answer posted.")
    return _back(question, f"answer-{reply.pk}")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit_answer(request, pk, answer_pk):
    reply = get_object_or_404(Answer.objects.select_related("question", "author"), pk=answer_pk, question_id=pk)
    user = request.user
    require(user, "question.edit", reply)
    form = {"body": reply.body}
    if request.method == "POST":
        form = {"body": request.POST.get("body", "")}
        try:
            services.edit_answer(user, reply, form["body"])
        except ActionNotAllowed as exc:
            _or_deny(request, "question.edit", reply, exc)
        else:
            messages.success(request, "Answer updated.")
            return _back(reply.question, f"answer-{reply.pk}")
    return render(request, "questions/answer_form.html", {"form": form, "answer": reply})


@login_required
@require_POST
def vote_question(request, pk):
    question = _question(pk)
    added = services.vote(request.user, question=question)
    messages.success(request, "Upvoted." if added else "Upvote removed.")
    return _back(question, "question")


@login_required
@require_POST
def vote_answer(request, pk, answer_pk):
    reply = get_object_or_404(Answer.objects.select_related("question"), pk=answer_pk, question_id=pk)
    added = services.vote(request.user, answer=reply)
    messages.success(request, "Upvoted." if added else "Upvote removed.")
    return _back(reply.question, f"answer-{reply.pk}")


@login_required
@require_POST
def accept_answer(request, pk, answer_pk):
    reply = get_object_or_404(Answer.objects.select_related("question"), pk=answer_pk, question_id=pk)
    question = services.accept(request.user, reply)
    messages.success(request, "Accepted answer cleared." if question.accepted_answer_id is None else "Answer accepted.")
    return _back(question, f"answer-{reply.pk}")


@login_required
@require_POST
def delete_question(request, pk):
    question = _question(pk)
    services.delete_question(request.user, question)
    messages.success(request, "Question deleted.")
    return redirect("questions:list")


@login_required
@require_POST
def delete_answer(request, pk, answer_pk):
    reply = get_object_or_404(Answer.objects.select_related("question", "author"), pk=answer_pk, question_id=pk)
    question = reply.question
    services.delete_answer(request.user, reply)
    messages.success(request, "Answer deleted.")
    return _back(question, "question")


@login_required
@require_safe
def tag_list(request):
    require(request.user, "question.view")
    tags = Tag.objects.annotate(question_count=Count("questions"))
    return render(
        request,
        "questions/tags.html",
        {"tags": tags, "may_moderate": can(request.user, "question.moderate")},
    )


@login_required
@require_POST
def rename_tag(request, pk):
    tag = get_object_or_404(Tag, pk=pk)
    try:
        services.rename_tag(request.user, tag, request.POST.get("name", ""))
    except ActionNotAllowed as exc:
        _or_deny(request, "question.moderate", tag, exc)
    else:
        messages.success(request, "Tag renamed.")
    return redirect("questions:tags")


@login_required
@require_POST
def remove_tag(request, pk):
    tag = get_object_or_404(Tag, pk=pk)
    try:
        services.remove_tag(request.user, tag)
    except ActionNotAllowed as exc:
        _or_deny(request, "question.moderate", tag, exc)
    else:
        messages.success(request, "Tag removed.")
    return redirect("questions:tags")
