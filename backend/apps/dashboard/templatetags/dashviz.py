"""Template helpers for the dashboard visuals."""

from django import template

register = template.Library()


@register.filter
def thousands(value):
    """2375 → "2,375" (counts on bars and legends); anything else unchanged."""
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else value


# The Needs Attention count takes the colour of its most serious item. "success" items are ready to act on
# (results ready to release): teal, as everywhere for "ready" (apps/core/status.py).
TONES = {"danger": ("red", 3), "warning": ("yellow", 2), "info": ("blue", 1), "success": ("teal", 1)}


@register.filter
def attention_tone(items):
    """[{level: …}] → "red" when any item is urgent, else "yellow", else "blue"/"teal"; "secondary" when empty."""
    best = max((TONES.get(i.get("level"), TONES["warning"]) for i in items), key=lambda t: t[1], default=None)
    return best[0] if best else "secondary"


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
