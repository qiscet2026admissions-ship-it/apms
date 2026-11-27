from django import template

from apps.core.permissions import can

register = template.Library()


@register.simple_tag(takes_context=True)
def can_do(context, action, obj=None):
    """{% can_do "milestone.approve" milestone as allowed %}{% if allowed %}…{% endif %}"""
    return can(context["request"].user, action, obj)
