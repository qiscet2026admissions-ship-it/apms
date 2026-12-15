from django.db import migrations

# Prime I and Prime II are the cross-branch sections in the 4-2 batch list (Prime-1, Prime2).
PRIME_SECTIONS = [("PI", "Prime I"), ("PII", "Prime II")]


def seed(apps, schema_editor):
    section = apps.get_model("academics", "Section")
    for code, name in PRIME_SECTIONS:
        section.objects.using(schema_editor.connection.alias).get_or_create(
            code=code, defaults={"display_name": name}
        )


def unseed(apps, schema_editor):
    section = apps.get_model("academics", "Section")
    section.objects.using(schema_editor.connection.alias).filter(
        code__in=[code for code, _ in PRIME_SECTIONS]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("academics", "0006_year_project_optional")]
    operations = [migrations.RunPython(seed, unseed)]
