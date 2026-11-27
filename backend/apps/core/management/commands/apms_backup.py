from django.core.management.base import BaseCommand

from apps.core.backup import create_backup


class Command(BaseCommand):
    help = "Write a full backup archive (database + uploaded files + manifest) to APMS_BACKUP_ROOT."

    def handle(self, *args, **options):
        archive = create_backup()
        self.stdout.write(self.style.SUCCESS(f"Backup written: {archive} ({archive.stat().st_size // 1024} KB)"))
