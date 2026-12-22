from django.db import migrations


def seed_hod(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    Role.objects.update_or_create(code="HOD", defaults={"name": "Head of Department"})


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_seed_roles")]
    operations = [migrations.RunPython(seed_hod, migrations.RunPython.noop)]
