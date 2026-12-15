"""Ask, answer, vote, accept, edit, and remove engineering questions."""

import re

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.urls import reverse

from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.notifications.services import notify

from .models import Answer, Question, Revision, Tag, Vote

TITLE_MAX = 200
BODY_MAX = 20_000
TAG_MAX = 40
TAG_LIMIT = 5
_TAG = re.compile(r"[0-9A-Za-z.+#\- ]+")


def questions_for(query="", tag=""):
    """Newest first. Search covers the title, the question, its answers, and its tags.

    The match is a separate query so filtering on an answer does not change the counts.
    """
    found = (
        Question.objects.select_related("author")
        .prefetch_related("tags")
        .annotate(vote_count=Count("votes", distinct=True), answer_count=Count("answers", distinct=True))
        .order_by("-created_at", "-id")
    )
    chosen = tag.strip().casefold()
    text = query.strip()[:200]
    if not chosen and not text:
        return found
    matched = Question.objects.all()
    if chosen:
        matched = matched.filter(tags__key=chosen)
    if text:
        matched = matched.filter(
            Q(title__icontains=text)
            | Q(body__icontains=text)
            | Q(tags__name__icontains=text)
            | Q(answers__body__icontains=text)
        )
    return found.filter(pk__in=matched.values("pk"))


def acting_role(actor, requested):
    """The role shown on a post: the one the person is using, otherwise their first role."""
    held = actor.role_codes()
    if requested in held:
        return requested
    return next((code for code in roles.PRIORITY if code in held), "")


def clean_tag(raw):
    name = " ".join((raw or "").split())
    if not name:
        raise ActionNotAllowed("Enter a tag.")
    if len(name) > TAG_MAX:
        raise ActionNotAllowed(f"A tag can be {TAG_MAX} characters at most.")
    if not _TAG.fullmatch(name) or not re.search(r"[0-9A-Za-z]", name):
        raise ActionNotAllowed("Use letters, numbers, and . + # - in a tag.")
    return name


def parse_tags(raw):
    names, seen = [], set()
    for part in re.split(r"[,;\n]+", raw or ""):
        if not part.strip():
            continue
        name = clean_tag(part)
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    if not names:
        raise ActionNotAllowed("Add at least one tag.")
    if len(names) > TAG_LIMIT:
        raise ActionNotAllowed(f"A question can have at most {TAG_LIMIT} tags.")
    return names


def _clean_title(raw):
    title = " ".join((raw or "").split())
    if not title:
        raise ActionNotAllowed("Write a title first.")
    if len(title) > TITLE_MAX:
        raise ActionNotAllowed(f"The title can be {TITLE_MAX} characters at most.")
    return title


