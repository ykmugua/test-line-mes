"""服务端按日期目录切分日志与心跳访问日志过滤测试。"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from py_server import logging_setup

ROOT = Path(__file__).resolve().parents[1]


def _access_record(method: str, path: str, status: int) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", method, path, "1.1", status),
        None,
    )


def test_heartbeat_access_filter_skips_success_but_keeps_failures_and_other_requests():
    access_filter = logging_setup.HeartbeatAccessFilter()

    assert access_filter.filter(_access_record("POST", "/api/device/heartbeat", 200)) is False
    assert access_filter.filter(_access_record("POST", "/api/device/heartbeat", 500)) is True
    assert access_filter.filter(_access_record("POST", "/api/device/heartbeat", 422)) is True
    assert access_filter.filter(_access_record("GET", "/api/device/heartbeat", 200)) is True
    assert access_filter.filter(_access_record("POST", "/api/device/test-end", 200)) is True
    assert access_filter.filter(_access_record("GET", "/api/health", 200)) is True
    assert access_filter.filter(logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "no args", None, None)) is True


def test_date_folder_handler_writes_to_business_date_folder_and_rolls_over(monkeypatch, tmp_path):
    monkeypatch.setenv("MES_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setattr(logging_setup, "current_date_text", lambda now=None: "2026-12-24")
    handler = logging_setup.DateFolderHandler("api.log", retention_days=0)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    record = logging.LogRecord("py_server", logging.INFO, __file__, 1, "hello", None, None)
    try:
        handler.emit(record)
        target = tmp_path / "logs" / "2026-12-24" / "api.log"
        assert target.read_text(encoding="utf-8") == "INFO hello\n"

        monkeypatch.setattr(logging_setup, "current_date_text", lambda now=None: "2026-12-25")
        handler.emit(record)
        rolled = tmp_path / "logs" / "2026-12-25" / "api.log"
        assert rolled.read_text(encoding="utf-8") == "INFO hello\n"
    finally:
        handler.close()


def test_cleanup_old_log_dirs_keeps_recent_and_only_date_dirs(monkeypatch, tmp_path):
    monkeypatch.setenv("MES_LOG_DIR", str(tmp_path / "logs"))
    logs = tmp_path / "logs"
    for name in ("2026-11-01", "2026-11-24", "2026-11-25", "2026-12-24"):
        (logs / name).mkdir(parents=True)
    (logs / "other").mkdir()
    (logs / "keep.txt").write_text("x", encoding="utf-8")

    removed = logging_setup.cleanup_old_log_dirs(
        30,
        today=datetime(2026, 12, 24, tzinfo=logging_setup.config.timezone()),
    )

    assert sorted(path.name for path in removed) == ["2026-11-01", "2026-11-24"]
    assert sorted(path.name for path in logs.iterdir()) == ["2026-11-25", "2026-12-24", "keep.txt", "other"]


def test_logging_json_uses_date_folder_handlers_and_heartbeat_filter():
    payload = json.loads((ROOT / "scripts" / "logging.json").read_text(encoding="utf-8"))

    assert payload["handlers"]["api"]["()"] == "py_server.logging_setup.DateFolderHandler"
    assert payload["handlers"]["api"]["filename"] == "api.log"
    assert payload["handlers"]["api"]["filters"] == ["skip_heartbeat_ok"]
    assert payload["handlers"]["api_error"]["()"] == "py_server.logging_setup.DateFolderHandler"
    assert payload["handlers"]["api_error"]["filename"] == "api.err.log"
    assert payload["filters"]["skip_heartbeat_ok"]["()"] == "py_server.logging_setup.HeartbeatAccessFilter"
    assert payload["loggers"]["uvicorn.access"]["handlers"] == ["api"]
    assert payload["loggers"]["uvicorn"]["handlers"] == ["api_error"]
    assert "%(asctime)s" in payload["formatters"]["access"]["fmt"]
    assert "%(asctime)s" in payload["formatters"]["default"]["fmt"]


def test_start_script_passes_logging_config_and_uses_date_folder():
    script = (ROOT / "scripts" / "start.ps1").read_text(encoding="utf-8")

    assert "logging.json" in script
    assert '"--log-config"' in script
    assert 'Get-Date -Format "yyyy-MM-dd"' in script
    assert "api.console.log" in script
    assert "api.console.err.log" in script
    assert 'Join-Path $logDir "api.log"' not in script
    assert 'Join-Path $logDir "api.err.log"' not in script
