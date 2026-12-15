from django import template
from django.utils.safestring import mark_safe

from apps.help.text import render_body

register = template.Library()


@register.filter(name="helptext")
def helptext(text):
    """Escaped paragraphs. Web addresses are the only links."""
    return mark_safe(render_body(text or ""))  # noqa: S308
