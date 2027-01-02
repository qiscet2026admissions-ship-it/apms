"""Small, read-only feed for the startup updates modal."""

import datetime
import re

from django.db.models import Exists, F, OuterRef, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.text import Truncator, capfirst

from apps.announcements import services as announcements
from apps.batches.models import Batch, BatchConfirmation, MentorAssignment
from apps.core import roles
from apps.dashboard.services import active_semester
from apps.disputes.models import Challenge
from apps.evaluations.services import deadline_for, my_worklist
from apps.projects.models import DeadlineExtension, MilestoneProgress, ProblemSubmission, Project
from apps.projects.services import instant_from_parts
from apps.reviews.models import ReviewerAssignment, ReviewSession, SessionBatch
from apps.submissions.models import FinalSubmission

SEEN_KEY = "startup_updates_seen"
MAX_ITEMS = 6


def _local_link(link):
    return link if link.startswith("/") and not link.startswith("//") and "\\" not in link else ""


def _item(title, link, *, detail="", level="info", deadline=None, key=None, since=None, today=False):
    """One task. ``key`` names its source record, so the same decision reached from two sources counts once;
    ``since`` is when a decision started waiting."""
    link = _local_link(link)
    return {
        "title": title,
        "link": link,
        "detail": detail,
        "level": level,
        "deadline": deadline,
        "key": key or f"{link}|{title}|{detail}",
        "since": since,
        "today": today,  # tied to an event happening today, such as this Batch's review session
    }


def _date(moment):
    return timezone.localtime(moment).strftime("%d %b · %I:%M %p") if moment else ""


def _project_link(project_id, tab):
    return reverse("projects:detail", args=[project_id]) + f"?tab={tab}"


def _due(title, link, deadline, now, detail="", key=None):
    overdue = deadline and deadline < now
    soon = deadline and deadline <= now + datetime.timedelta(days=2)
    status = "Overdue" if overdue else "Due soon" if soon else "Pending"
    return _item(
        title,
        link,
        detail=" · ".join(filter(None, [detail, status, _date(deadline)])),
        level="danger" if overdue else "warning",
        deadline=deadline,
        key=key,
    )


def _projects(user, role, semester):
    qs = Project.objects.filter(batch__offering__semester=semester).select_related(
        "batch__offering__year", "batch__offering__branch", "batch__offering__section"
    )
    if role == roles.MENTOR:
        return qs.filter(batch__mentor_assignment__active=True, batch__mentor_assignment__faculty__user=user)
    if role == roles.STUDENT:
        return qs.filter(batch__members__enrollment__student__user=user).distinct()
    return qs.none()


def _awaiting_mentor(milestone):
    """A saved submission with the Mentor. Unsaved in-memory rows are not awaiting."""
    from apps.projects.deliverables import is_awaiting

    latest = milestone.submissions.order_by("-version_no").first()
    return latest is not None and is_awaiting(latest)


