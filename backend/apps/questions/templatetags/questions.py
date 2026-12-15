from django import template
from django.utils.safestring import mark_safe

from apps.questions.markdown import render

register = template.Library()


@register.filter(name="qmarkdown")
def qmarkdown(text):
    """Escaped Markdown. `render` escapes raw HTML before any tag is added."""
    return mark_safe(render(text or ""))  # noqa: S308
