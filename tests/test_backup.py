"""备份模块与 PowerShell 脚本测试。"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest

from py_server import backup


@pytest.fixture
def backup_env(seeded_master, tmp_path, monkeypatch):
    data_dir = seeded_master
    backup_dir = tmp_path / "backups"
    log_dir = tmp_path / "logs"
    monkeypatch.setenv("MES_BACKUP_DIR", str(backup_dir))
    monkeypatch.setenv("MES_BACKUP_KEEP_DAYS", "30")
    monkeypatch.setenv("MES_LOG_DIR", str(log_dir))
    return {
        "data_dir": data_dir,
        "db_path": data_dir / "mes.db",
        "backup_dir": backup_dir,
        "log_dir": log_dir,
    }


def _quick_check(path: Path) -> str:
    with closing(sqlite3.connect(path)) as conn:
        return str(conn.execute("PRAGMA quick_check").fetchone()[0])


def _count_rows(path: Path, table: str) -> int:
    with closing(sqlite3.connect(path)) as conn:
        return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def test_daily_snapshot_uses_online_backup_and_contains_wal_data(backup_env):
    data_dir = backup_env["data_dir"]
    db_path = backup_env["db_path"]
    backup_dir = backup_env["backup_dir"]
    now = datetime(2026, 12, 31, 2, 0, 0)

    with closing(sqlite3.connect(db_path)) as source_conn:
        source_conn.execute("PRAGMA journal_mode=WAL").fetchone()
        expected_devices = source_conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
        source_conn.execute("CREATE TABLE backup_probe(value TEXT)")
        source_conn.execute("INSERT INTO backup_probe(value) VALUES ('wal-uncheckpointed')")
        source_conn.commit()

        result = backup.run_backup(now=now)

        snapshot = Path(result["daily_file"])
        assert snapshot == backup_dir / "mes-20261231-020000.db"
        assert snapshot.is_file()
        assert not Path(f"{snapshot}-wal").exists()
        assert not Path(f"{snapshot}-shm").exists()
        assert result["quick_check"] == "ok"
        assert result["daily_size_bytes"] == snapshot.stat().st_size
        assert _quick_check(snapshot) == "ok"
        assert _count_rows(snapshot, "devices") == expected_devices
        with closing(sqlite3.connect(snapshot)) as snapshot_conn:
            assert snapshot_conn.execute("SELECT value FROM backup_probe").fetchone()[0] == "wal-uncheckpointed"


def test_monthly_snapshot_created_once_per_month_and_new_month_creates_new_directory(backup_env):
    data_dir = backup_env["data_dir"]
    backup_dir = backup_env["backup_dir"]

    programs = data_dir / "programs"
    programs.mkdir(parents=True, exist_ok=True)
    (programs / "sample.7z").write_bytes(b"program-package")
    (programs / "old.bak").write_bytes(b"ignore-bak")
    (programs / "cache-wal").write_bytes(b"ignore-wal")
    (programs / "backups").mkdir()
    (programs / "backups" / "nested.7z").write_bytes(b"ignore-backups-dir")
    template_dir = data_dir / "db_to_csv_template"
    template_dir.mkdir(parents=True, exist_ok=True)
    (template_dir / "sample.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (data_dir / "mes.db.handwritten.bak").write_bytes(b"legacy")

    first = backup.run_backup(now=datetime(2026, 12, 31, 2, 0, 0))
    december = backup_dir / "monthly" / "2026-12"
    assert first["monthly_created"] is True
    assert Path(first["monthly_dir"]) == december
    assert (december / "mes.db").is_file()
    assert _quick_check(december / "mes.db") == "ok"
    assert (december / "programs" / "sample.7z").read_bytes() == b"program-package"
    assert (december / "db_to_csv_template" / "sample.csv").read_text(encoding="utf-8") == "a,b\n1,2\n"
    assert not (december / "mes.db-wal").exists()
    assert not (december / "mes.db-shm").exists()
    assert not list(december.rglob("*.bak"))
    assert not list(december.rglob("backups"))
    assert not (december / "mes.db.manual.bak").exists()
    assert not [p for p in december.parent.iterdir() if p.name.startswith(".2026-12-")]

    # 同月再次运行：月级目录已存在，不覆盖其中任何内容。
    (december / "marker.txt").write_text("keep", encoding="utf-8")
    (december / "programs" / "sample.7z").write_bytes(b"modified-monthly-copy")
    (december / "mes.db").write_bytes(b"do-not-overwrite")
    second = backup.run_backup(now=datetime(2026, 12, 31, 3, 0, 0))
    assert second["monthly_created"] is False
    assert (december / "marker.txt").read_text(encoding="utf-8") == "keep"
    assert (december / "programs" / "sample.7z").read_bytes() == b"modified-monthly-copy"
    assert (december / "mes.db").read_bytes() == b"do-not-overwrite"

    # 跨月运行：新建新月份目录，不影响已存在的上月目录。
    third = backup.run_backup(now=datetime(2027, 1, 1, 2, 0, 0))
    january = backup_dir / "monthly" / "2027-01"
    assert third["monthly_created"] is True
    assert Path(third["monthly_dir"]) == january
    assert january.is_dir()
    assert _quick_check(january / "mes.db") == "ok"
    assert (january / "programs" / "sample.7z").read_bytes() == b"program-package"
    assert (december / "mes.db").read_bytes() == b"do-not-overwrite"


def test_daily_cleanup_only_removes_expired_generated_snapshots(backup_env):
    backup_dir = backup_env["backup_dir"]
    backup_dir.mkdir(parents=True, exist_ok=True)

    old_file = backup_dir / "mes-20261101-020000.db"
    recent_file = backup_dir / "mes-20261220-020000.db"
    boundary_file = backup_dir / "mes-20261201-020000.db"
    manual_bak = backup_dir / "mes.db.manual.bak"
    unrelated = backup_dir / "notes.txt"
    monthly_existing = backup_dir / "monthly" / "2026-11" / "mes.db"
    old_file.write_bytes(b"old")
    recent_file.write_bytes(b"recent")
    boundary_file.write_bytes(b"boundary")
    manual_bak.write_bytes(b"manual")
    unrelated.write_text("keep", encoding="utf-8")
    monthly_existing.parent.mkdir(parents=True, exist_ok=True)
    monthly_existing.write_bytes(b"monthly")

    result = backup.run_backup(now=datetime(2026, 12, 31, 2, 0, 0))

    assert not old_file.exists()
    assert recent_file.exists()
    assert boundary_file.exists()
    assert manual_bak.exists()
    assert unrelated.exists()
    assert monthly_existing.exists()
    assert backup_dir.joinpath("mes-20261231-020000.db").exists()
    assert result["removed_files"] == [str(old_file)]
    assert result["monthly_created"] is True


def test_missing_programs_and_template_directories_are_tolerated(backup_env):
    data_dir = backup_env["data_dir"]
    backup_dir = backup_env["backup_dir"]
    programs = data_dir / "programs"
    template_dir = data_dir / "db_to_csv_template"
    for path in (programs, template_dir):
        if path.exists():
            shutil.rmtree(path)

    result = backup.run_backup(now=datetime(2026, 12, 31, 2, 0, 0))

    monthly = backup_dir / "monthly" / "2026-12"
    assert result["monthly_created"] is True
    assert (monthly / "mes.db").is_file()
    assert _quick_check(monthly / "mes.db") == "ok"
    assert not (monthly / "programs").exists()
    assert not (monthly / "db_to_csv_template").exists()


def test_backup_log_is_appended_with_required_details(backup_env):
    log_file = backup_env["log_dir"] / "2026-12-31" / "backup.log"

    first = backup.run_backup(now=datetime(2026, 12, 31, 2, 0, 0))
    assert Path(first["log_file"]) == log_file
    text = log_file.read_text(encoding="utf-8")
    assert "开始备份" in text
    assert "结束备份: 成功" in text
    assert "mes-20261231-020000.db" in text
    assert "size=" in text and "bytes" in text
    assert "quick_check=ok" in text
    assert "created=true" in text
    assert "清理日级快照" in text
    assert "当前备份根总占用" in text
    assert "total=" in text

    second = backup.run_backup(now=datetime(2026, 12, 31, 3, 0, 0))
    assert Path(second["log_file"]) == log_file
    appended = log_file.read_text(encoding="utf-8")
    assert appended.startswith(text)
    assert appended.count("开始备份") == 2
    assert appended.count("结束备份: 成功") == 2
    assert "mes-20261231-030000.db" in appended


def test_backup_dir_and_keep_days_environment_variables_take_effect(backup_env, tmp_path, monkeypatch):
    custom_dir = tmp_path / "custom-backup-root"
    custom_dir.mkdir()
    expired = custom_dir / "mes-20261228-020000.db"
    retained = custom_dir / "mes-20261229-020000.db"
    invalid_name = custom_dir / "mes-20261399-020000.db"
    expired.write_bytes(b"expired")
    retained.write_bytes(b"retained")
    invalid_name.write_bytes(b"invalid-date")
    monkeypatch.setenv("MES_BACKUP_DIR", str(custom_dir))
    monkeypatch.setenv("MES_BACKUP_KEEP_DAYS", "2")

    result = backup.run_backup(now=datetime(2026, 12, 31, 2, 0, 0))

    assert result["backup_root"] == str(custom_dir)
    assert result["daily_file"] == str(custom_dir / "mes-20261231-020000.db")
    assert result["keep_days"] == 2
    assert not expired.exists()
    assert retained.exists()
    assert invalid_name.exists()
    assert result["removed_files"] == [str(expired)]
    assert not backup_env["backup_dir"].exists()
    assert result["backup_root_size_bytes"] > 0


def test_missing_database_logs_error_and_does_not_create_snapshot(backup_env):
    backup_env["db_path"].unlink()

    with pytest.raises(FileNotFoundError):
        backup.run_backup(now=datetime(2026, 12, 31, 2, 0, 0))

    log_file = backup_env["log_dir"] / "2026-12-31" / "backup.log"
    text = log_file.read_text(encoding="utf-8")
    assert "备份失败" in text
    assert "FileNotFoundError" in text
    assert not list(backup_env["backup_dir"].glob("mes-*.db"))


def test_cli_returns_nonzero_when_backup_fails(backup_env, capsys):
    backup_env["db_path"].unlink()

    assert backup.main() == 1

    captured = capsys.readouterr()
    assert "备份失败" in captured.err
    log_file = backup_env["log_dir"] / "2026-12-31" / "backup.log"
    # main() 使用真实当前日期，日志仍应写入对应日期目录。
    assert list(backup_env["log_dir"].glob("*/backup.log")), log_file


def test_backup_scripts_exist_have_expected_commands_and_parse():
    root = Path(__file__).resolve().parents[1]
    backup_script = root / "scripts" / "backup.ps1"
    task_script = root / "scripts" / "backup-task.ps1"
    assert backup_script.is_file()
    assert task_script.is_file()

    backup_text = backup_script.read_text(encoding="utf-8-sig")
    task_text = task_script.read_text(encoding="utf-8-sig")
    assert "backup.py" not in backup_text
    assert "-m py_server.backup" in backup_text
    assert "$LASTEXITCODE" in backup_text
    assert "Register-ScheduledTask" not in backup_text
    assert "[ValidateSet(\"install\", \"enable\", \"disable\", \"remove\", \"status\")]" in task_text
    assert "Register-ScheduledTask" in task_text
    assert "New-ScheduledTaskAction" in task_text
    assert "New-ScheduledTaskTrigger -Daily" in task_text
    assert "-StartWhenAvailable" in task_text
    assert "Enable-ScheduledTask" in task_text
    assert "Disable-ScheduledTask" in task_text
    assert "Unregister-ScheduledTask" in task_text
    assert "Get-ScheduledTaskInfo" in task_text

    powershell = shutil.which("powershell.exe") or shutil.which("pwsh")
    if powershell is None:
        return
    env = os.environ.copy()
    env["MES_TEST_BACKUP_SCRIPT"] = str(backup_script)
    env["MES_TEST_TASK_SCRIPT"] = str(task_script)
    parser_command = (
        "$paths = @($env:MES_TEST_BACKUP_SCRIPT, $env:MES_TEST_TASK_SCRIPT); "
        "foreach ($path in $paths) { "
        "$tokens = $null; $errors = $null; "
        "[void][System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors); "
        "if ($errors -and $errors.Count -gt 0) { "
        "foreach ($item in $errors) { [Console]::Error.WriteLine($item.Message) }; exit 1 "
        "} }"
    )
    completed = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", parser_command],
        capture_output=True,
        text=True,
        errors="replace",
        env=env,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout