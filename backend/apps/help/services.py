"""Write and publish help articles, and decide who may read each one."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.files import services as files

from .models import Article, ArticleRole

FILE_AREA = "help-files"
TITLE_MAX = 200
BODY_MAX = 20_000


def sees_everything(user):
    """Head and Admin can read every published article without switching role."""
    return bool(user.role_codes().intersection((roles.HEAD, roles.ADMIN)))


def published_for(user, acting_role):
    published = Article.objects.filter(status=Article.Status.PUBLISHED)
    if not user.is_authenticated or not user.is_active:
        return published.none()
    if sees_everything(user):
        return published
    if acting_role not in user.role_codes():
        return published.none()
    return published.filter(Q(for_everyone=True) | Q(audiences__role=acting_role)).distinct()


def may_open_file(user, file_record):
    """Used by the shared file download. Head and Admin, or a held role the article names."""
    article = Article.objects.filter(file=file_record, status=Article.Status.PUBLISHED).first()
    if article is None or not user.is_authenticated or not user.is_active:
        return False
    if sees_everything(user) or article.for_everyone:
        return True
    return article.audiences.filter(role__in=user.role_codes()).exists()


def _title(raw):
    title = " ".join((raw or "").split())
    if not title:
        raise ActionNotAllowed("Write a title first.")
    if len(title) > TITLE_MAX:
        raise ActionNotAllowed(f"The title can be {TITLE_MAX} characters at most.")
    return title


def _body(raw):
    body = (raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not body:
        raise ActionNotAllowed("Write the article first.")
    if len(body) > BODY_MAX:
        raise ActionNotAllowed(f"The text can be {BODY_MAX:,} characters at most.")
    return body


def _position(raw):
    text = ("" if raw is None else str(raw)).strip()
    if not text:
        return 100
    if not text.isdigit():
        raise ActionNotAllowed("The order must be a whole number.")
    return int(text)


def _roles(for_everyone, selected):
    if for_everyone:
        return True, []
    chosen = [role for role in roles.EXCEPT_CHAIRMAN if role in set(selected or [])]
    if not chosen:
        raise ActionNotAllowed("Choose who can read this.")
    return False, chosen


def _snapshot(article):
    return {
        "title": article.title,
        "status": article.status,
        "for_everyone": article.for_everyone,
        "roles": list(article.audiences.order_by("role").values_list("role", flat=True)),
        "position": article.position,
        "file": article.file.original_file_name if article.file_id else "",
    }


def _set_roles(article, for_everyone, chosen):
    article.audiences.all().delete()
    if not for_everyone:
        ArticleRole.objects.bulk_create([ArticleRole(article=article, role=role) for role in chosen])


@transaction.atomic
def save_article(
    actor, article, *, title, body, position, for_everyone, selected_roles, upload=None, remove_file=False
):
    require(actor, "help.manage")
    creating = article is None
    before = None if creating else _snapshot(article)
    everyone, chosen = _roles(for_everyone, selected_roles)
    if article is None:
        article = Article(written_by=actor, status=Article.Status.DRAFT)
    article.title = _title(title)
    article.body = _body(body)
    article.position = _position(position)
    article.for_everyone = everyone
    old = article.file if article.pk else None
    if upload is not None:
        article.file = files.store(upload, actor, FILE_AREA)
    elif remove_file:
        article.file = None
    article.save()
    _set_roles(article, everyone, chosen)
    if old is not None and article.file_id != old.pk:
        files.discard(old)
    record(
        actor,
        "help.create" if creating else "help.edit",
        article,
        old=before,
        new=_snapshot(article),
    )
    return article


@transaction.atomic
def publish(actor, article):
    require(actor, "help.manage")
    before = _snapshot(article)
    article.status = Article.Status.PUBLISHED
    article.published_at = timezone.now()
    article.save(update_fields=["status", "published_at", "updated_at"])
    record(actor, "help.publish", article, old=before, new=_snapshot(article))
    return article


@transaction.atomic
def hide(actor, article):
    require(actor, "help.manage")
    before = _snapshot(article)
    article.status = Article.Status.HIDDEN
    article.save(update_fields=["status", "updated_at"])
    record(actor, "help.hide", article, old=before, new=_snapshot(article))
    return article
