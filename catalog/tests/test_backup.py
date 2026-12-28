import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from catalog.management.commands.backup_db import rotate_backups


def test_rotate_backups_keeps_newest_and_ignores_other_files(tmp_path):
    for i in range(20):
        (tmp_path / f"khidmeti_202601{i:02d}_120000.dump").write_bytes(b"PGDMP")
    (tmp_path / "notes.txt").write_text("keep me")
    (tmp_path / "khidmeti_20260101_120000.dump.partial").write_bytes(b"incomplete")

    removed = rotate_backups(tmp_path, keep=14)
    assert len(removed) == 6
    remaining = sorted(p.name for p in tmp_path.glob("*.dump"))
    assert len(remaining) == 14
    assert "khidmeti_20260106_120000.dump" in remaining[0]
    assert (tmp_path / "notes.txt").exists()
    assert (tmp_path / "khidmeti_20260101_120000.dump.partial").exists()


def test_rotate_backups_rejects_non_positive_keep(tmp_path):
    with pytest.raises(CommandError):
        rotate_backups(tmp_path, keep=0)


def test_backup_command_mocked_success_env_permissions_and_rotation(tmp_path, settings, monkeypatch):
    calls = []

    def fake_run(cmd, env, capture_output, text, timeout, check):
        calls.append((cmd, env))
        target = Path(cmd[cmd.index("--file") + 1])
        target.write_bytes(b"PGDMP" + b"fake-data" * 100)
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setitem(settings.DATABASES["default"], "PASSWORD", "SuperSecretDbPassword!")

    out1 = call_command("backup_db", output_dir=str(tmp_path), keep=1)
    out2 = call_command("backup_db", output_dir=str(tmp_path), keep=1)

    assert out1 != out2
    dumps = sorted(tmp_path.glob("*.dump"))
    assert len(dumps) == 1
    assert not list(tmp_path.glob("*.partial"))
    import stat

    assert stat.S_IMODE(dumps[0].stat().st_mode) == 0o600

    cmd, env = calls[0]
    assert "pg_dump" in cmd[0]
    assert "--format=custom" in cmd
    assert env["PGPASSWORD"] == "SuperSecretDbPassword!"
    assert "SuperSecretDbPassword!" not in " ".join(cmd)


def test_backup_command_failure_removes_partial_and_raises(tmp_path, monkeypatch):
    def fake_fail(cmd, **kwargs):
        Path(cmd[cmd.index("--file") + 1]).write_bytes(b"partial garbage")
        return SimpleNamespace(returncode=1, stderr="FATAL: password authentication failed")

    monkeypatch.setattr(subprocess, "run", fake_fail)
    with pytest.raises(CommandError):
        call_command("backup_db", output_dir=str(tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_backup_command_rejects_invalid_archive_magic(tmp_path, monkeypatch):
    def fake_bad(cmd, **kwargs):
        Path(cmd[cmd.index("--file") + 1]).write_bytes(b"NOT-A-POSTGRES-DUMP")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_bad)
    with pytest.raises(CommandError):
        call_command("backup_db", output_dir=str(tmp_path))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.django_db
def test_backup_command_real_pg_dump_valid_archive(tmp_path):
    result_path = call_command("backup_db", output_dir=str(tmp_path), keep=2)
    p = Path(result_path)
    assert p.exists()
    assert p.read_bytes()[:5] == b"PGDMP"

    listed = subprocess.run(["pg_restore", "--list", str(p)], capture_output=True, text=True, check=False)
    assert listed.returncode == 0
    assert "accounts_user" in listed.stdout