def _project_attention(user, role, semester, now):
    projects = _projects(user, role, semester).exclude(status__in=Project.CLOSED_STATUSES)
    labels = {p.pk: f"{p.batch.offering} · Batch {p.batch.number}" for p in projects}
    items = []
    # Progress rows are created lazily by project pages. Include unsaved rows
    # here so the feed never creates records merely to display a deadline.
    recorded = list(
        MilestoneProgress.objects.filter(project__in=projects, definition__active=True).select_related("definition")
    )
    have = {(m.project_id, m.definition_id) for m in recorded}
    extensions = {}
    for extension in DeadlineExtension.objects.filter(definition__semester=semester):
        extensions.setdefault((extension.definition_id, extension.project_id), extension.new_deadline)
    milestones = [m for m in recorded if m.status == "PENDING"]
    for definition in semester.milestones.filter(active=True):
        definition.semester = semester
        for project in projects:
            if (project.pk, definition.pk) not in have:
                extension = extensions.get((definition.pk, project.pk), extensions.get((definition.pk, None)))
                deadline = instant_from_parts(definition, project, extension)
                milestones.append(
                    MilestoneProgress(project=project, definition=definition, effective_deadline=deadline)
                )
    current = {}
    for milestone in sorted(milestones, key=lambda m: m.definition.sequence_no):
        current.setdefault(milestone.project_id, milestone)
    awaiting = set()
    if role == roles.MENTOR:
        # The submission itself is the Mentor's task (see _mentor_reviews); one query for every Batch.
        from apps.projects.deliverables import awaiting_queryset

        awaiting = set(awaiting_queryset(user, semester).values_list("progress_id", flat=True))
    for milestone in current.values():
        if milestone.pk and (milestone.pk in awaiting if role == roles.MENTOR else _awaiting_mentor(milestone)):
            continue
        if milestone.effective_deadline and milestone.effective_deadline <= now + datetime.timedelta(days=2):
            items.append(
                _due(
                    f"M{milestone.definition.sequence_no}: "
                    f"{'Follow up' if role == roles.MENTOR else 'Update'} {milestone.definition.name}",
                    _project_link(milestone.project_id, "milestones"),
                    milestone.effective_deadline,
                    now,
                    labels[milestone.project_id],
                    key=f"milestone:{milestone.project_id}:{milestone.definition_id}",
                )
            )
    finals = FinalSubmission.objects.filter(project__in=projects)
    for final in finals:
        if role == roles.MENTOR and final.awaiting_mentor:
            items.append(
                _item(
                    "Final submission to review",
                    _project_link(final.project_id, "final"),
                    detail=labels[final.project_id],
                    level="warning",
                )
            )
        elif role == roles.STUDENT and final.status == FinalSubmission.Status.RETURNED:
            items.append(
                _item(
                    "Final submission returned for changes",
                    _project_link(final.project_id, "final"),
                    detail=" · ".join(filter(None, [labels[final.project_id], final.mentor_comment])),
                    level="warning",
                )
            )
    if role == roles.STUDENT:
        from apps.evaluations.services import missing_documents_bulk
        from apps.results.models import ResultRelease
        from apps.reviews.models import SectionPublication
        from apps.submissions.services import opens_after

        released = set(ResultRelease.objects.filter(review__semester=semester).values_list("review_id", "offering_id"))
        published = list(
            SectionPublication.objects.filter(review__semester=semester, offering__batches__project__in=projects)
            .select_related("review")
            .distinct()
        )
        by_offering = {p.batch.offering_id: p for p in projects}
        rows = [
            {"review": pub.review, "batch": by_offering[pub.offering_id].batch}
            for pub in published
            if (pub.review_id, pub.offering_id) not in released
        ]
        for row, missing in zip(rows, missing_documents_bulk(rows), strict=True):
            if missing:
                items.append(
                    _item(
                        f"{row['review']}: upload {len(missing)} missing {'file' if len(missing) == 1 else 'files'}",
                        _project_link(by_offering[row["batch"].offering_id].pk, "reviews"),
                        detail=f"{labels[by_offering[row['batch'].offering_id].pk]} · {', '.join(missing)}",
                        level="warning",
                    )
                )
        final_by_project = {f.project_id: f for f in finals}
        for project in projects:
            final = final_by_project.get(project.pk)
            if (final is None or final.status == FinalSubmission.Status.DRAFT) and opens_after(project) is None:
                items.append(
                    _due(
                        "Final submission to complete",
                        _project_link(project.pk, "final"),
                        semester.final_submission_deadline,
                        now,
                        labels[project.pk],
                    )
                )
    else:
        waiting = ProblemSubmission.objects.filter(
            project__in=projects, state=ProblemSubmission.State.AWAITING
        ).values_list("project_id", "number")
        for pk, number in waiting:
            items.append(
                _item(
                    "Problem definition to review",
                    _project_link(pk, "problem"),
                    detail=f"{labels[pk]} · V{number}",
                    level="warning",
                )
            )
        confirmed = BatchConfirmation.objects.filter(confirmed=True).values("mentor_assignment_id")
        for assignment in (
            MentorAssignment.objects.filter(
                faculty__user=user,
                active=True,
                offering__semester=semester,
                offering__formation_status="OPEN",
            )
            .exclude(pk__in=confirmed)
            .select_related("offering__year", "offering__branch", "offering__section")
        ):
            items.append(
                _item(
                    "Form and confirm batches",
                    reverse("batches:board", args=[assignment.offering_id]),
                    detail=str(assignment.offering),
                    level="warning",
                )
            )
    return items


