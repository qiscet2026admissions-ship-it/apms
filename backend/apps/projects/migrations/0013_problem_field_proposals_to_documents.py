"""Pending field-by-field proposals become one document per project, awaiting the Mentor's single decision.

The proposals themselves stay pending in the field history until that decision settles them. Reversing removes
nothing: the converted documents stay, and the field proposals are still pending.
"""

from django.db import migrations


def forwards(apps, schema_editor):
    from apps.projects.problem import convert_field_proposals

    convert_field_proposals(
        apps.get_model("projects", "Project"),
        apps.get_model("projects", "DefinitionChange"),
        apps.get_model("projects", "ProblemSubmission"),
        apps.get_model("projects", "ProblemVersion"),
    )


class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0012_problem_definition_drafts"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
