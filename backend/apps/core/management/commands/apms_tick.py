from django.core.management.base import BaseCommand

from apps.core import scheduler


class Command(BaseCommand):
    help = "Time-based jobs; run every 30 minutes from cron or a systemd timer (Architecture §29)."

    def handle(self, *args, **options):
        results = scheduler.run()
        self.stdout.write("; ".join(f"{label}: {count}" for label, count in results.items()) or "No jobs.")