def _workspace_questions(user, semester, now):
    """Each question a Batch has asked this Mentor in the Workspace, until the Mentor answers."""
    from apps.projects import workspace

    projects = {p.pk: p for p in _projects(user, roles.MENTOR, semester).exclude(status__in=Project.CLOSED_STATUSES)}
    items = []
    for project_id, asked in workspace.open_questions(projects.values()).items():
        batch = projects[project_id].batch
        for entry in asked:
            items.append(
                _item(
                    f"Question: {Truncator(' '.join(entry.text.split())).chars(90)}",
                    workspace.address(project_id, entry.section_id, entry=entry.pk),
                    detail=f"{batch.offering} · Batch {batch.number} · {entry.author.full_name}",
                    level="warning",
                    key=f"workspace:{entry.pk}",
                )
            )
    return items


def _wait_label(since, now):
    days = (now - since).days
    return "waiting since today" if days < 1 else f"waiting {days} day{'s' if days != 1 else ''}"


def _mentor_reviews(user, semester, now):
    """Each milestone submission waiting for this Mentor opens straight onto its review page."""
    from apps.projects.deliverables import awaiting_queryset

    items = []
    rows = awaiting_queryset(user, semester).select_related(
        "progress__project__batch__offering__year", "progress__project__batch__offering__branch"
    )
    for submission in rows:
        progress = submission.progress
        batch = progress.project.batch
        items.append(
            _item(
                f"Review M{progress.definition.sequence_no}: {progress.definition.name}",
                reverse("projects:review", args=[submission.pk]),
                detail=" · ".join(
                    [f"{batch.offering} · Batch {batch.number}", f"V{submission.version_no}", _wait_label(
                        submission.submitted_at, now
                    )]
                ),
                level="warning",
                key=f"milestone:{progress.project_id}:{progress.definition_id}",
                since=submission.submitted_at,
            )
        )
    return items


def _admin_attention(user, semester, now):
    """The rows of the Admin dashboard, so both show the same work."""
    from apps.batches import workspace
    from apps.dashboard import admin_home

    return [
        _item(
            capfirst(row["text"]) if row["n"] is None else f"{row['n']:,} {row['text']}",
            row["link"],
            detail=row["detail"],
            level="danger" if row["tone"] == "bad" else "warning",
            key=f"admin:{row['key']}",
        )
        for row in admin_home.attention(user, semester, workspace.offerings_for(user)[0], now)
    ]


