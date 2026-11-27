import pytest

from apps.audit.models import AuditLog
from apps.audit.services import record


def test_record_for_model_instance_and_pair(make_user):
    head = make_user()
    entry = record(head, "user.deactivate", head, old={"is_active": True}, new={"is_active": False})
    assert (entry.entity_type, entry.entity_id) == ("accounts.user", head.pk)
    assert entry.new_value == {"is_active": False}
    pair = record(None, "result.release", ("review_section", 7))
    assert (pair.user, pair.entity_type, pair.entity_id) == (None, "review_section", 7)


def test_entries_cannot_be_changed_or_deleted(make_user):
    entry = record(make_user(), "academic_year.activate", ("academic_year", 1))
    entry.action_code = "edited"
    with pytest.raises(ValueError):
        entry.save()
    with pytest.raises(ValueError):
        entry.delete()
    assert AuditLog.objects.get(pk=entry.pk).action_code == "academic_year.activate"


def test_record_name_does_not_repeat_the_kind_or_the_user():
    from apps.audit.views import _record_name

    class Actor:
        def __str__(self):
            return "Dr. A. Kumar (EMP1088)"

    actor = Actor()
    assert _record_name("Conversation", "Conversation 8 · Dr. A. Kumar (EMP1088)", actor) == "Conversation 8"
    assert _record_name("Section offering", "IV Year · CSE", actor) == "Section offering: IV Year · CSE"
    assert _record_name("User", "B (X1)", None) == "User: B (X1)"


def test_same_action_in_the_same_minute_folds_into_one_run():
    import datetime
    from types import SimpleNamespace as N

    from apps.audit.views import _runs

    t = datetime.datetime(2026, 10, 9, 4, 32, 5)
    entries = [
        N(action_code="batch.finalise", user_id=1, created_at=t),
        N(action_code="batch.finalise", user_id=2, created_at=t.replace(second=40)),
        N(action_code="batch.reopen", user_id=1, created_at=t),
        N(action_code="batch.finalise", user_id=1, created_at=t.replace(second=50)),
        N(action_code="batch.finalise", user_id=1, created_at=t.replace(minute=31)),
    ]
    runs = _runs(entries)
    assert [(len(r["items"]), r["user_count"]) for r in runs] == [(3, 2), (1, 1), (1, 1)]
