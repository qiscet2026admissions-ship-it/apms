from django.db import migrations

ROLES = [
    ("ADMIN", "Admin"),
    ("HEAD_PROJECTS", "Head of Projects"),
    ("MENTOR", "Mentor"),
    ("REVIEWER", "Reviewer"),
    ("STUDENT", "Student"),
]


def seed(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    for code, name in ROLES:
        Role.objects.update_or_create(code=code, defaults={"name": name})


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
