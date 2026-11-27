import datetime
import random

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.academics.models import Faculty
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.core import roles
from apps.evaluations import services as evaluations
from apps.evaluations.models import Evaluation
from apps.projects import services as projects
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as reviews
from apps.reviews.models import RubricSection, Venue
from apps.submissions import services as submissions
from apps.years.models import AcademicYear

# Session date and evaluation deadline per review number.
SCHEDULE = {
    1: (datetime.date(2026, 9, 15), datetime.date(2026, 9, 22)),
    2: (datetime.date(2026, 9, 29), datetime.date(2026, 10, 3)),
    3: (datetime.date(2026, 10, 3), datetime.date(2026, 10, 4)),
}
DOCUMENTS = {
    1: ["Presentation slides"],
    2: ["Presentation slides", "Design document"],
    3: ["Presentation slides", "Demo video"],
}
PROBLEMS = {
    1: {
        "title": "Smart Irrigation Scheduler",
        "description": "Soil-moisture driven irrigation scheduling for the college garden.",
        "objectives": "1. Collect sensor data\n2. Schedule valves\n3. Water-usage dashboard",
        "scope": "",
    },
    2: {
        "title": "Campus Bus Tracker",
        "description": "Live location and arrival estimates for the college buses.",
        "objectives": "1. GPS units on buses\n2. Arrival estimates per stop\n3. Student mobile view",
        "scope": "Four routes; Android first.",
    },
    3: {
        "title": "Library Seat Finder",
        "description": "Shows free reading-room seats using desk occupancy sensors.",
        "objectives": "1. Occupancy sensing\n2. Seat map\n3. Usage reports for the librarian",
        "scope": "Main reading room, 120 seats.",
    },
    4: {
        "title": "Canteen Pre-order App",
        "description": "Order and pay for canteen meals ahead of the lunch break.",
        "objectives": "1. Menu and ordering\n2. Pickup slots\n3. Daily sales summary for the canteen",
        "scope": "Main canteen; UPI payments.",
    },
}
FINAL_TRL = {1: 7, 2: 6, 3: 5, 4: 6}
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
# Batch strength: how well each Batch does overall (0–1).
STRENGTH = {1: 0.88, 2: 0.74, 3: 0.62, 4: 0.80}


def _file(name):
    return SimpleUploadedFile(name, b"%PDF-1.4\n% APMS demo file\n", content_type="application/pdf")


def _pick(rng, top, level):
    return max(0, min(top, round(top * min(1.0, level + rng.uniform(-0.12, 0.12)))))


def _marks(evaluation, rng, strength, ability):
    marks = {}
    for section in evaluation.rubric.sections.all():
        for c in section.criteria.all():
            if section.kind == RubricSection.Kind.GROUP:
                marks[(c.pk, None)] = _pick(rng, c.max_marks, strength)
            else:
                for member in evaluations.members(evaluation.batch):
                    marks[(c.pk, member.pk)] = _pick(rng, c.max_marks, ability[member.pk])
    return marks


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
                m.pk: min(0.98, STRENGTH[b.number] + rng.uniform(-0.15, 0.12))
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
            values = PROBLEMS.get(batch.number)
            if values and not batch.project.title:
                projects.define(batch.mentor_assignment.faculty.user, batch.project, values)

    def _run_review(self, head, review, offering, all_batches, reviewer, rng, ability):
        session_date, deadline = SCHEDULE[review.number]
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
                name = document.name.lower().replace(" ", "-")
                evaluations.upload(leader, review, batch, document, _file(f"{name}.pdf"))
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
                evaluations.submit(user, evaluation, _marks(evaluation, rng, STRENGTH[batch.number], ability), absent)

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
        for row in projects.milestone_rows(project):
            if not row.is_approved and not row.is_last:
                projects.approve_milestone(mentor, row)
        projects.set_trl(mentor, project, FINAL_TRL[batch.number])
        leader = (batch.leader or evaluations.members(batch)[0].enrollment.student).user
        submission = submissions.submission_for(project)
        for item, _ in submissions.checklist(submission):
            submissions.upload(leader, project, item, _file(f"{item.item_name.lower().replace(' ', '-')}.pdf"))
        submissions.submit(leader, project)
        submissions.approve(mentor, project)
