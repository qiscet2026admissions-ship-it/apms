import pytest

from apps.batches.models import SectionOffering
from apps.resources import services
from apps.resources.models import Resource


@pytest.fixture
def save_resource(head):
    def save(actor=head, resource=None, **overrides):
        fields = {
            "title": "Project handbook",
            "summary": "",
            "audience": Resource.Audience.BOTH,
            "semester": None,
            "pinned": False,
            "links": [("Handbook", "https://example.com/handbook")],
        }
        return services.save(actor, resource, **(fields | overrides))

    return save


@pytest.fixture
def semester_students(semester, master, make_student):
    """An ECE student in Semester I and a CSE student enrolled only in Semester II."""
    ece_student = make_student("22EC104", branch="ece", section="I")
    other_semester_student = make_student("22CS104", semester=8)
    for student, project in (
        (ece_student, semester),
        (other_semester_student, semester.academic_year.semesters.get(semester_no=2)),
    ):
        offering = SectionOffering.objects.create(
            semester=project,
            year=master["years"][4],
            branch=student.branch,
            section=student.current_section,
        )
        offering.enrollments.create(student=student)
    return ece_student.user, other_semester_student.user
