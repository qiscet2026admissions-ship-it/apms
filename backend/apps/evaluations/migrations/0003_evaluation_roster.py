from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("batches", "0004_batch_change_requests"),
        ("evaluations", "0002_alter_evaluation_status"),
    ]

    operations = [
        migrations.AddField(
            model_name="evaluation",
            name="roster",
            field=models.ManyToManyField(blank=True, related_name="+", to="batches.batchmember"),
        ),
    ]
