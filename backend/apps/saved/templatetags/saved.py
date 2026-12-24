from django import template

register = template.Library()


@register.inclusion_tag("saved/_row_controls.html", takes_context=True)
def saved_row(context, states, project_pk, label):
    """The buttons of one row in a list; `label` is the Batch number, for screen readers."""
    here = context["request"].get_full_path()
    return {"state": states[project_pk], "pk": project_pk, "label": label, "here": here}
