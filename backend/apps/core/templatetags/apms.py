import json
from functools import cache
from pathlib import Path

from django import template
from django.utils.html import format_html, format_html_join, urlize
from django.utils.safestring import mark_safe

from apps.core.status import badge_colour

register = template.Library()


@register.filter
def widget(field):
    """Render a form field's widget, adding Tabler's is-invalid class when it has errors."""
    css = field.field.widget.attrs.get("class", "")
    if field.errors:
        css = f"{css} is-invalid".strip()
    return field.as_widget(attrs={"class": css})


@register.filter
def labelled(field, label):
    """A table-row field with its own name for screen readers; checkboxes get Tabler's styled box."""
    from django.forms import CheckboxInput

    css = field.field.widget.attrs.get("class", "")
    if isinstance(field.field.widget, CheckboxInput) and "form-check-input" not in css:
        css = f"{css} form-check-input".strip()
    if field.errors:
        css = f"{css} is-invalid".strip()
    return field.as_widget(attrs={"class": css, "aria-label": label})


@register.filter(name="roman")
def roman_filter(number):
    """7 → VII (semesters are shown as Roman numerals, like Years and Sections)."""
    from apps.academics.models import roman

    return roman(number) or "—"


@register.simple_tag
def status_badge(label):
    """Render a status label as a coloured Tabler badge: {% status_badge "Approved" %}."""
    return format_html('<span class="badge bg-{}-lt">{}</span>', badge_colour(label), label)


@register.filter
def by_department(faculty, first=""):
    """[(department code, [faculty])], the given department first, then A–Z (T-06); inside each, the least
    loaded first when a `load` is set, then by name."""
    groups = {}
    for f in faculty:
        groups.setdefault(f.department.code, []).append(f)
    order = sorted(groups, key=lambda code: (code != first, code))
    return [(code, sorted(groups[code], key=lambda f: (getattr(f, "load", 0), f.user.full_name))) for code in order]


@register.filter
def get_item(mapping, key):
    """mapping[key] in a template, or None when the key is missing: {{ scaled|get_item:m.pk }}."""
    return mapping.get(key) if mapping else None


@register.filter
def action_label(code):
    """Audit action codes in words: "review.reviewer_assign" → "Review: reviewer assign"."""
    area, _, action = str(code).partition(".")
    area = area.replace("_", " ").capitalize()
    return f"{area}: {action.replace('_', ' ').replace('.', ' ')}" if action else area


@register.filter(is_safe=True)
def links(text):
    """Typed text with its line breaks; web addresses in it open in a new tab."""
    shown = urlize(text or "", nofollow=True, autoescape=True).replace("\n", "<br>")
    return mark_safe(shown.replace(' rel="nofollow">', ' target="_blank" rel="noopener noreferrer nofollow">'))


@register.filter
def viewable(record):
    """True when the file can be shown in the browser (files.services.VIEWABLE)."""
    from apps.files.services import viewable as _viewable

    return _viewable(getattr(record, "mime_type", ""))


@register.filter
def is_picture(record):
    return viewable(record) and record.mime_type.startswith("image/")


@register.simple_tag
def asset(path):
    """A static URL with the file's change time, so browsers load an edited stylesheet or script at once."""
    import os

    from django.contrib.staticfiles import finders
    from django.templatetags.static import static

    found = finders.find(path)
    return f"{static(path)}?v={int(os.path.getmtime(found))}" if found else static(path)


@cache
def _menu_drawings():
    return json.loads((Path(__file__).parents[1] / "menu_icons.json").read_text(encoding="utf-8"))


@register.simple_tag
@cache
def menu_icon(name, solid=False):
    """A menu drawing and, for the place the reader is in, the same drawing as an enamel pin: {% menu_icon "home" %}.
    The panels only ever show it filled in (solid), so they leave out the layers of the outline."""

    def svg(kind, layers):
        paths = format_html_join("", '<path class="{}" d="{}"/>', layers)
        return format_html('<svg class="menu-{}" viewBox="0 0 24 24" aria-hidden="true">{}</svg>', kind, paths)

    drawing = _menu_drawings()[name]
    icon = [layer for layer in drawing["icon"] if not (solid and layer[0] in ("soft", "rest"))]
    return svg("icon", icon) + svg("pin", drawing["pin"])


@register.filter
def thousands(value):
    """2375 -> "2,375" for counts; anything else is returned unchanged."""
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else value