def _head_attention(semester, now):
    """Concrete sections and decisions the Head can act on today."""
    from apps.academics.models import Branch, Section
    from apps.batches.services import cohorts_without_mentor
    from apps.results.services import readiness as result_readiness
    from apps.reviews.scheduling import ready_sections
    from apps.years.services import readiness, readiness_tab

    items = []
    for problem in readiness(semester):
        items.append(
            _item(
                problem,
                reverse("years:semester", args=[semester.pk, readiness_tab(problem)]),
                detail=f"{semester.label} setup is not finished",
                level="danger",
                key=f"setup:{semester.pk}:{problem}",
            )
        )
    branches = Branch.objects.in_bulk()
    sections = Section.objects.in_bulk()
    for year, branch_id, section_id, count in cohorts_without_mentor(semester):
        section = sections[section_id]
        if branch_id is None:
            place = section.label
            branch_query = ""
        else:
            place = f"{branches[branch_id]} · {section}"
            branch_query = f"&branch={branch_id}"
        items.append(
            _item(
                "Assign a mentor",
                reverse("batches:mentor_assignment")
                + f"?semester={semester.pk}&year={year.pk}{branch_query}&section={section_id}&without=1",
                detail=f"{year} · {place} · {count} student{'s' if count != 1 else ''} waiting",
                level="danger",
            )
        )
    for confirmation in BatchConfirmation.objects.filter(
        offering__semester=semester, reopen_requested=True
    ).select_related("offering__year", "offering__branch", "offering__section"):
        items.append(
            _item(
                "Review request to reopen batches",
                reverse("batches:board", args=[confirmation.offering_id]),
                detail=str(confirmation.offering),
                level="warning",
            )
        )
    for challenge in Challenge.objects.filter(
        project__batch__offering__semester=semester, status="UNRESOLVED"
    ).select_related(
        "review",
        "project__batch__offering__year",
        "project__batch__offering__branch",
        "project__batch__offering__section",
    ):
        batch = challenge.project.batch
        if not challenge.resolution_deadline or challenge.resolution_deadline < now:
            items.append(
                _item(
                    "Set resolution deadline"
                    if not challenge.resolution_deadline
                    else "Follow up overdue milestone/TRL issue",
                    reverse("disputes:detail", args=[challenge.pk]),
                    detail=f"{challenge.review} · {batch.offering} · Batch {batch.number}",
                    level="danger",
                    deadline=challenge.resolution_deadline,
                )
            )
    from apps.batches.models import SectionOffering
    from apps.reviews.services import review_problems

    open_reviews = list(semester.reviews.exclude(status="COMPLETED").order_by("number"))
    held = {}  # Section -> reviews it holds up: an unpublished review cannot reach unfinished Batches
    published = set()
    for review in open_reviews:
        published.update((review.pk, pk) for pk in review.publications.values_list("offering_id", flat=True))
    for offering in (
        SectionOffering.objects.filter(semester=semester, formation_status="OPEN", mentor_assignments__active=True)
        .distinct()
        .select_related("year", "branch", "section")
    ):
        held[offering.pk] = [r.number for r in open_reviews if (r.pk, offering.pk) not in published]
        blocks = held[offering.pk]
        items.append(
            _item(
                "Finalise Batches",
                reverse("batches:board", args=[offering.pk]),
                detail=" · ".join(
                    filter(
                        None,
                        [
                            str(offering),
                            f"holds up Review {', '.join(map(str, blocks))}" if blocks else "",
                        ],
                    )
                ),
                level="danger" if blocks else "warning",
                key=f"formation:{offering.pk}",
            )
        )
    for review in open_reviews:
        prefix = f"{review}: "
        setup = [p.removeprefix(prefix) for p in review_problems(review)] if review.is_configurable else []
        if setup:
            items.append(
                _item(
                    f"Finish {review} set-up",
                    reverse("reviews:detail", args=[review.pk]),
                    detail=setup[0] + (f" (+{len(setup) - 1} more)" if len(setup) > 1 else ""),
                    level="warning",
                    key=f"review-setup:{review.pk}",
                )
            )
    from apps.dashboard import overview

    for state in overview.batch_states(semester, now):
        # A decision still waiting after seven active days (paused time excluded) needs the Head's follow-up.
        if state.state != overview.AWAITING or not state.since or now - state.since < datetime.timedelta(
            days=overview.FOLLOW_UP_DAYS
        ):
            continue
        batch = state.batch
        mentor = state.mentor.full_name if state.mentor else "No Mentor assigned"
        items.append(
            _item(
                "Follow up a waiting decision",
                _project_link(batch.project.pk, "milestones"),
                detail=(
                    f"{batch.offering} · Batch {batch.number} · {state.reason} · Mentor {mentor} · "
                    f"waiting {(now - state.since).days} days"
                ),
                level="warning",
                key=f"follow-up:{state.extra.get('submission') or batch.pk}",
                since=state.since,
            )
        )
    for review in open_reviews:
        for offering in ready_sections(review):
            items.append(
                _item(
                    f"Publish {review} schedule",
                    reverse("reviews:detail", args=[review.pk]) + f"?tab=sections&sec={offering.pk}#sec-{offering.pk}",
                    detail=str(offering),
                    level="success",
                )
            )
        if review.status == "CONFIGURATION":
            continue
        for row in result_readiness(review):
            if row["release"]:
                continue
            offering = row["offering"]
            if not row["problems"]:
                items.append(
                    _item(
                        f"Release {review} results",
                        reverse("results:release")
                        + f"?review={review.pk}&year={offering.year_id}"
                        + (f"&branch={offering.branch_id}" if offering.branch_id else "")
                        + f"&sec={offering.section_id}",
                        detail=str(offering),
                        level="success",
                    )
                )
            elif row["published"] and review.evaluation_deadline and review.evaluation_deadline < now:
                pending = [p for p in row["problems"] if "evaluation" in p]
                if pending:
                    items.append(
                        _due(
                            f"{review}: follow up missing evaluations",
                            reverse("evaluations:progress", args=[review.pk]),
                            review.evaluation_deadline,
                            now,
                            f"{offering} · {' '.join(pending)}",
                            key=f"evaluations-late:{review.pk}:{offering.pk}",
                        )
                    )
    return items


