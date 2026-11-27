from django.db import models

from .models import AuditLog


def record(user, action_code, entity, old=None, new=None):
    """Write one audit entry.

    `entity` is a model instance, or a (entity_type, entity_id) pair for things
    that are not single rows. `old`/`new` must be JSON-serialisable.
    """
    if isinstance(entity, models.Model):
        entity_type, entity_id = entity._meta.label_lower, entity.pk
    else:
        entity_type, entity_id = entity
    return AuditLog.objects.create(
        user=user if user is not None and user.is_authenticated else None,
        action_code=action_code,
        entity_type=entity_type,
        entity_id=entity_id,
        old_value=old,
        new_value=new,
    )
