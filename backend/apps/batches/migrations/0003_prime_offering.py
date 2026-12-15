import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("academics", "0007_seed_prime_sections"),
        ("batches", "0002_batch_venue"),
    ]

    operations = [
        migrations.AlterField(
            model_name="sectionoffering",
            name="branch",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                to="academics.branch",
            ),
        ),
        migrations.RemoveConstraint(model_name="sectionoffering", name="one_offering_per_cohort"),
        migrations.AddConstraint(
            model_name="sectionoffering",
            constraint=models.UniqueConstraint(
                condition=Q(branch__isnull=False),
                fields=("semester", "year", "branch", "section"),
                name="one_offering_per_cohort",
            ),
        ),
        migrations.AddConstraint(
            model_name="sectionoffering",
            constraint=models.UniqueConstraint(
                condition=Q(branch__isnull=True),
                fields=("semester", "year", "section"),
                name="one_prime_offering_per_section",
            ),
        ),
    ]
