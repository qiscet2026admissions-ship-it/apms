import pytest

from apps.core import roles


@pytest.fixture
def admin(make_user):
    """The Admin verifies achievements that have no active Mentor."""
    return make_user("EMP0001", roles=[roles.ADMIN])
