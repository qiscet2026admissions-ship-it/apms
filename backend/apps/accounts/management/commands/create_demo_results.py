import datetime
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.academics.models import Faculty
from apps.accounts import demo_clock
from apps.accounts.demo_media import handed_in, uploaded
from apps.accounts.demo_projects import DOSSIERS, for_batch
from apps.accounts.demo_story import DOCUMENTS, marks_for
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.core import roles
from apps.evaluations import services as evaluations
from apps.evaluations.models import Evaluation
from apps.projects import deliverables
from apps.projects import services as projects
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as reviews
from apps.reviews.models import Venue
from apps.submissions import services as submissions
from apps.years.models import AcademicYear

# Session and evaluation deadline per review number, in days from today.
SCHEDULE = {1: (-60, -53), 2: (-40, -36), 3: (-20, -19)}
FINAL_TRL = {number: d["trl"] + 2 for number, d in ((d["batch"], d) for d in DOSSIERS.values())}
PROGRESS = [
    {
        "work_completed": "Requirements and literature survey done.",
        "pending_work": "System design.",
        "issues_blockers": "None",
        "next_action": "Draft the architecture for Review 2.",
    },
    {
        "work_completed": "Prototype working end to end.",
        "pending_work": "Testing and the final report.",
        "issues_blockers": "None",
        "next_action": "Record the demo video; finish the report.",
    },
]


def _strength(batch):
    dossier = for_batch(batch.number)
    return dossier["strength"] if dossier else 0.7


