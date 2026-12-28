import os
import subprocess
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

PG_DUMP_MAGIC = b"PGDMP"


def rotate_backups(directory, *, prefix="khidmeti", keep=14):
    directory = Path(directory)
    files = sorted(
        (p for p in directory.glob(f"{prefix}_*.dump") if p.is_file()),
        key=lambda p: p.name,
    )
    removed = []
    if keep < 1:
        raise CommandError("--keep must be a positive integer (>= 1).")
    if len(files) > keep:
        for old_file in files[:-keep]:
            try:
                old_file.unlink()
                removed.append(old_file)
            except OSError as exc:
                raise CommandError(f"Could not remove old backup {old_file}: {exc}") from exc
    return removed


def build_pg_dump_env(db_settings):
    env = os.environ.copy()
    for env_key, setting_key in (
        ("PGHOST", "HOST"),
        ("PGPORT", "PORT"),
        ("PGUSER", "USER"),
        ("PGPASSWORD", "PASSWORD"),
        ("PGDATABASE", "NAME"),
    ):
        value = db_settings.get(setting_key)
        if value is not None and str(value) != "":
            env[env_key] = str(value)
        else:
            env.pop(env_key, None)
    options = db_settings.get("OPTIONS") or {}
    if options.get("sslmode"):
        env["PGSSLMODE"] = str(options["sslmode"])
    return env


class Command(BaseCommand):
    help = "Create a compressed PostgreSQL backup with pg_dump (custom format) and rotate old dumps."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output-dir",
            type=str,
            default=None,
            help="Directory for dump files (default: settings.BACKUP_DIR).",
        )
        parser.add_argument(
            "--keep",
            type=int,
            default=None,
            help="Number of newest dump files to retain (default: settings.BACKUP_KEEP, 14).",
        )
        parser.add_argument(
            "--prefix",
            type=str,
            default="khidmeti",
            help="File name prefix (default: khidmeti).",
        )

    def handle(self, *args, **options):
        db_settings = settings.DATABASES["default"]
        engine = db_settings.get("ENGINE", "")
        if "postgresql" not in engine and "psycopg" not in engine:
            raise CommandError(f"backup_db supports PostgreSQL only, got ENGINE={engine!r}.")

        keep = options["keep"] if options["keep"] is not None else int(getattr(settings, "BACKUP_KEEP", 14))
        if keep < 1:
            raise CommandError("--keep must be a positive integer (>= 1).")

        output_dir = Path(options["output_dir"] or settings.BACKUP_DIR)
        try:
            output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError as exc:
            raise CommandError(f"Cannot create backup directory {output_dir}: {exc}") from exc

        prefix = "".join(ch for ch in str(options["prefix"]) if ch.isalnum() or ch in ("-", "_")) or "khidmeti"
        timestamp = timezone.now().strftime("%Y%m%d_%H%M%S")
        final_path = output_dir / f"{prefix}_{timestamp}.dump"
        counter = 1
        while final_path.exists() or Path(f"{final_path}.partial").exists():
            final_path = output_dir / f"{prefix}_{timestamp}_{counter}.dump"
            counter += 1
        partial_path = Path(f"{final_path}.partial")

        cmd = [
            "pg_dump",
            "--format=custom",
            "--no-owner",
            "--no-privileges",
            "--file",
            str(partial_path),
        ]
        env = build_pg_dump_env(db_settings)
        timeout_seconds = int(getattr(settings, "BACKUP_TIMEOUT", 600))

        try:
            result = subprocess.run(
                cmd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise CommandError("pg_dump executable not found. Install postgresql-client.") from exc
        except subprocess.TimeoutExpired as exc:
            partial_path.unlink(missing_ok=True)
            raise CommandError(f"pg_dump timed out after {timeout_seconds}s.") from exc
        except OSError as exc:
            partial_path.unlink(missing_ok=True)
            raise CommandError(f"Failed to run pg_dump: {exc}") from exc

        if result.returncode != 0:
            partial_path.unlink(missing_ok=True)
            stderr = (result.stderr or "").strip()
            raise CommandError(f"pg_dump failed with exit code {result.returncode}: {stderr[:500]}")

        try:
            with open(partial_path, "rb") as fh:
                magic = fh.read(len(PG_DUMP_MAGIC))
            size = partial_path.stat().st_size
        except OSError as exc:
            partial_path.unlink(missing_ok=True)
            raise CommandError(f"pg_dump did not produce a readable file: {exc}") from exc

        if magic != PG_DUMP_MAGIC or size <= len(PG_DUMP_MAGIC):
            partial_path.unlink(missing_ok=True)
            raise CommandError("pg_dump output is not a valid PostgreSQL custom-format archive.")

        try:
            os.chmod(partial_path, 0o600)
            partial_path.replace(final_path)
        except OSError as exc:
            partial_path.unlink(missing_ok=True)
            raise CommandError(f"Could not finalize backup file {final_path}: {exc}") from exc

        removed = rotate_backups(output_dir, prefix=prefix, keep=keep)
        self.stdout.write(
            self.style.SUCCESS(
                f"Backup written to {final_path} ({size} bytes); removed {len(removed)} old dump(s), keeping {keep}."
            )
        )
        return str(final_path)
