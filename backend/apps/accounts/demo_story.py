"""The walkthrough: IV CSE Section II halfway through the semester, and Review 1 for a few other Sections.

Everything goes through the normal services, each step at the moment it would really have happened (see
``demo_clock``), so the pages show honest dates: on time, late, waiting three days. Development only.
"""

import random

from django.db import transaction

from apps.academics.models import Faculty, ProjectDomain
from apps.accounts.models import User
from apps.batches import services as batches
from apps.batches.models import BatchMember, SectionOffering
from apps.core import roles
from apps.evaluations import services as evaluations
from apps.evaluations.models import Evaluation
from apps.projects import deliverables, problem
from apps.projects import services as projects
from apps.projects.models import Project
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as reviews
from apps.reviews.models import RubricSection, Venue

from . import demo_clock as clock
from . import demo_workspace
from .demo_media import handed_in, revised, uploaded
from .demo_projects import REPEAT_PROFILE, REPEAT_SECTION, REPEATS, for_batch, light_profile
from .management.commands.create_demo_titles import TOPICS

DOCUMENTS = {
    1: ["Presentation slides"],
    2: ["Presentation slides", "Design document"],
    3: ["Presentation slides", "Demo video"],
}
REVIEW_ONE, REVIEW_ONE_DEADLINE = -21, -14  # days from today
REVIEW_TWO, REVIEW_TWO_DEADLINE = -2, 5
LATEST_HOUR = -6


def pick(rng, top, level):
    return max(0, min(top, round(top * min(1.0, level + rng.uniform(-0.12, 0.12)))))


def marks_for(evaluation, rng, strength, ability):
    """Marks for every criterion: group criteria follow the Batch, individual ones each student."""
    marks = {}
    for section in evaluation.rubric.sections.all():
        for c in section.criteria.all():
            if section.kind == RubricSection.Kind.GROUP:
                marks[(c.pk, None)] = pick(rng, c.max_marks, strength)
            else:
                for member in evaluations.members(evaluation.batch):
                    marks[(c.pk, member.pk)] = pick(rng, c.max_marks, ability[member.pk])
    return marks


def leader_of(batch):
    return (batch.leader or evaluations.members(batch)[0].enrollment.student).user


def mentor_of(batch):
    return batch.mentor_assignment.faculty.user


