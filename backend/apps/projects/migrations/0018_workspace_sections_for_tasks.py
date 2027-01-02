import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("projects", "0017_workspace_task_review")]

    operations = [
        migrations.AddField(
            model_name="workspacesection",
            name="closed_for",
            field=models.ManyToManyField(blank=True, related_name="closed_workspace_sections", to="projects.project"),
        ),
        migrations.AddField(
            model_name="workspacetodo",
            name="section",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="todos",
                to="projects.workspacesection",
            ),
        ),
    ]
