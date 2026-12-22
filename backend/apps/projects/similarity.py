"""Project idea similarity: how many other Batches of the semester are trying to solve the same problem for the same
users with the same outcome (analysis/project-idea-similarity-plan.md; BR-78..BR-84 keep the Mentor responsible).

A version is a Batch's approved definition or the version awaiting its Mentor. Each distinct text is read once
(SimilarityText) and each close pair is judged once (SimilarityPair); the background thread in similarity_worker does
that reading. Counts are worked out when asked, from the versions as they stand, so an approval, a return or an edit
shows at once. A count is given only once every comparison has finished: until then the result says it is checking.
Private previews are read in memory and never stored.
"""

import math
import secrets
import struct
import time
from dataclasses import dataclass, field
from datetime import timedelta
from itertools import combinations

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.years.models import AcademicYear, SemesterProject

from . import problem
from . import similarity_method as method
from .models import ProblemSubmission, Project, SimilarityPair, SimilarityText

T = SimilarityText.State
DONE = SimilarityText.DONE
APPROVED, PROPOSED, PREVIEW = "approved", "proposed", "preview"
EMBED_TEXTS = 6  # definitions per embedding request: five texts each, within the 32 a request takes
MAX_FAILURES = 3  # unreadable replies before a text is given up, or a pair counted as different
MAX_TOKENS = 4000  # room for a model that reasons before it answers
WANTED_FOR = timedelta(hours=1)  # how long a text someone waited for goes first
OPEN = (SemesterProject.Status.CONFIGURATION, SemesterProject.Status.ACTIVE)


@dataclass(frozen=True)
class Version:
    project_id: int
    batch_id: int
    kind: str
    fields: dict
    digest: str  # empty while a required section is blank

    @property
    def complete(self):
        return bool(self.digest)


@dataclass
class Match:
    batch_id: int
    project_id: int
    kinds: set
    score: float
    versions: dict = field(default_factory=dict)  # kind -> the matching Version


@dataclass
class Result:
    state: str  # incomplete, none, checking, vague, failed or counted
    kind: str
    count: int = 0
    others: int = 0
    missing: list = field(default_factory=list)
    done: int = 0
    total: int = 0
    matches: list = field(default_factory=list)

    @property
    def percent(self):
        if not self.others:
            return ""
        value = 100 * self.count / self.others
        if value == 0 or value >= 1:
            return f"{int(value + 0.5)}%"
        return f"{value:.1f}%"


def _version(project_id, batch_id, kind, doc):
    fields = {key: (doc or {}).get(key) or "" for key in method.ORDER}
    complete = all(fields[key].strip() for key in method.REQUIRED)
    digest = method.digest(method.definition_text(fields)) if complete else ""
    return Version(project_id, batch_id, kind, fields, digest)


def semester_versions(semester):
    """Every Batch's approved definition, and the version awaiting its Mentor where there is one."""
    rows = Project.objects.filter(batch__offering__semester=semester).values("pk", "batch_id", *method.ORDER)
    versions = [_version(row["pk"], row["batch_id"], APPROVED, row) for row in rows]
    waiting = ProblemSubmission.objects.filter(
        project__batch__offering__semester=semester, state=ProblemSubmission.State.AWAITING
    ).select_related("project")
    versions += [_version(s.project_id, s.project.batch_id, PROPOSED, problem.sent_text(s)) for s in waiting]
    return versions


def _missing(fields):
    return [key for key in method.REQUIRED if not (fields.get(key) or "").strip()]


def _others(versions, batch_id):
    return [v for v in versions if v.complete and v.batch_id != batch_id]


def open_semesters():
    return SemesterProject.objects.filter(status__in=OPEN).exclude(academic_year__status=AcademicYear.Status.ARCHIVED)


def sync(semester, versions=None):
    """Store each complete version's text once, so the reading thread finds it. Returns {digest: text pk}."""
    versions = semester_versions(semester) if versions is None else versions
    wanted = {}
    for v in versions:
        if v.complete:
            wanted.setdefault(v.digest, v.fields)
    have = dict(SimilarityText.objects.filter(semester=semester).values_list("digest", "pk"))
    new = [SimilarityText(semester=semester, digest=d, fields=f) for d, f in wanted.items() if d not in have]
    if new:
        SimilarityText.objects.bulk_create(new, ignore_conflicts=True)
        have = dict(SimilarityText.objects.filter(semester=semester).values_list("digest", "pk"))
    return {d: have[d] for d in wanted}


def sync_all():
    """The texts of every open semester's current versions: {semester pk: {digest: text pk}}."""
    return {semester.pk: sync(semester) for semester in open_semesters()}


