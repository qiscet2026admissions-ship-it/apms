from django.db import migrations


def backfill(apps, schema_editor):
    Batch = apps.get_model("batches", "Batch")
    Project = apps.get_model("projects", "Project")
    for batch in Batch.objects.filter(project__isnull=True):
        Project.objects.create(batch=batch)


class Migration(migrations.Migration):
    dependencies = [("projects", "0001_initial"), ("batches", "0001_initial")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
