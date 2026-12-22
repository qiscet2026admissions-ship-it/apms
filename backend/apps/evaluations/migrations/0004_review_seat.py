from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("academics", "0007_seed_prime_sections"),
        ("batches", "0005_year_coordinator"),
        ("reviews", "0007_project_room_venue"),
        ("evaluations", "0003_evaluation_roster"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReviewSeat",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("batch", models.ForeignKey(on_delete=models.PROTECT, related_name="review_seats", to="batches.batch")),
                (
                    "member",
                    models.ForeignKey(on_delete=models.PROTECT, related_name="review_seats", to="batches.batchmember"),
                ),
                ("review", models.ForeignKey(on_delete=models.PROTECT, related_name="seats", to="reviews.review")),
                (
                    "student",
                    models.ForeignKey(on_delete=models.PROTECT, related_name="review_seats", to="academics.student"),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="reviewseat",
            constraint=models.UniqueConstraint(fields=("review", "student"), name="one_review_seat_per_student"),
        ),
    ]