class Story:
    def __init__(self):
        self.rng = random.Random(2026)
        self.head = User.objects.filter(userrole__role__code=roles.HEAD).first()
        self.reviewer = Faculty.objects.get(employee_id="EMP1102")
        self.semester = self._semester()
        self.main = SectionOffering.objects.get(
            semester=self.semester, year__year_number=4, branch__code="CSE", section__code="II"
        )
        self.others = list(
            SectionOffering.objects.filter(semester=self.semester, batches__isnull=False)
            .exclude(pk=self.main.pk)
            .distinct()
            .select_related("year", "branch", "section")
            .order_by("year__year_number", "branch__code", "section__code")
        )
        self.repeats = next(
            (o for o in self.others if (o.year.year_number, o.branch.code, o.section.code) == REPEAT_SECTION), None
        )
        # Review 1 also runs in the five IV Year CSE and ECE Sections next to it, with or without --full.
        self.reviewed = [
            o
            for o in self.others
            if o.year.year_number == 4 and o.branch.code in ("CSE", "ECE") and o.section.code in ("I", "II", "III")
        ]

    def members(self, batch):
        return [m.enrollment.student for m in evaluations.members(batch)]

    def mentor(self, batch):
        return mentor_of(batch)

    def _semester(self):
        from apps.years.models import SemesterProject

        return SemesterProject.objects.get(academic_year__status="ACTIVE", semester_no=1)

    def day(self, offset, hour=10, minute=0):
        return clock.moment(clock.day(offset), hour, minute)

    def due(self, sequence_no):
        return (clock.milestone_due(sequence_no) - clock.anchor()).days

    # ------------------------------------------------------------------ build

    def build(self):
        self.main_batches = list(self.main.batches.select_related("project", "mentor_assignment__faculty__user"))
        if len(self.main_batches) != 4:
            raise ValueError(f"{self.main} should have 4 Batches, has {len(self.main_batches)}.")
        self.ability = {
            m.pk: min(0.98, max(0.35, self._strength(b) + self.rng.uniform(-0.12, 0.1)))
            for b in self.main_batches + [b for o in self.reviewed for b in o.batches.all()]
            for m in evaluations.members(b)
        }
        steps = []
        steps += self._formation_steps()
        steps += self._definition_steps()
        steps += self._milestone_steps()
        steps += self._review_one_steps()
        steps += self._review_two_steps()
        steps += self._project_hour_steps()
        steps += self._trl_steps()
        steps += self._light_hour_steps()
        steps += self._community_steps()
        steps += self._reminder_steps()
        steps += demo_workspace.steps(self.head, self.semester, {b.number: b for b in self.main_batches})
        steps.sort(key=lambda step: step[0])
        for when, label, action in steps:
            with clock.at(when), transaction.atomic():
                try:
                    action()
                except Exception as exc:  # name the step that failed; the command rolls everything back
                    raise RuntimeError(f"{label} at {when:%d %b %H:%M}: {exc}") from exc
        self._sign_ins()
        self._today()

    def _strength(self, batch):
        dossier = for_batch(batch.number) if batch.offering_id == self.main.pk else None
        if dossier:
            return dossier["strength"]
        return 0.6 + 0.1 * ((batch.number * 7 + batch.offering_id) % 4)

    # -------------------------------------------------------------- formation

    def _formation_steps(self):
        def confirm():
            for offering in [self.main, *self.others]:
                offering.refresh_from_db()
                if offering.formation_status != "OPEN":
                    continue
                for assignment in offering.mentor_assignments.filter(active=True).select_related("faculty__user"):
                    if batches.confirm_formation(assignment.faculty.user, offering):
                        break

        return [(self.day(clock.SEMESTER_START + 3), "Confirm Batch formation", confirm)]

    # ------------------------------------------------------- problem and profile

    def _definition_steps(self):
        domains = {d.code: d for d in ProjectDomain.objects.all()}

        def main_projects():
            for batch in self.main_batches:
                d = for_batch(batch.number)
                mentor, project = mentor_of(batch), batch.project
                projects.define(mentor, project, {k: v for k, v in d["definition"].items() if v})
                profile = dict(d["profile"])
                if "domain" in profile:
                    profile["domain"] = domains.get(profile["domain"])
                projects.update_profile(leader_of(batch), project, profile)

        def other_projects():
            for offering in self.others:
                code = offering.branch.code if offering.branch_id else "CSE"
                pool = [t for t in TOPICS.get(code, TOPICS["CSE"]) if t not in LOOKALIKES]
                random.Random(offering.pk).shuffle(pool)
                for batch in offering.batches.select_related("project", "mentor_assignment__faculty__user"):
                    project = batch.project
                    if project.title:
                        continue
                    if offering == self.repeats and batch.number == 1:  # the approved repeat of Batch 1's idea
                        projects.define(mentor_of(batch), project, REPEATS[1])
                        profile = dict(REPEAT_PROFILE, domain=domains.get(REPEAT_PROFILE["domain"]))
                        projects.update_profile(mentor_of(batch), project, profile)
                        continue
                    title = pool[(batch.number - 1) % len(pool)]
                    profile = light_profile(title, code, batch.number + offering.pk)
                    projects.define(mentor_of(batch), project, {"title": title, **profile["brief"]})
                    projects.update_profile(
                        mentor_of(batch),
                        project,
                        {
                            "project_type": profile["project_type"],
                            "domain": domains.get(profile["domain"]),
                            "technologies": profile["technologies"],
                            "keywords": profile["keywords"],
                        },
                    )

        def sent_repeat():  # the repeat still with its Mentor
            batch = self.repeats.batches.select_related("project").get(number=2)
            leader = leader_of(batch)
            problem.start_revision(leader, batch.project)
            problem.save_draft(leader, batch.project, REPEATS[2])
            problem.submit(leader, batch.project)

        start = clock.SEMESTER_START
        steps = [
            (self.day(start + 5, 11), "Define the walkthrough problems", main_projects),
            (self.day(start + 6, 11), "Define the other Sections' problems", other_projects),
        ]
        if self.repeats is not None:
            steps.append((self.day(-1, 15), "Send a repeat of Batch 1's idea", sent_repeat))
        return steps

    # ------------------------------------------------------------- milestones

    # Batch number -> the milestones approved (on time unless listed as late or returned once first), and the
    # open one: (milestone, day sent) awaiting the Mentor, or (milestone, day sent, day returned). Days count from
    # today. Batch 4 has no open submission: its M5 is simply overdue.
    PLANS = {
        1: {"approved": [1, 2, 3, 4, 5], "awaiting": (6, -1)},  # early: M6 is due in twelve days
        2: {"approved": [1, 2, 3, 4], "awaiting": (5, -5)},  # waiting for the Mentor for five days
        3: {"approved": [1, 2, 3, 4], "returned_once": [2], "returned": (5, -6, -4)},  # sent back, not resubmitted
        4: {"approved": [1, 2, 3, 4], "late": [4]},  # M5 not submitted: two days overdue
    }

    def _milestone_steps(self):
        steps = []
        for batch in self.main_batches:
            plan = self.PLANS[batch.number]
            for seq in plan["approved"]:
                due = self.due(seq)
                if seq in plan.get("late", []):
                    steps.append((self.day(due + 3, 16), f"B{batch.number} M{seq} late", self._submit(batch, seq)))
                    steps.append((self.day(due + 4, 12), f"B{batch.number} M{seq} ok", self._approve(batch, seq)))
                elif seq in plan.get("returned_once", []):
                    steps.append((self.day(due - 4, 18), f"B{batch.number} M{seq} v1", self._submit(batch, seq)))
                    steps.append(
                        (self.day(due - 3, 11), f"B{batch.number} M{seq} back", self._return(batch, seq, earlier=True))
                    )
                    steps.append((self.day(due - 1, 20), f"B{batch.number} M{seq} v2", self._submit(batch, seq)))
                    steps.append((self.day(due, 12), f"B{batch.number} M{seq} ok", self._approve(batch, seq)))
                else:
                    steps.append((self.day(due - 2, 19), f"B{batch.number} M{seq} sent", self._submit(batch, seq)))
                    steps.append((self.day(due - 1, 12), f"B{batch.number} M{seq} ok", self._approve(batch, seq)))
            if "awaiting" in plan:
                seq, sent = plan["awaiting"]
                steps.append((self.day(sent, 17), f"B{batch.number} M{seq} sent", self._submit(batch, seq)))
            if "returned" in plan:
                seq, sent, back = plan["returned"]
                steps.append((self.day(sent, 17), f"B{batch.number} M{seq} sent", self._submit(batch, seq)))
                steps.append((self.day(back, 12), f"B{batch.number} M{seq} back", self._return(batch, seq)))
        research = next(b for b in self.main_batches if b.number == 4)
        steps.append((self.day(-1, 16), "Guidance for the overdue milestone", self._guidance(research, 5)))
        # The other Sections are steady: most Batches are through M5 on time, a few are two days late with it.
        resent = self._resent_batch()
        for offering in self.others:
            for batch in offering.batches.all():
                with_files = offering in self.reviewed
                for seq in range(1, self._light_last(batch) + 1):
                    due = self.due(seq)
                    if batch == resent and seq == RESENT_MILESTONE:
                        steps += self._resent_steps(offering, batch, seq, due)
                        continue
                    step = self._light(batch, seq, with_files)
                    steps.append((self.day(due - 2, 18), f"{offering} B{batch.number} M{seq}", step))
        return steps

    def _row(self, batch, seq):
        project = Project.objects.get(pk=batch.project.pk)
        return next(r for r in projects.milestone_rows(project) if r.definition.sequence_no == seq)

    def _submit(self, batch, seq):
        def run():
            row = self._row(batch, seq)
            leader = leader_of(batch)
            for requirement in row.definition.requirements.order_by("sequence_no"):
                deliverables.save_item(
                    leader, row, requirement.pk, revision=None, **handed_in(row.project, requirement)
                )
            deliverables.submit_version(leader, row)

        return run

    def _latest(self, batch, seq):
        return self._row(batch, seq).submissions.order_by("-version_no").first()

    def _approve(self, batch, seq):
        def run():
            submission = self._latest(batch, seq)
            outcomes = {
                item.requirement_id: {"outcome": deliverables.ACCEPTED, "feedback": ACCEPT_NOTES[seq % 3]}
                for item in submission.items.all()
            }
            deliverables.decide(mentor_of(batch), submission, "approve", outcomes=outcomes)

        return run

    def _light_last(self, batch):
        """The last milestone a Batch in another Section has reached: M4, or M5 for most."""
        return 4 + ((batch.number + batch.offering_id) % 3 != 0)

    def _resent_batch(self):
        """Kumar's Batch in another Section, whose M5 came back once: its second version waits for him."""
        kumar = mentor_of(next(b for b in self.main_batches if b.number == 1))
        return next(
            (
                batch
                for offering in self.reviewed
                for batch in offering.batches.all()
                if mentor_of(batch) == kumar and self._light_last(batch) >= RESENT_MILESTONE
            ),
            None,
        )

    def _resent_steps(self, offering, batch, seq, due):
        name = f"{offering} B{batch.number} M{seq}"
        return [
            (self.day(due - 2, 18), f"{name} v1", self._submit(batch, seq)),
            (self.day(due - 1, 12), f"{name} back", self._return(batch, seq, note=RESENT_NOTE)),
            # Sent again yesterday evening, after Batch 1's M6, so it comes second in Kumar's queue.
            (self.day(-1, 19, 30), f"{name} v2", self._resend(batch, seq)),
        ]

    def _resend(self, batch, seq):
        """The Batch replaces each file the Mentor asked to change and sends the milestone again."""

        def run():
            row = self._row(batch, seq)
            leader = leader_of(batch)
            for requirement in row.definition.requirements.exclude(kind="URL").order_by("sequence_no"):
                deliverables.save_item(
                    leader, row, requirement.pk, revision=None, upload=revised(row.project, requirement.name)
                )
            deliverables.submit_version(leader, row)

        return run

    def _return(self, batch, seq, earlier=False, note=None):
        def run():
            submission = self._latest(batch, seq)
            text = note or RETURN_NOTES[(seq, earlier)]
            outcomes = {
                item.requirement_id: {"outcome": deliverables.CORRECTION, "feedback": text}
                for item in submission.items.all()
            }
            deliverables.decide(mentor_of(batch), submission, "return", outcomes=outcomes, reason=text)

        return run

    def _guidance(self, batch, seq):
        def run():
            deliverables.save_guidance(
                mentor_of(batch),
                self._row(batch, seq),
                "Send what you have by Friday: the scraper and the two trained models are enough for M5. "
                "Book the GPU slot with the lab in-charge today, and label the remaining claims in pairs.",
            )

        return run

    def _light(self, batch, seq, with_files):
        """A steady Batch in another Section. Without files (the large cohort) the Mentor records an exception."""

        def run():
            row = self._row(batch, seq)
            if row.is_approved:
                return
            if not with_files:
                projects.approve_milestone(mentor_of(batch), row, exception_reason="Checked in the lab.")
                return
            leader = leader_of(batch)
            requirements = list(row.definition.requirements.order_by("sequence_no"))
            for requirement in requirements:
                deliverables.save_item(
                    leader, row, requirement.pk, revision=None, **handed_in(row.project, requirement)
                )
            if not requirements:
                projects.approve_milestone(mentor_of(batch), row)
                return
            submission = deliverables.submit_version(leader, row)
            outcomes = {
                i.requirement_id: {"outcome": deliverables.ACCEPTED, "feedback": ""} for i in submission.items.all()
            }
            deliverables.decide(mentor_of(batch), submission, "approve", outcomes=outcomes)

        return run

    # ---------------------------------------------------------------- reviews

    def _setup_review(self, review, deadline):
        reviews.update_settings(
            self.head,
            review,
            mentor_score_max=review.mentor_score_max,
            reviewer_score_max=review.reviewer_score_max,
            rubric_mode=review.rubric_mode,
            deadline=clock.day(deadline),
            expected_trl=review.expected_trl,
            ranking_weight=review.ranking_weight,
        )
        if not review.documents.exists():
            reviews.save_documents(self.head, review, [(name, True) for name in DOCUMENTS[review.number]])

    def _venue(self):
        return Venue.objects.filter(name="Lab 3").first() or scheduling.save_venue(self.head, None, "Lab 3", 60)

    def _schedule(self, review, offering, offset):
        def run():
            all_batches = list(offering.batches.all())
            scheduling.save_session(
                self.head,
                review,
                offering,
                date=clock.day(offset),
                start_time=clock.moment(clock.day(offset)).time(),
                venue=self._venue(),
                batches=all_batches,
            )
            for batch in all_batches:
                scheduling.assign_reviewer(self.head, review, batch, self.reviewer)
            scheduling.publish(self.head, review, offering)

        return run

    def _upload(self, review, batch, names):
        def run():
            leader = leader_of(batch)
            for document in review.documents.filter(name__in=names):
                project = Project.objects.get(pk=batch.project.pk)
                evaluations.upload(leader, review, batch, document, uploaded(project, document.name, review.number))

        return run

    def _mark(self, review, batch, kind):
        def run():
            user = mentor_of(batch) if kind == Evaluation.Kind.MENTOR else self.reviewer.user
            evaluation = evaluations.get_or_start(user, review, batch, kind)
            people = evaluations.members(batch)
            absent = [people[-1].pk] if review.number == 1 and batch.number == 4 else []
            marks = marks_for(evaluation, self.rng, self._strength(batch), self.ability)
            evaluations.submit(user, evaluation, marks, absent)

        return run

    def _review(self, number):
        return self.semester.reviews.get(number=number)

    def _review_one_steps(self):
        review = self._review(1)
        steps = [
            (self.day(REVIEW_ONE - 14, 9), "Set up Review 1", lambda: self._setup_review(review, REVIEW_ONE_DEADLINE))
        ]
        sections = [(self.main, REVIEW_ONE)] + [(o, REVIEW_ONE + 1 + i) for i, o in enumerate(self.reviewed)]
        for offering, session in sections:
            steps.append(
                (
                    self.day(session - 7, 9, 30),
                    f"Publish Review 1 for {offering}",
                    self._schedule(review, offering, session),
                )
            )
            for batch in offering.batches.all():
                steps.append(
                    (self.day(session - 1, 20), f"Review 1 files {batch}", self._upload(review, batch, DOCUMENTS[1]))
                )
                for kind in (Evaluation.Kind.MENTOR, Evaluation.Kind.REVIEWER):
                    hour = 15 if kind == Evaluation.Kind.MENTOR else 17
                    steps.append(
                        (self.day(session + 1, hour), f"Review 1 {kind} {batch}", self._mark(review, batch, kind))
                    )
            steps.append(
                (self.day(REVIEW_ONE_DEADLINE, 18), f"Release Review 1 for {offering}", self._release(review, offering))
            )
        steps.append((self.day(REVIEW_ONE, 11), "Lock formation", scheduling.lock_started_formations))
        return steps

    def _release(self, review, offering):
        return lambda: results.release(self.head, review, offering)

    def _review_two_steps(self):
        review = self._review(2)
        steps = [
            (self.day(REVIEW_TWO - 10, 9), "Set up Review 2", lambda: self._setup_review(review, REVIEW_TWO_DEADLINE)),
            (self.day(REVIEW_TWO - 9, 9, 30), "Publish Review 2", self._schedule(review, self.main, REVIEW_TWO)),
        ]
        marked = {1: ("MENTOR", "REVIEWER"), 2: ("MENTOR",), 3: ("REVIEWER",), 4: ()}
        for batch in self.main_batches:
            names = DOCUMENTS[2] if batch.number != 4 else DOCUMENTS[2][:1]  # the Research Batch has no design yet
            steps.append(
                (self.day(REVIEW_TWO - 1, 21), f"Review 2 files B{batch.number}", self._upload(review, batch, names))
            )
            for kind in marked[batch.number]:
                hour = 15 if kind == "MENTOR" else 17
                steps.append(
                    (
                        self.day(REVIEW_TWO + 1, hour),
                        f"Review 2 {kind} B{batch.number}",
                        self._mark(review, batch, kind),
                    )
                )
        research = next(b for b in self.main_batches if b.number == 4)
        steps.append((self.day(REVIEW_TWO + 1, 18), "Reviewer challenges B4", self._challenge(review, research)))
        return steps

    def _challenge(self, review, batch):
        def run():
            from apps.disputes import services as disputes

            project = Project.objects.get(pk=batch.project.pk)
            m3 = project.semester.milestones.get(sequence_no=3)
            disputes.raise_challenge(self.reviewer.user, review, project, m3, 2)

        return run

    # ------------------------------------------------------------ project hours

    def _project_hour_steps(self):
        steps = []
        first, last = clock.SEMESTER_START + 7, LATEST_HOUR  # weekly
        weeks = sorted(range(last, first - 1, -7))
        for batch in self.main_batches:
            for week, offset in enumerate(weeks):
                steps.append(
                    (self.day(offset, 15, 30), f"Project hour B{batch.number} w{week}", self._hour(batch, week, offset))
                )
        return steps

    def _hour(self, batch, week, offset):
        def run():
            project = Project.objects.get(pk=batch.project.pk)
            seq = min(8, max(1, (offset - clock.SEMESTER_START) // clock.MILESTONE_GAP + 1))
            row = next(r for r in projects.milestone_rows(project) if r.definition.sequence_no == seq)
            members = [m.enrollment.student for m in evaluations.members(batch)]
            missing = set()
            if batch.number == 4 and week % 3 == 2:
                missing = {members[-1].pk}
            if batch.number == 3 and week == 5:
                missing = {members[0].pk}
            note = HOUR_NOTES[seq]
            d = for_batch(batch.number)
            blockers = d["risks"][week % len(d["risks"])] if batch.number >= 3 and week >= 4 else "None"
            filled = demo_workspace.hour(batch, project, mentor_of(batch)) if offset == LATEST_HOUR else {}
            projects.add_progress(
                mentor_of(batch),
                project,
                {
                    "work_completed": note[0].format(title=d["definition"]["title"]),
                    "pending_work": note[1],
                    "issues_blockers": blockers,
                    "next_action": note[2],
                    "attendance": "1",
                    "present": [s.pk for s in members if s.pk not in missing],
                    "milestones": [row.pk],
                    **filled,
                },
            )

        return run

    # -------------------------------------------------------------------- TRL

    def _trl_steps(self):
        steps = []
        for batch in self.main_batches:
            final = for_batch(batch.number)["trl"]
            for offset, level in ((REVIEW_ONE + 2, max(2, final - 1)), (-3, final)):
                steps.append((self.day(offset, 13), f"TRL B{batch.number}", self._trl(batch, level)))
        return steps

    def _light_hour_steps(self):
        """One project hour and a TRL for each Batch in the reviewed Sections, so no row says 'none yet'."""
        steps = []
        for offering in self.reviewed:
            for batch in offering.batches.all():
                level = 2 + (batch.number + offering.pk) % 3
                steps.append((self.day(REVIEW_ONE + 3, 12), f"TRL {batch}", self._trl(batch, level)))
                steps.append((self.day(-8 + batch.number, 14), f"Project hour {batch}", self._light_hour(batch)))
        return steps

    def _light_hour(self, batch):
        def run():
            project = Project.objects.get(pk=batch.project.pk)
            projects.add_progress(
                mentor_of(batch),
                project,
                {
                    "work_completed": f"Demo of the {project.title} prototype to the Mentor.",
                    "pending_work": "Integration and the implementation report.",
                    "issues_blockers": "None",
                    "next_action": "Close the open milestone first, then bring the test plan for M6.",
                },
            )

        return run

    def _trl(self, batch, level):
        return lambda: projects.set_trl(mentor_of(batch), Project.objects.get(pk=batch.project.pk), level)

    # ----------------------------------------------- announcements, resources, questions

    def _community_steps(self):
        from . import demo_community as community

        return community.steps(self)

    # -------------------------------------------------------------- reminders

    def _reminder_steps(self):
        """The Head and a Mentor nudge by hand in the days before; the scheduled reminders run today."""
        from apps.dashboard import remind

        product = next(b for b in self.main_batches if b.number == 2)
        hostel = next(b for b in self.main_batches if b.number == 3)

        def head():
            plan = remind.head_plan(self.semester, [product.mentor_assignment.faculty_id])
            remind.send(plan, [p.token for p in plan], "reminder.mentor")

        def mentor():
            plan = remind.mentor_plan(mentor_of(hostel), self.semester, [hostel.project.pk])
            remind.send(plan, [p.token for p in plan], "reminder.batch")

        return [(self.day(-2, 10), "Head reminds a Mentor", head), (self.day(-1, 16), "Mentor reminds a Batch", mentor)]

    def _sign_ins(self):
        """Seven students in eight have signed in, every Leader among them: they sent the work. New Student has not,
        because the walkthrough shows that first sign-in."""
        members = BatchMember.objects.filter(batch__offering__semester=self.semester)
        members = members.select_related("batch", "enrollment__student__user")
        users = []
        for n, member in enumerate(members.order_by("enrollment__student__roll_number")):
            student = member.enrollment.student
            if student.user.must_change_password or (n % 8 == 7 and student.pk != member.batch.leader_id):
                continue
            student.user.last_login = self.day(-1 - n % 9, 18)
            users.append(student.user)
        User.objects.bulk_update(users, ["last_login"], batch_size=500)

    def _today(self):
        from apps.evaluations.services import send_evaluation_reminders

        scheduling.lock_started_formations()
        deliverables.send_deliverable_reminders()
        send_evaluation_reminders()


# Topics too close to the walkthrough projects to appear in another Section.
LOOKALIKES = {
    "Fake News Detection Using NLP",
    "Resume Screening Assistant",
    "Hostel Complaint Management App",
    "Student Attendance Using Face Recognition",
    "Resume Ranking with NLP",
}
ACCEPT_NOTES = [
    "Clear and specific. Accepted.",
    "Good: the numbers match what you showed in the lab.",
    "Accepted. Keep the same level of detail in the next one.",
]
RETURN_NOTES = {
    (2, True): "Three sources is the minimum, and two of these are blog posts. Add one peer-reviewed source and "
    "say what you take from each.",
    (5, False): "The report lists modules but not what was tested. Add the escalation rules agreed with the warden "
    "and the result of the Wi-Fi routing test, then resubmit.",
}
# Kumar's Batch in IV CSE Section III: its M5 came back with this note, and the second version waits for him.
RESENT_MILESTONE = 5
RESENT_NOTE = (
    "Each module is listed, but not its state. Mark each one done, partly done or not started, and list the "
    "issues still open."
)
HOUR_NOTES = {
    1: (
        "Agreed who has the problem and what the {title} must change for them.",
        "Problem statement: success criteria with numbers.",
        "Put a target on every success criterion, then send M1 before the deadline.",
    ),
    2: (
        "Went through the sources each member read and what the Batch takes from each.",
        "Survey table and the gap paragraph.",
        "Replace the blog posts with peer-reviewed sources where you can; send M2.",
    ),
    3: (
        "Drew the system overview on the board and agreed who owns each component.",
        "Data model and the interfaces between components.",
        "Turn the board sketch into the overview figure and send M3.",
    ),
    4: (
        "Saw the first end-to-end run on sample data.",
        "The gaps found in the walkthrough.",
        "Record the walkthrough evidence for each feature before sending M4.",
    ),
    5: (
        "Modules integrated; looked at the first measurements together.",
        "The remaining module and its tests.",
        "Fill in the module table with real hours and send M5 by the deadline.",
    ),
    6: (
        "Reviewed the test plan; the first tests have results.",
        "Results for every test, including the failing ones.",
        "Keep the failing tests in the report and say what you will change.",
    ),
    7: ("Agreed the final report outline.", "Writing and proofreading.", "Share the draft a week before M7."),
    8: ("Final checks of the report and the source archive.", "Upload the final files.", "Submit."),
}
