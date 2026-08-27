"""
Management command to clean up expired files.
Run periodically via cron or celery beat.

Usage:
    python manage.py cleanup_expired --settings=django_backend.settings
"""
import os
import socket
from django.core.management.base import BaseCommand
from django.conf import settings
from django.utils import timezone
from django_backend.files.models import FileMetadata, FileEvent
from shared.protocol import send_msg, CMD_DELETE


class Command(BaseCommand):
    help = "Delete files that have passed their expiration date."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true",
            help="Show what would be deleted without actually deleting.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        now = timezone.now()
        expired = FileMetadata.objects.filter(expires_at__isnull=False, expires_at__lte=now)

        count = expired.count()
        if count == 0:
            self.stdout.write(self.style.SUCCESS("No expired files found."))
            return

        self.stdout.write(f"Found {count} expired file(s)...")

        for file_meta in expired:
            if dry_run:
                self.stdout.write(f"  [DRY RUN] Would delete: {file_meta.filename}")
                continue

            for node_cfg in settings.STORAGE_NODES:
                try:
                    with socket.create_connection((node_cfg["host"], node_cfg["port"]), timeout=2) as s:
                        send_msg(s, {
                            "cmd": CMD_DELETE,
                            "token": "__INTERNAL_REPLICATION__",
                            "username": file_meta.owner.username,
                            "filename": file_meta.filename,
                        })
                except Exception:
                    pass

            FileEvent.objects.create(
                user=file_meta.owner,
                filename=file_meta.filename,
                event_type="delete",
                details={"reason": "expired", "expired_at": str(file_meta.expires_at)},
            )

            file_meta.delete()
            self.stdout.write(f"  Deleted: {file_meta.filename}")

        if not dry_run:
            self.stdout.write(self.style.SUCCESS(f"Cleaned up {count} expired file(s)."))