def _want(text):
    now = timezone.now()
    if text.wanted_at is None or now - text.wanted_at > timedelta(minutes=1):
        SimilarityText.objects.filter(pk=text.pk).update(wanted_at=now)


# -- the reading steps, each one or two requests, run by the background thread


def work_once(ask, embed, current):
    """Do the next piece of reading for the current versions; False when nothing is left.

    Texts someone is waiting for go first; then texts are read, then turned into vectors and compared, then close
    pairs are judged. `ask` and `embed` are the chat chain's and the embedder's; their errors stop the step.
    """
    pks = [pk for texts in current.values() for pk in texts.values()]
    texts = SimilarityText.objects.filter(pk__in=pks).defer("vectors")
    pairs = SimilarityPair.objects.filter(same__isnull=True, first_id__in=pks, second_id__in=pks)
    since = timezone.now() - WANTED_FOR
    wanted = Q(wanted_at__gte=since)
    steps = (
        (texts.filter(wanted, state=T.WAITING).order_by("-wanted_at", "pk"), _check, ask),
        (texts.filter(wanted, state=T.READ).order_by("-wanted_at", "pk"), _embed, embed),
        (
            pairs.filter(Q(first__wanted_at__gte=since) | Q(second__wanted_at__gte=since)).order_by("-score", "pk"),
            _judge,
            ask,
        ),
        (texts.filter(state=T.WAITING).order_by("created_at", "pk"), _check, ask),
        (texts.filter(state=T.READ).order_by("created_at", "pk"), _embed, embed),
        (pairs.order_by("-score", "pk"), _judge, ask),
    )
    for queryset, step, model in steps:
        item = queryset.first()
        if item is not None:
            step(item, model)
            return True
    return False


def _save(text, *names):
    text.updated_at = timezone.now()
    text.save(update_fields=[*names, "updated_at"])


def _failed(text):
    text.failures += 1
    if text.failures >= MAX_FAILURES:
        text.state = T.FAILED
    _save(text, "failures", "state")


def _check(text, ask):
    """Is the text specific enough to compare? If so, its three lines."""
    if not text.answers:
        content, _, model = ask(method.specific_messages(text.text), method.SPECIFIC_SCHEMA, MAX_TOKENS)
        try:
            text.answers = method.read_specific(content)
        except ValueError:
            return _failed(text)
        text.model = model
        if not method.is_specific(text.answers):
            text.state = T.VAGUE
            return _save(text, "answers", "model", "state")
        _save(text, "answers", "model")
    content, _, model = ask(method.lines_messages(text.text), method.LINES_SCHEMA, MAX_TOKENS)
    try:
        text.lines = method.read_lines(content)
    except ValueError:
        return _failed(text)
    text.model, text.state = model, T.READ
    _save(text, "lines", "model", "state")


def _unit(vector):
    norm = math.sqrt(math.sumprod(vector, vector)) or 1.0
    return [value / norm for value in vector]


def _pack(parts):
    """Five vectors as one row: each made unit length, then joined and stored as float16."""
    values = [value for part in parts for value in _unit(part)]
    return struct.pack(f"<{len(values)}e", *values)


def _unpack(data):
    data = bytes(data)
    return struct.unpack(f"<{len(data) // 2}e", data)


def _score(mine, theirs):
    """The mean of the five similarities: the joined unit vectors' dot product over five."""
    if len(mine) != len(theirs):  # read by another embedding model; such vectors don't compare
        return None
    return math.sumprod(mine, theirs) / 5


def _close(one, mine, other, theirs):
    score = _score(mine, theirs)
    if score is None or score < method.CANDIDATE_CUTOFF:
        return []
    first, second = (one, other) if one.digest < other.digest else (other, one)
    return [SimilarityPair(first_id=first.pk, second_id=second.pk, score=score)]


def _embed(text, embed):
    """Turn up to EMBED_TEXTS read texts of one semester into vectors and compare them with its compared texts."""
    batch = [text]
    batch += (
        SimilarityText.objects.filter(semester_id=text.semester_id, state=T.READ)
        .exclude(pk=text.pk)
        .defer("vectors")
        .order_by("created_at", "pk")[: EMBED_TEXTS - 1]
    )
    inputs = [part for t in batch for part in method.compared_texts(t.fields, t.lines)]
    vectors = embed(inputs)
    fresh = []
    for i, t in enumerate(batch):
        t.vectors = _pack(vectors[5 * i : 5 * i + 5])
        fresh.append((t, _unpack(t.vectors)))
    pairs = []
    ready = SimilarityText.objects.filter(semester_id=text.semester_id, state=T.READY).only("pk", "digest", "vectors")
    with transaction.atomic():
        for other in ready.iterator(chunk_size=100):
            theirs = _unpack(other.vectors)
            for t, mine in fresh:
                pairs += _close(t, mine, other, theirs)
        for (t, mine), (u, theirs) in combinations(fresh, 2):
            pairs += _close(t, mine, u, theirs)
        SimilarityPair.objects.bulk_create(pairs, ignore_conflicts=True)
        for t, _ in fresh:
            t.state = T.READY
            _save(t, "vectors", "state")


