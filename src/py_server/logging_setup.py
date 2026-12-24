"""服务端日志：按业务日期目录切分文件，并过滤成功心跳访问日志。"""

from __future__ import annotations

import logging
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import config

_DATE_DIR_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_RETENTION_DAYS = 30


def logs_dir() -> Path:
    """日志根目录；默认项目根目录下的 `logs/`，可通过 MES_LOG_DIR 覆盖。"""
    override = os.environ.get("MES_LOG_DIR", "").strip()
    return Path(override) if override else config.PROJECT_ROOT / "logs"


def current_date_text(now: datetime | None = None) -> str:
    """按业务时区返回日期目录名 `yyyy-MM-dd`。"""
    moment = now or datetime.now(config.timezone())
    return moment.strftime("%Y-%m-%d")


def cleanup_old_log_dirs(
    retention_days: int = DEFAULT_RETENTION_DAYS,
    today: datetime | None = None,
) -> list[Path]:
    """删除超过保留天数的日期目录；仅处理 `yyyy-MM-dd` 命名的目录。"""
    if retention_days <= 0:
        return []
    base = logs_dir()
    if not base.is_dir():
        return []
    today_date = (today or datetime.now(config.timezone())).date()
    removed: list[Path] = []
    for child in base.iterdir():
        if not child.is_dir() or not _DATE_DIR_PATTERN.match(child.name):
            continue
        try:
            folder_date = datetime.strptime(child.name, "%Y-%m-%d").date()
        except ValueError:
            continue
        if (today_date - folder_date).days >= retention_days:
            shutil.rmtree(child, ignore_errors=True)
            if not child.exists():
                removed.append(child)
    return removed


class DateFolderHandler(logging.Handler):
    """写入 `logs/yyyy-MM-dd/<filename>`；跨天自动切换文件，并清理过期日期目录。"""

    def __init__(
        self,
        filename: str,
        retention_days: int = DEFAULT_RETENTION_DAYS,
        encoding: str = "utf-8",
    ) -> None:
        super().__init__()
        self.filename = str(filename)
        self.retention_days = int(retention_days)
        self.encoding = encoding
        self._stream = None
        self._date_text = ""
        self._cleanup_date = ""

    def _stream_for(self, date_text: str):
        if self._stream is not None and self._date_text == date_text:
            return self._stream
        if self._stream is not None:
            try:
                self._stream.close()
            except OSError:
                pass
            self._stream = None
        folder = logs_dir() / date_text
        folder.mkdir(parents=True, exist_ok=True)
        self._stream = (folder / self.filename).open("a", encoding=self.encoding)
        self._date_text = date_text
        return self._stream

    def _maybe_cleanup(self, date_text: str) -> None:
        if self._cleanup_date == date_text:
            return
        self._cleanup_date = date_text
        try:
            cleanup_old_log_dirs(self.retention_days)
        except OSError:
            pass

    def emit(self, record: logging.LogRecord) -> None:
        try:
            date_text = current_date_text()
            line = self.format(record)
            with self.lock:
                stream = self._stream_for(date_text)
                stream.write(line + "\n")
                stream.flush()
            self._maybe_cleanup(date_text)
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        try:
            with self.lock:
                if self._stream is not None:
                    try:
                        self._stream.close()
                    finally:
                        self._stream = None
        finally:
            super().close()


class HeartbeatAccessFilter(logging.Filter):
    """过滤成功的设备心跳访问日志；失败心跳和其它请求照常记录。"""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 5:
            try:
                method = str(args[1] or "").upper()
                path = str(args[2] or "")
                status = int(args[4])
            except (TypeError, ValueError):
                return True
            if method == "POST" and path.startswith("/api/device/heartbeat") and 200 <= status < 300:
                return False
        return True
