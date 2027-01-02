import django.db.models.deletion
from django.db import migrations, models


def check_assignments(apps, schema_editor):
    tasks = apps.get_model("projects", "WorkspaceTodo").objects.using(schema_editor.connection.alias)
    if tasks.filter(section_id=None).exists():
        raise RuntimeError("Assign existing Workspace tasks to their sections before applying projects.0019.")


class Migration(migrations.Migration):
    dependencies = [("projects", "0018_workspace_sections_for_tasks")]

    operations = [
        migrations.RunPython(check_assignments, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="workspacetodo",
            name="section",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, related_name="todos", to="projects.workspacesection"
            ),
        ),
    ]
