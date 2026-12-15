import pytest

from apps.core import roles
from apps.feedback import services
from apps.feedback.models import Report


@pytest.fixture
def submitter(make_user):
    return make_user(roles=[roles.STUDENT])


@pytest.fixture
def admin(make_user):
    return make_user(roles=[roles.ADMIN])


@pytest.fixture
def make_report():
    def submit(user, **changes):
        fields = {
            "kind": Report.Kind.BUG,
            "title": "Review page layout breaks",
            "body": "The review timetable overlaps the footer on a phone.",
            "page_path": "/reviews/",
            "active_role": next(iter(roles.held_roles(user)), None) if user.is_authenticated else None,
            "user_agent": "Test browser",
        }
        fields.update(changes)
        return services.create(user, **fields)

    return submit
