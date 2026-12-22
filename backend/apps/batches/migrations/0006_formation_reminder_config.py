from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("batches", "0005_year_coordinator"),
    ]

    operations = [
        migrations.CreateModel(
            name="FormationReminderConfig",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("frequency_days", models.PositiveSmallIntegerField(default=2)),
                ("hour", models.PositiveSmallIntegerField(default=9)),
                ("paused", models.BooleanField(default=False)),
                ("last_sent_on", models.DateField(blank=True, null=True)),
            ],
            options={"verbose_name": "formation reminder settings"},
        ),
    ]