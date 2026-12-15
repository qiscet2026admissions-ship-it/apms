from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.academics.models import Branch, Faculty, Section
from apps.accounts.models import User
from apps.batches import services as batches
from apps.batches.models import MentorAssignment, StudentEnrollment
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.years.models import SemesterProject

SIZE = 5  # students per demo Batch
MENTORS_PER_SECTION = 2


class Command(BaseCommand):
    help = (
        "Give every Section of the active Semester I two Mentors (if it has none) and form its students into "
        "Batches of 5, through the normal services. Sections that already have Batches are left alone (DEBUG only)."
    )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is only for development (DEBUG=True).")
        head = User.objects.filter(userrole__role__code=roles.HEAD).first()
        semester = SemesterProject.objects.filter(academic_year__status="ACTIVE", semester_no=1).first()
        if head is None or semester is None:
            raise CommandError("Run create_demo_users and create_demo_semester first.")

        mentors = list(
            Faculty.objects.filter(status="ACTIVE", user__userrole__role__code=roles.MENTOR).select_related(
                "user", "department"
            )
        )
        load = Counter(
            MentorAssignment.objects.filter(offering__semester=semester, active=True).values_list(
                "faculty_id", flat=True
            )
        )
        branches, sections = Branch.objects.in_bulk(), Section.objects.in_bulk()
        made_sections = made_batches = skipped = 0
        for year, branch_id, section_id, _n in batches.cohorts(semester):
            offering = batches.offering_for(semester, year, branches.get(branch_id), sections[section_id])
            if offering.batches.exists() or offering.formation_status != "OPEN":
                skipped += 1
                continue
            assigned = list(offering.mentor_assignments.filter(active=True).select_related("faculty__user"))
            if not assigned:
                own = (
                    [f for f in mentors if f.department_id == offering.branch.department_id]
                    if offering.branch_id
                    else mentors
                ) or mentors
                for faculty in sorted(own, key=lambda f: (load[f.pk], f.user.full_name))[:MENTORS_PER_SECTION]:
                    assigned.append(
                        batches.assign_mentor(head, semester, year, offering.branch, offering.section, faculty)
                    )
                    load[faculty.pk] += 1
            batches.sync_enrollments(offering)
            eligible = list(
                offering.enrollments.filter(eligibility=StudentEnrollment.Eligibility.ELIGIBLE, membership=None)
                .select_related("student")
                .order_by("student__roll_number")
            )
            groups = [eligible[i : i + SIZE] for i in range(0, len(eligible), SIZE)]
            if len(groups) > 1 and len(groups[-1]) < batches.MIN_SIZE:
                groups[-2].extend(groups.pop())  # never leave a one-student Batch
            for number, group in enumerate(groups, start=1):
                mentor = assigned[(number - 1) % len(assigned)].faculty.user
                try:
                    batches.create_batch(mentor, offering, number, [e.pk for e in group], group[0].pk)
                    made_batches += 1
                except ActionNotAllowed as exc:
                    self.stderr.write(f"{offering} Batch {number}: {exc.reason}")
            made_sections += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"Formed {made_batches} Batches in {made_sections} Sections; "
                f"left {skipped} Sections that already had Batches or were finalised."
            )
        )