def _clean_body(raw, empty):
    body = (raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not body:
        raise ActionNotAllowed(empty)
    if len(body) > BODY_MAX:
        raise ActionNotAllowed(f"The text can be {BODY_MAX:,} characters at most.")
    return body


def _resolve_tags(actor, names):
    tags = []
    for name in names:
        tag, _created = Tag.objects.get_or_create(
            key=name.casefold(), defaults={"name": name, "created_by": actor}
        )
        tags.append(tag)
    return tags


def _tag_names(question):
    return list(question.tags.order_by("name").values_list("name", flat=True))


@transaction.atomic
def ask(actor, *, title, body, tags, author_role=""):
    require(actor, "question.ask")
    question = Question.objects.create(
        author=actor,
        author_role=acting_role(actor, author_role),
        title=_clean_title(title),
        body=_clean_body(body, "Write the question first."),
    )
    question.tags.set(_resolve_tags(actor, parse_tags(tags)))
    return question


@transaction.atomic
def edit_question(actor, question, *, title, body, tags):
    require(actor, "question.edit", question)
    title = _clean_title(title)
    body = _clean_body(body, "Write the question first.")
    new_tags = _resolve_tags(actor, parse_tags(tags))
    old_keys = list(question.tags.order_by("key").values_list("key", flat=True))
    if title == question.title and body == question.body and sorted(tag.key for tag in new_tags) == old_keys:
        return question
    Revision.objects.create(
        question=question, editor=actor, title=question.title, body=question.body, tags=_tag_names(question)
    )
    question.title = title
    question.body = body
    question.save(update_fields=["title", "body"])
    question.tags.set(new_tags)
    return question


@transaction.atomic
def answer(actor, question, body, author_role=""):
    require(actor, "question.answer")
    reply = Answer.objects.create(
        question=question,
        author=actor,
        author_role=acting_role(actor, author_role),
        body=_clean_body(body, "Write an answer first."),
    )
    if actor.pk != question.author_id:
        notify(
            [question.author],
            "question.answer",
            f"{actor.full_name} answered your question"[:300],
            question.title,
            related=question,
            link=f"{reverse('questions:detail', args=[question.pk])}#answer-{reply.pk}",
        )
    return reply


@transaction.atomic
def edit_answer(actor, reply, body):
    require(actor, "question.edit", reply)
    body = _clean_body(body, "Write an answer first.")
    if body == reply.body:
        return reply
    Revision.objects.create(answer=reply, editor=actor, body=reply.body)
    reply.body = body
    reply.save(update_fields=["body"])
    return reply


@transaction.atomic
def vote(actor, *, question=None, answer=None):
    """Toggle the person's single upvote."""
    post = question or answer
    require(actor, "question.vote", post)
    existing = Vote.objects.filter(user=actor, question=question, answer=answer)
    if existing.exists():
        existing.delete()
        return False
    try:
        with transaction.atomic():
            Vote.objects.create(user=actor, question=question, answer=answer)
    except IntegrityError:
        return True
    return True


@transaction.atomic
def accept(actor, reply):
    """The asker marks one answer, moves it, or clears it by accepting it again."""
    require(actor, "question.accept", reply)
    question = Question.objects.select_for_update().get(pk=reply.question_id)
    question.accepted_answer = None if question.accepted_answer_id == reply.pk else reply
    question.save(update_fields=["accepted_answer"])
    return question


def _answer_snapshot(reply):
    return {
        "body": reply.body,
        "author_id": reply.author_id,
        "author_name": reply.author.full_name,
        "question_id": reply.question_id,
        "question_title": reply.question.title,
    }


def _question_snapshot(question):
    return {
        "title": question.title,
        "body": question.body,
        "tags": _tag_names(question),
        "author_id": question.author_id,
        "author_name": question.author.full_name,
    }


@transaction.atomic
def delete_answer(actor, reply):
    require(actor, "question.delete", reply)
    record(actor, "answer.delete", reply, old=_answer_snapshot(reply))
    reply.delete()


@transaction.atomic
def delete_question(actor, question):
    """Remove the question and its answers. The audit log keeps every body."""
    require(actor, "question.delete", question)
    replies = list(question.answers.select_related("author", "question"))
    for reply in replies:
        record(actor, "answer.delete", reply, old=_answer_snapshot(reply))
    record(actor, "question.delete", question, old=_question_snapshot(question))
    question.delete()


@transaction.atomic
def rename_tag(actor, tag, raw):
    require(actor, "question.moderate", tag)
    if any(separator in (raw or "") for separator in ",;\n"):
        raise ActionNotAllowed("Enter one tag name.")
    name = clean_tag(raw)
    key = name.casefold()
    previous = tag.name
    if key == tag.key:
        if name != tag.name:
            tag.name = name
            tag.save(update_fields=["name"])
            record(actor, "question.tag_rename", tag, old={"name": previous}, new={"name": name})
        return tag
    destination = Tag.objects.filter(key=key).first()
    if destination is None:
        tag.name, tag.key = name, key
        tag.save(update_fields=["name", "key"])
        record(actor, "question.tag_rename", tag, old={"name": previous}, new={"name": name})
        return tag
    through = Question.tags.through
    through.objects.filter(tag=tag, question__tags=destination).delete()
    through.objects.filter(tag=tag).update(tag=destination)
    record(
        actor,
        "question.tag_rename",
        tag,
        old={"name": previous},
        new={"name": destination.name, "merged_into": destination.pk},
    )
    tag.delete()
    return destination


@transaction.atomic
def remove_tag(actor, tag):
    """Drop a tag. A question that would be left with none is renamed onto another tag instead."""
    require(actor, "question.moderate", tag)
    linked = list(Question.objects.filter(tags=tag).values_list("pk", flat=True))
    sole = Question.objects.filter(pk__in=linked).annotate(tag_count=Count("tags")).filter(tag_count=1)
    if sole.exists():
        raise ActionNotAllowed("Rename this tag onto another tag. A question must keep at least one tag.")
    record(actor, "question.tag_remove", tag, old={"name": tag.name, "question_ids": linked})
    tag.delete()
