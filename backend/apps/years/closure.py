from django.core.paginator import Paginator
from django.db.models import Count

from apps.batches.models import BatchMember
from apps.disputes.models import Challenge
from apps.notifications.models import Notification
from apps.projects.models import Project
from apps.rankings import services as rankings
from apps.results.services import release_status

from .services import closure_settings_problems, closure_warnings


def dashboard(semester, params):
    projects = Project.objects.filter(batch__offering__semester=semester)
    counts = dict(projects.values("status").annotate(total=Count("pk")).order_by().values_list("status", "total"))
    total = sum(counts.values())
    completed = counts.get(Project.Status.COMPLETED, 0)
    incomplete = counts.get(Project.Status.INCOMPLETE, 0)
    pending = total - completed - incomplete
    project_counts = {"all": total, "pending": pending, "completed": completed, "incomplete": incomplete}
    reviews = release_status(semester)
    disputes = list(
        Challenge.objects.filter(project__in=projects, status=Challenge.Status.UNRESOLVED).select_related(
            "review",
            "project__batch__offering__year",
            "project__batch__offering__branch",
            "project__batch__offering__section",
        )
    )
    problems = closure_settings_problems(semester)
    default = "pending" if pending else "incomplete" if incomplete else "all"
    filter_name = params.get("projects", default)
    if filter_name not in project_counts:
        filter_name = default
    if filter_name == "pending":
        projects = projects.exclude(status__in=Project.CLOSED_STATUSES)
    elif filter_name != "all":
        projects = projects.filter(status=filter_name.upper())
    selected = (
        projects.select_related(
            "batch__offering__year",
            "batch__offering__branch",
            "batch__offering__section",
            "batch__mentor_assignment__faculty__user",
            "final_submission",
        )
        .order_by("batch__offering_id", "batch__number")
    )
    preview = rankings.compute(semester)
    return {
        "project_counts": project_counts,
        "project_filter": filter_name,
        "page": Paginator(selected, 30).get_page(params.get("page")),
        "querystring": f"projects={filter_name}",
        "review_releases": reviews,
        "disputes": disputes,
        "settings_problems": problems,
        "warnings": closure_warnings(semester),
        "has_blockers": bool(pending or disputes or problems or any(review["missing"] for review in reviews)),
        "ranking": preview,
        "student_preview": preview.students[:5],
        "batch_preview": preview.batches[:5],
    }


def notify_students(semester, ranking):
    ranks = {(row.student.pk, row.batch.pk): row for row in ranking.students}
    members = BatchMember.objects.filter(batch__offering__semester=semester).values_list(
        "enrollment__student_id", "enrollment__student__user_id", "batch_id", "batch__project__status"
    )
    title = f"{semester.label} project result · {semester.academic_year.name}"
    notices = []
    for student_id, user_id, batch_id, outcome in members:
        message = f"{Project.Status(outcome).label}."
        ranked = ranks.get((student_id, batch_id))
        if ranked is not None:
            message += f" Score {ranked.score}, rank {ranked.rank}."
        notices.append(
            Notification(
                user_id=user_id,
                notification_type="semester.final_outcome",
                title=title,
                message=message,
                related_entity_type=semester._meta.label_lower,
                related_entity_id=semester.pk,
            )
        )
    Notification.objects.bulk_create(notices)