class Command(BaseCommand):
    help = "Run Reviews 1–3 to released results and complete every demo project (DEBUG only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is only for development (DEBUG=True).")
        year = AcademicYear.objects.filter(status="ACTIVE").first()
        if year is None:
            raise CommandError("Run create_demo_users and create_demo_semester first.")
        sem = year.semesters.get(semester_no=1)
        offering = SectionOffering.objects.filter(semester=sem, batches__isnull=False).distinct().first()
        if offering is None:
            raise CommandError("Form the demo Batches first (Form Batches as EMP1021F).")
        if Evaluation.objects.filter(review__semester=sem).exists():
            raise CommandError("Evaluations already exist for this semester; nothing changed.")

        head = Faculty.objects.filter(user__userrole__role__code=roles.HEAD).first().user
        reviewer = Faculty.objects.get(employee_id="EMP1102")
        rng = random.Random(2026)

        with transaction.atomic():
            self._prepare(head, sem, offering)
            all_batches = list(offering.batches.select_related("project", "mentor_assignment__faculty__user"))
            ability = {
                m.pk: min(0.98, _strength(b) + rng.uniform(-0.15, 0.12))
                for b in all_batches
                for m in evaluations.members(b)
            }
            for review in sem.reviews.order_by("number"):
                self._run_review(head, review, offering, all_batches, reviewer, rng, ability)
            scheduling.lock_started_formations()
            for batch in all_batches:
                self._finish(batch)

        self.stdout.write(
            self.style.SUCCESS(
                f"Reviews 1–3 released for {offering}; {len(all_batches)} projects completed. "
                "Semester I stays active so it can still be explored."
            )
        )

    def _prepare(self, head, sem, offering):
        """Final Batches and a problem for every project."""
        if offering.formation_status == "OPEN":
            for assignment in offering.mentor_assignments.filter(active=True).select_related("faculty__user"):
                if batches.confirm_formation(assignment.faculty.user, offering):
                    break
        offering.refresh_from_db()
        for batch in offering.batches.select_related("project", "mentor_assignment__faculty__user"):
            dossier = for_batch(batch.number)
            if dossier and not batch.project.title:
                values = {k: v for k, v in dossier["definition"].items() if v}
                projects.define(batch.mentor_assignment.faculty.user, batch.project, values)

    def _run_review(self, head, review, offering, all_batches, reviewer, rng, ability):
        session_date, deadline = (demo_clock.day(n) for n in SCHEDULE[review.number])
        far = timezone.localdate() + datetime.timedelta(days=30)  # open while marks go in
        reviews.update_settings(
            head,
            review,
            mentor_score_max=review.mentor_score_max,
            reviewer_score_max=review.reviewer_score_max,
            rubric_mode=review.rubric_mode,
            deadline=far,
            expected_trl=review.expected_trl,
            ranking_weight=review.ranking_weight,
        )
        if not review.documents.exists():
            reviews.save_documents(head, review, [(name, True) for name in DOCUMENTS[review.number]])
        venue = Venue.objects.filter(name="Lab 3").first() or scheduling.save_venue(head, None, "Lab 3", 60)
        if not review.sessions.filter(offering=offering).exists():
            scheduling.save_session(
                head,
                review,
                offering,
                date=session_date,
                start_time=datetime.time(10, 0),
                venue=venue,
                batches=all_batches,
            )
        for batch in all_batches:
            scheduling.assign_reviewer(head, review, batch, reviewer)
        if not review.is_published_for(offering.pk):
            scheduling.publish(head, review, offering)

        for batch in all_batches:
            leader = (batch.leader or evaluations.members(batch)[0].enrollment.student).user
            for document in review.documents.all():
                upload = uploaded(batch.project, document.name, review.number)
                evaluations.upload(leader, review, batch, document, upload)
            people = evaluations.members(batch)
            for kind, user in (
                (Evaluation.Kind.MENTOR, batch.mentor_assignment.faculty.user),
                (Evaluation.Kind.REVIEWER, reviewer.user),
            ):
                if kind == Evaluation.Kind.MENTOR and not review.mentor_evaluates:
                    continue
                if kind == Evaluation.Kind.REVIEWER and not review.reviewer_evaluates:
                    continue
                evaluation = evaluations.get_or_start(user, review, batch, kind)
                # One student misses Review 2; both evaluators record it.
                absent = [people[-1].pk] if review.number == 2 and batch.number == 2 else []
                evaluations.submit(user, evaluation, marks_for(evaluation, rng, _strength(batch), ability), absent)

        results.release(head, review, offering)
        # Back-date the deadline to when this review really closed.
        review.evaluation_deadline = timezone.make_aware(datetime.datetime.combine(deadline, datetime.time(23, 59)))
        review.save(update_fields=["evaluation_deadline"])

        if review.number in (1, 2):
            for batch in all_batches:
                mentor = batch.mentor_assignment.faculty.user
                projects.add_progress(mentor, batch.project, PROGRESS[review.number - 1])

    def _finish(self, batch):
        project, mentor = batch.project, batch.mentor_assignment.faculty.user
        leader = (batch.leader or evaluations.members(batch)[0].enrollment.student).user
        self._approve_milestones(mentor, leader, project)
        projects.set_trl(mentor, project, min(9, FINAL_TRL.get(batch.number, 6)))
        submission = submissions.submission_for(project)
        for item, _ in submissions.checklist(submission):
            submissions.upload(leader, project, item, uploaded(project, item.item_name))
        submissions.submit(leader, project)
        submissions.approve(mentor, project)

    def _approve_milestones(self, mentor, leader, project):
        """Accept the project notes where the milestone asks for a file, then approve in order."""
        while True:
            pending = next((row for row in projects.milestone_rows(project) if not row.is_approved), None)
            if pending is None:
                return
            requirements = list(pending.definition.requirements.order_by("sequence_no"))
            if not requirements:
                projects.approve_milestone(mentor, pending)
                continue
            for requirement in requirements:
                deliverables.save_item(
                    leader,
                    pending,
                    requirement.pk,
                    **handed_in(project, requirement),
                    revision=0,
                )
            submission = deliverables.submit_version(leader, pending)
            outcomes = {
                item.requirement_id: {"outcome": "ACCEPTED", "feedback": "Specific enough to accept."}
                for item in submission.items.all()
            }
            deliverables.decide(mentor, submission, "approve", outcomes=outcomes)