def _attention(user, role, semester, now):
    items = []
    if role == roles.ADMIN:
        items.extend(_admin_attention(user, semester, now))
    if semester is not None:
        if role == roles.HEAD:
            items.extend(_head_attention(semester, now))
        if role == roles.MENTOR:
            items.extend(_mentor_reviews(user, semester, now))
            items.extend(_workspace_questions(user, semester, now))
        if role in (roles.MENTOR, roles.STUDENT):
            items.extend(_project_attention(user, role, semester, now))
        if role in (roles.MENTOR, roles.REVIEWER):
            for row in my_worklist(user):
                evaluation = row["evaluation"]
                if (
                    row["kind"] != role
                    or row["review"].semester_id != semester.pk
                    or (role == roles.REVIEWER and not row["review"].reviewer_evaluates)
                    or (evaluation and evaluation.status == "SUBMITTED")
                ):
                    continue
                from apps.reviews.scheduling import batch_session

                # Same rule as scheduling.marking_closed, reading the session once: marks open when it starts.
                session = batch_session(row["review"], row["batch"])
                if session is None or timezone.make_aware(
                    datetime.datetime.combine(session.date, session.start_time)
                ) > now:
                    continue  # no session, or a future one: never an editable evaluation
                on_review_day = session.date == timezone.localdate(now)
                deadline = deadline_for(row["review"], evaluation)
                action = "correct" if evaluation and evaluation.status == "REOPENED" else "submit"
                if deadline and deadline < now:
                    action = "request more time for"
                item = _due(
                    f"{row['review']}: {action} evaluation",
                    reverse("evaluations:form", args=[row["review"].pk, row["batch"].pk, row["kind"].lower()]),
                    deadline,
                    now,
                    f"{row['batch'].offering} · Batch {row['batch'].number}",
                )
                item["today"] = on_review_day
                items.append(item)
            challenges = Challenge.objects.filter(project__batch__offering__semester=semester, status="UNRESOLVED")
            if role == roles.REVIEWER:
                assignments = ReviewerAssignment.objects.filter(
                    review_id=OuterRef("review_id"), batch_id=OuterRef("project__batch_id"), reviewer__user=user
                )
                challenges = challenges.filter(Exists(assignments))
            else:
                challenges = challenges.filter(
                    project__batch__mentor_assignment__faculty__user=user,
                    project__batch__mentor_assignment__active=True,
                )
            for challenge in challenges.select_related(
                "project__batch__offering__year",
                "project__batch__offering__branch",
                "project__batch__offering__section",
                "review",
            ):
                items.append(
                    _due(
                        f"{challenge.review}: resolve milestone/TRL issue",
                        reverse("disputes:detail", args=[challenge.pk]),
                        challenge.resolution_deadline,
                        now,
                        f"{challenge.project.batch.offering} · Batch {challenge.project.batch.number}",
                    )
                )
    if role == roles.MENTOR:
        from apps.achievements.services import active_verifier_q, queue_for

        queue = queue_for(user).filter(active_verifier_q(), verifier__user=user)
        for achievement in queue.select_related("submitted_by"):
            items.append(
                _item(
                    f"Verify: {achievement.title}",
                    # Verifying returns to the dashboard the task was opened from.
                    reverse("achievements:detail", args=[achievement.pk]) + "?next=%2F",
                    detail=f"{achievement.submitted_by.full_name} · {achievement.get_kind_display()}",
                    level="warning",
                )
            )
    return items


