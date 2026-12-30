"""python manage.py backup <folder>, to run every day. README.md says how to bring a backup back."""

import gzip
import os
from pathlib import Path

from django.core import serializers
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

PATTERN = "antenatal-*.json.gz"
# Logins and codes that are only good for a while, and tables that `migrate` fills
LEFT_OUT = [
    "contenttypes", "auth.permission", "sessions", "authtoken", "admin.logentry",
    "accounts.logincode", "accounts.staffcode", "accounts.mothertoken",
]  # fmt: skip


class Command(BaseCommand):
    help = "Saves all records in one file. It holds patient data, so keep the folder private, and on another disk."

    def add_arguments(self, parser):
        parser.add_argument("folder")
        parser.add_argument("--keep", type=int, default=30, help="How many backups to keep (default 30)")

    def handle(self, folder, keep, **options):
        if keep < 1:
            raise CommandError("Keep at least one backup.")
        folder = Path(folder)
        if not folder.is_dir():  # not made here: an unplugged disk must not go unnoticed
            raise CommandError(f"There is no folder {folder}")
        path = folder / f"antenatal-{timezone.localtime():%Y-%m-%d-%H%M%S}.json.gz"
        unfinished = path.with_suffix(".part")
        try:
            # One transaction, so that the file holds one moment even while people are working
            with transaction.atomic(), gzip.open(unfinished, "wt", encoding="utf-8") as file:
                call_command("dumpdata", exclude=LEFT_OUT, natural_foreign=True, stdout=file)
            with gzip.open(unfinished, "rt", encoding="utf-8") as file:
                records = sum(1 for _ in serializers.deserialize("json", file))
            os.replace(unfinished, path)
        finally:
            unfinished.unlink(missing_ok=True)
        for old in sorted(folder.glob(PATTERN))[:-keep]:
            old.unlink()
        self.stdout.write(self.style.SUCCESS(f"Saved {records} records in {path}"))