def _ask_same(ask, one, other):
    """The judge's answers for two texts, the lower digest first; None when the reply could not be read."""
    (first, a), (second, b) = sorted([one, other])
    content, _, model = ask(method.judge_messages(a, b), method.JUDGE_SCHEMA, MAX_TOKENS)
    try:
        return method.read_judgement(content), model
    except ValueError:
        return None, model


def _judge(pair, ask):
    first = SimilarityText.objects.defer("vectors").get(pk=pair.first_id)
    second = SimilarityText.objects.defer("vectors").get(pk=pair.second_id)
    answers, model = _ask_same(ask, (first.digest, first.text), (second.digest, second.text))
    if answers is None:
        pair.failures += 1
        if pair.failures >= MAX_FAILURES:
            pair.same, pair.judged_at = False, timezone.now()
        pair.save(update_fields=["failures", "same", "judged_at"])
        return
    pair.answers, pair.same, pair.model, pair.judged_at = answers, method.judged_same(answers), model, timezone.now()
    pair.save(update_fields=["answers", "same", "model", "judged_at"])


# -- results


def _tally(kind, digest, others, texts, judged):
    """The count once every other text is read and every close pair judged; otherwise "checking"."""
    batches = {v.batch_id for v in others}
    other_pks = {texts[v.digest] for v in others}
    states = dict(SimilarityText.objects.filter(pk__in=other_pks).values_list("pk", "state"))
    pending = sum(1 for pk in other_pks if states.get(pk) not in DONE)
    unjudged = sum(1 for pk in other_pks if pk in judged and judged[pk][0] is None)
    if pending or unjudged:
        done = len(other_pks) - pending
        return Result("checking", kind, others=len(batches), done=done, total=len(other_pks))
    matches = {}
    for v in others:
        pk = texts[v.digest]
        if v.digest == digest:
            score = 1.0  # the very same text
        elif judged.get(pk, (False, 0))[0]:
            score = judged[pk][1]
        else:
            continue
        match = matches.setdefault(v.batch_id, Match(v.batch_id, v.project_id, set(), 0.0))
        match.kinds.add(v.kind)
        match.versions[v.kind] = v
        match.score = max(match.score, score)
    ordered = sorted(matches.values(), key=lambda m: (-m.score, m.batch_id))
    return Result("counted", kind, count=len(matches), others=len(batches), matches=ordered)


def _stored_result(mine, kind, others, texts, want=True):
    if mine.state in (T.WAITING, T.READ):
        if want:
            _want(mine)
        other_pks = {texts[v.digest] for v in others}
        done = SimilarityText.objects.filter(pk__in=other_pks, state__in=DONE).count()
        return Result("checking", kind, others=len({v.batch_id for v in others}), done=done, total=len(other_pks))
    if mine.state in (T.VAGUE, T.FAILED):
        return Result("vague" if mine.state == T.VAGUE else "failed", kind)
    judged = {}
    for pair in SimilarityPair.objects.filter(Q(first=mine) | Q(second=mine)).values(
        "first_id", "second_id", "same", "score"
    ):
        other = pair["second_id"] if pair["first_id"] == mine.pk else pair["first_id"]
        judged[other] = (pair["same"], pair["score"])
    found = _tally(kind, mine.digest, others, texts, judged)
    if want and found.state == "checking":  # its own close pairs go before the rest of the semester's
        _want(mine)
    return found


def result(project, kind, versions=None, want=True):
    """The similarity of one of the project's versions, or None when it has no such version."""
    versions = semester_versions(project.semester) if versions is None else versions
    selected = next((v for v in versions if v.project_id == project.pk and v.kind == kind), None)
    if selected is None:
        return None
    if not selected.complete:
        return Result("incomplete", kind, missing=_missing(selected.fields))
    others = _others(versions, selected.batch_id)
    if not others:
        return Result("none", kind)
    texts = sync(project.semester, versions)
    mine = SimilarityText.objects.defer("vectors").get(pk=texts[selected.digest])
    return _stored_result(mine, kind, others, texts, want)


