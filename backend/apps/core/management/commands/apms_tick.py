from django.core.management.base import BaseCommand

from apps.core import lockdown, restore, scheduler


class Command(BaseCommand):
    help = "Time-based jobs; run every 30 minutes from cron or a systemd timer (Architecture §29)."

    def handle(self, *args, **options):
        if restore.in_progress():
            self.stdout.write("Skipped: a backup is being restored.")
            return
        if lockdown.is_locked():
            self.stdout.write("Skipped: APMS is locked.")
            return
        results = scheduler.run()
        self.stdout.write("; ".join(f"{label}: {count}" for label, count in results.items()) or "No jobs.")
