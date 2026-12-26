from django.db import migrations


def seed(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    for code, name in (("PRINCIPAL", "Principal"), ("CHAIRMAN", "Chairman")):
        Role.objects.update_or_create(code=code, defaults={"name": name})


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_hod_appointments")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
