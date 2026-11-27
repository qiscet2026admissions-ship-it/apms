from django.db import migrations

YEARS = [(1, "I Year"), (2, "II Year"), (3, "III Year"), (4, "IV Year")]


def seed(apps, schema_editor):
    YearDefinition = apps.get_model("academics", "YearDefinition")
    for number, name in YEARS:
        YearDefinition.objects.update_or_create(year_number=number, defaults={"display_name": name})


class Migration(migrations.Migration):
    dependencies = [("academics", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
