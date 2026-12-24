from types import SimpleNamespace

import pytest

from apps.core import roles
from apps.dashboard.tests.hod_fixtures import cse_hod, ece_hod  # noqa: F401 (fixtures)
from apps.projects.models import Project
from apps.years.models import SemesterProject


@pytest.fixture
def project(batch):
    Project.objects.filter(pk=batch.project.pk).update(title="Smart Irrigation")
    return Project.objects.get(pk=batch.project.pk)


@pytest.fixture
def people(section, head, make_user, make_faculty, make_student, master, cse_hod, ece_hod):  # noqa: F811
    """One login for each kind of viewer. Kumar mentors Batch 1; Menon mentors in the same Section."""
    ece_staff = make_faculty("EMP3001")
    picked_staff = make_faculty("EMP3002")
    for faculty in (ece_staff, picked_staff):
        faculty.department = master["ece_dept"]
        faculty.save()
    return SimpleNamespace(
        owner=section["kumar"],
        admin=make_user("ADM01", roles=[roles.ADMIN]),
        head=head,
        cse_staff=section["menon"],
        ece_staff=ece_staff.user,
        cse_hod=cse_hod,
        ece_hod=ece_hod,
        picked_staff=picked_staff.user,
        cse_student=make_student("22CS080", section="I").user,
        ece_student=make_student("22EC001", branch="ece").user,
        picked_student=make_student("22CS081", section="I").user,
    )


@pytest.fixture
def close_semester(semester):
    def _close():
        SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)

    return _close


@pytest.fixture
def signed_in(client):
    def _as(user):
        client.force_login(user)
        return client

    return _as