def _events(user, role, semester, now):
    if semester is None:
        return []
    today = timezone.localdate(now)
    qs = ReviewSession.objects.filter(
        review__semester=semester,
        status="SCHEDULED",
        date__gte=today,
        date__lte=today + datetime.timedelta(days=7),
        review__publications__offering=F("offering"),
    ).exclude(review__status="COMPLETED")
    if role == roles.REVIEWER:
        assigned = ReviewerAssignment.objects.filter(
            review_id=OuterRef("review_id"), batch__review_sessions=OuterRef("pk"), reviewer__user=user
        )
        qs = qs.filter(Exists(assigned))
    elif role in (roles.MENTOR, roles.STUDENT):
        batches = Batch.objects.filter(review_sessions=OuterRef("pk"))
        if role == roles.MENTOR:
            batches = batches.filter(mentor_assignment__active=True, mentor_assignment__faculty__user=user)
        else:
            batches = batches.filter(members__enrollment__student__user=user)
        qs = qs.filter(Exists(batches))
    elif role not in (roles.ADMIN, roles.HEAD):
        return []
    project_links = {}
    session_batches = {}
    if role not in (roles.ADMIN, roles.HEAD):
        attendance = SessionBatch.objects.filter(session__in=qs)
        if role == roles.MENTOR:
            attendance = attendance.filter(
                batch__mentor_assignment__active=True, batch__mentor_assignment__faculty__user=user
            )
        elif role == roles.REVIEWER:
            attendance = attendance.filter(
                batch__reviewer_assignments__review=F("session__review"),
                batch__reviewer_assignments__reviewer__user=user,
            )
        else:
            attendance = attendance.filter(batch__members__enrollment__student__user=user)
        for session_id, project_id, number in attendance.order_by("batch__number").values_list(
            "session_id", "batch__project__pk", "batch__number"
        ):
            session_batches.setdefault(session_id, set()).add(number)
            if project_id:
                project_links.setdefault(session_id, project_id)
    items = []
    for session in (
        qs.select_related("review", "venue", "offering__year", "offering__branch", "offering__section")
        .distinct()
        .order_by("date", "start_time")
    ):
        end = timezone.make_aware(datetime.datetime.combine(session.date, session.end_time))
        if end <= now:
            continue
        start = timezone.make_aware(datetime.datetime.combine(session.date, session.start_time))
        link = reverse("reviews:sessions") + f"?review={session.review_id}&section={session.offering_id}"
        if role not in (roles.ADMIN, roles.HEAD):
            project_id = project_links.get(session.pk)
            link = _project_link(project_id, "reviews") if project_id else reverse("projects:list")
        items.append(
            _item(
                f"{session.review} · {session.offering}",
                link,
                detail=" · ".join(
                    filter(
                        None,
                        [
                            _date(start),
                            "Batch " + ", ".join(map(str, sorted(session_batches[session.pk])))
                            if session.pk in session_batches
                            else "",
                            str(session.venue),
                        ],
                    )
                ),
                deadline=start,
            )
        )
    return items


def _natural(text):
    """Sort "Batch 2" before "Batch 10"."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part.lower()) for part in re.split(r"(\d+)", text)]


def urgency(item, now):
    """0 blocks today's work, 1 overdue, 2 due today, 3 the rest."""
    deadline = item["deadline"]
    if deadline is None and item["level"] == "danger":
        return 0
    if deadline is not None and deadline < now:
        return 1
    if deadline is not None and timezone.localtime(deadline).date() <= timezone.localtime(now).date():
        return 2
    if item.get("today"):  # review day: that day's evaluations rise without changing the navigation
        return 2
    return 3


