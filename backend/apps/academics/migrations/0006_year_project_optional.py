from django.db import migrations, models


def optional_first_year(apps, schema_editor):
    YearDefinition = apps.get_model("academics", "YearDefinition")
    YearDefinition.objects.filter(year_number=1).update(project_required=False)


class Migration(migrations.Migration):
    dependencies = [("academics", "0005_seed_project_domains")]

    operations = [
        migrations.AddField(
            model_name="yeardefinition",
            name="project_required",
            field=models.BooleanField(
                default=True,
                help_text="Untick to make the semester project optional for this year.",
            ),
        ),
        migrations.RunPython(optional_first_year, migrations.RunPython.noop),
    ]
