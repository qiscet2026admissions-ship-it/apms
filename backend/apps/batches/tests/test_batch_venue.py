import pytest

from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.core.permissions import ActionNotAllowed, can

pytestmark = pytest.mark.django_db


def test_own_mentor_sets_the_venue_and_it_is_audited(review_world):
    w = review_world
    batches.set_venue(w["kumar"], w["b1"], w["venue"])
    w["b1"].refresh_from_db()
    assert w["b1"].venue == w["venue"]
    log = AuditLog.objects.get(action_code="batch.set_venue")
    assert log.new_value == "Lab 3"


def test_another_mentor_cannot_set_the_venue(review_world):
    w = review_world
    with pytest.raises(ActionNotAllowed):
        batches.set_venue(w["kumar"], w["b2"], w["venue"])


def test_head_can_set_any_batch_venue(review_world):
    w = review_world
    batches.set_venue(w["head"], w["b2"], w["venue"])
    w["b2"].refresh_from_db()
    assert w["b2"].venue == w["venue"]


def test_student_cannot_set_the_venue(review_world):
    w = review_world
    assert can(w["students"][0].user, "batch.set_venue", w["b1"]) is False


def test_inactive_venue_is_refused(review_world):
    w = review_world
    w["venue"].active = False
    w["venue"].save()
    with pytest.raises(ActionNotAllowed) as exc:
        batches.set_venue(w["kumar"], w["b1"], w["venue"])
    assert "Choose an active venue." in str(exc.value)


def test_none_clears_the_venue(review_world):
    w = review_world
    batches.set_venue(w["kumar"], w["b1"], w["venue"])
    batches.set_venue(w["kumar"], w["b1"], None)
    w["b1"].refresh_from_db()
    assert w["b1"].venue is None


def test_closed_semester_refuses_the_change(review_world):
    w = review_world
    w["semester"].status = "COMPLETED"
    w["semester"].save()
    batch = type(w["b1"]).objects.get(pk=w["b1"].pk)  # fresh instance: no cached semester
    with pytest.raises(ActionNotAllowed):
        batches.set_venue(w["kumar"], batch, w["venue"])


def test_setting_the_same_venue_again_writes_no_second_audit_row(review_world):
    w = review_world
    batches.set_venue(w["kumar"], w["b1"], w["venue"])
    batches.set_venue(w["kumar"], w["b1"], w["venue"])
    assert AuditLog.objects.filter(action_code="batch.set_venue").count() == 1