def retry(project, kind):
    """Read a version's text again after it could not be read; True when there was such a text to retry."""
    selected = next(
        (v for v in semester_versions(project.semester) if v.project_id == project.pk and v.kind == kind), None
    )
    if selected is None or not selected.complete:
        return False
    return bool(
        SimilarityText.objects.filter(semester=project.semester, digest=selected.digest, state=T.FAILED).update(
            state=T.WAITING, failures=0, wanted_at=timezone.now(), updated_at=timezone.now()
        )
    )


# -- private previews: read in memory, never stored


class Preview:
    """One person's check of a draft or of unsaved edits. Nothing of it is stored or counted for anyone else."""

    def __init__(self, project, fields, user_id):
        self.token = secrets.token_urlsafe(18)
        self.user_id = user_id
        self.project_id = project.pk
        self.batch_id = project.batch_id
        self.semester_id = project.batch.offering.semester_id
        self.fields = {key: (fields.get(key) or "") for key in method.ORDER}
        complete = not _missing(self.fields)
        self.digest = method.digest(method.definition_text(self.fields)) if complete else ""
        self.answers = self.lines = self.vector = None
        self.compared = set()
        self.judged = {}  # other text pk -> (same or None while unjudged, score)
        self.failures = {}
        self.result = None
        self.created = self.seen = time.time()

    @property
    def finished(self):
        return self.result is not None and self.result.state != "checking"


def _settle(preview):
    """Give the preview what needs no request: (semester, others, texts) to go on with, or None once it has a result
    for now (incomplete, nothing to compare, or the very text of a version, read with the rest of the semester)."""
    if not preview.digest:
        preview.result = Result("incomplete", PREVIEW, missing=_missing(preview.fields))
        return None
    semester = SemesterProject.objects.get(pk=preview.semester_id)
    versions = semester_versions(semester)
    others = _others(versions, preview.batch_id)
    if not others:
        preview.result = Result("none", PREVIEW)
        return None
    texts = sync(semester, versions)
    stored = SimilarityText.objects.defer("vectors").filter(semester=semester, digest=preview.digest).first()
    if stored is not None:
        preview.result = _stored_result(stored, PREVIEW, others, texts)
        return None
    return semester, others, texts


def settle_preview(preview):
    """True when the preview has its final result without asking a model."""
    return _settle(preview) is None and preview.finished


def advance_preview(preview, ask, embed):
    """Take the preview one request further; False when it has a result or must wait for the semester's reading."""
    context = _settle(preview)
    if context is None:
        return False
    semester, others, texts = context
    text = method.definition_text(preview.fields)
    if preview.answers is None:
        content, _, _ = ask(method.specific_messages(text), method.SPECIFIC_SCHEMA, MAX_TOKENS)
        try:
            preview.answers = method.read_specific(content)
        except ValueError:
            preview.result = Result("failed", PREVIEW)
            return False
        if not method.is_specific(preview.answers):
            preview.result = Result("vague", PREVIEW)
            return False
        return True
    if preview.lines is None:
        content, _, _ = ask(method.lines_messages(text), method.LINES_SCHEMA, MAX_TOKENS)
        try:
            preview.lines = method.read_lines(content)
        except ValueError:
            preview.result = Result("failed", PREVIEW)
            return False
        return True
    if preview.vector is None:
        preview.vector = _unpack(_pack(embed(method.compared_texts(preview.fields, preview.lines))))
        return True
    ready = SimilarityText.objects.filter(semester=semester, state=T.READY).exclude(pk__in=preview.compared)
    for other in ready.only("pk", "vectors").iterator(chunk_size=100):
        preview.compared.add(other.pk)
        score = _score(preview.vector, _unpack(other.vectors))
        if score is not None and score >= method.CANDIDATE_CUTOFF:
            preview.judged[other.pk] = (None, score)
    current = {texts[v.digest] for v in others}
    todo = sorted((-score, pk) for pk, (same, score) in preview.judged.items() if same is None and pk in current)
    if todo:
        pk = todo[0][1]
        other = SimilarityText.objects.defer("vectors").get(pk=pk)
        answers, _ = _ask_same(ask, (preview.digest, text), (other.digest, other.text))
        score = preview.judged[pk][1]
        if answers is not None:
            preview.judged[pk] = (method.judged_same(answers), score)
        else:
            preview.failures[pk] = preview.failures.get(pk, 0) + 1
            if preview.failures[pk] >= MAX_FAILURES:
                preview.judged[pk] = (False, score)
        return True
    preview.result = _tally(PREVIEW, preview.digest, others, texts, preview.judged)
    return False