def tasks(user, role, semester=None, now=None):
    """Every open task for the selected role, once each, most urgent first.

    The dashboard and Updates show the same list; each applies its own display limit afterwards.
    Blockers first, then overdue work, work due today and the rest. Within a group the nearest
    deadline or the longest wait comes first, then Section and Batch order.
    """
    now = now or timezone.now()
    semester = active_semester() if semester is None else semester
    unique = {}
    for item in _attention(user, role, semester, now):
        unique.setdefault(item["key"], item)
    far = now + datetime.timedelta(days=3650)
    return sorted(
        unique.values(),
        key=lambda i: (urgency(i, now), i["deadline"] or i["since"] or far, _natural(i["detail"]), i["title"]),
    )


def feed(user, role):
    now = timezone.now()
    semester = active_semester()
    attention = tasks(user, role, semester, now)
    visible = announcements.visible_to(user)
    # The modal follows the selected role, even when this account holds others.
    if role not in (roles.ADMIN, roles.HEAD):
        audience = Q(targets__kind="ALL")
        if role == roles.REVIEWER:
            audience |= Q(targets__kind="REVIEWERS")
        elif role == roles.MENTOR:
            assigned = MentorAssignment.objects.filter(active=True, faculty__user=user)
            audience |= Q(targets__kind="MENTORS")
            audience |= Q(targets__kind="SECTION", targets__offering__in=assigned.values("offering"))
            audience |= Q(targets__kind="BRANCH", targets__branch__in=assigned.values("offering__branch"))
        elif role == roles.STUDENT:
            student = getattr(user, "student", None)
            if student is not None:
                audience |= Q(targets__kind="BRANCH", targets__branch=student.branch)
                enrolled = student.enrollments.current().values("offering")
                audience |= Q(targets__kind="SECTION", targets__offering__in=enrolled)
        visible = visible.filter(audience).distinct()
    visible = announcements.with_read_flag(visible, user)
    unread = visible.filter(is_read=False)
    chosen = unread if unread.exists() else visible.filter(created_at__gte=now - datetime.timedelta(days=7))
    groups = [
        {
            "key": "attention",
            "title": "Needs attention",
            "icon": "alert-circle",
            "link": reverse("dashboard:home"),
            "items": attention,
        },
        {
            "key": "events",
            "title": "Coming up",
            "icon": "calendar-event",
            "link": reverse("reviews:sessions") if role in (roles.ADMIN, roles.HEAD) else reverse("dashboard:home"),
            "items": _events(user, role, semester, now),
        },
        {
            "key": "announcements",
            "title": "Announcements",
            "icon": "speakerphone",
            "link": reverse("announcements:list"),
            "items": [
                _item(
                    a.title,
                    reverse("announcements:detail", args=[a.pk]),
                    detail=f"{'Unread · ' if not a.is_read else ''}Posted {timezone.localtime(a.created_at):%d %b}",
                )
                for a in chosen[:MAX_ITEMS]
            ],
            "count": chosen.count(),
        },
    ]
    seen = set()
    for group in groups:
        unique = []
        for item in group["items"]:
            key = (item["title"], item["link"], item["detail"])
            if key not in seen:
                seen.add(key)
                unique.append({k: v for k, v in item.items() if k not in ("deadline", "key", "since")})
        group["items"] = unique
        group.setdefault("count", len(unique))
    sizes = [min(2, len(g["items"])) for g in groups]
    remaining = MAX_ITEMS - sum(sizes)
    for index, group in enumerate(groups):
        extra = min(remaining, len(group["items"]) - sizes[index])
        sizes[index] += extra
        remaining -= extra
    for group, size in zip(groups, sizes, strict=True):
        group["items"] = group["items"][:size]
    return {"role": role, "role_label": roles.LABELS.get(role, ""), "groups": groups}
