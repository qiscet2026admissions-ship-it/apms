"""Template helpers for the dashboard visuals."""

from django import template

from apps.dashboard.viz import initials

register = template.Library()
register.filter("initials", initials)


@register.filter
def thousands(value):
    """2375 → "2,375" (counts on bars and legends); anything else unchanged."""
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else value


@register.filter
def number_ranges(numbers):
    """[1, 2, 3, 5, 7, 8] → "1–3, 5, 7–8" (a session's Batches on one line)."""
    values = sorted({getattr(n, "number", n) for n in numbers})
    runs = []
    for n in values:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in runs)
