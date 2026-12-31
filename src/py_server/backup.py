"""SQLite 数据库定期备份。

日级快照使用 SQLite 在线备份 API 生成，避免直接复制 WAL 模式数据库导致不一致；
每月首次运行时额外生成永久保留的月度目录快照；日级快照按文件名日期滚动清理。
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from . import config

DEFAULT_KEEP_DAYS = 30
_DAILY_BACKUP_PATTERN = re.compile(r"^mes-([0-9]{8})-[0-9]{6}\.db$")


def backup_root() -> Path:
    """备份根目录；默认 `<data_dir>/backups`，可通过 MES_BACKUP_DIR 覆盖。"""
    raw = os.environ.get("MES_BACKUP_DIR", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return (config.data_dir() / "backups").resolve()


def backup_keep_days() -> int:
    """日级快照保留天数；默认 30 天，可通过 MES_BACKUP_KEEP_DAYS 覆盖。"""
    raw = os.environ.get("MES_BACKUP_KEEP_DAYS", "").strip()
    if not raw:
        return DEFAULT_KEEP_DAYS
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError("MES_BACKUP_KEEP_DAYS 必须是整数") from exc
    if value < 0:
        raise ValueError("MES_BACKUP_KEEP_DAYS 不能小于 0")
    return value


def _logs_root() -> Path:
    """日志根目录；与项目 `logs/<date>/` 约定一致，支持 MES_LOG_DIR 覆盖。"""
    raw = os.environ.get("MES_LOG_DIR", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return config.PROJECT_ROOT / "logs"


def _log_file(moment: datetime) -> Path:
    return _logs_root() / moment.strftime("%Y-%m-%d") / "backup.log"


def _append_log(log_path: Path, moment: datetime, message: str) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = moment.strftime("%Y-%m-%d %H:%M:%S")
    with log_path.open("a", encoding="utf-8") as stream:
        stream.write(f"[{timestamp}] {message}\n")


def _human_size(size: int) -> str:
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def _remove_sqlite_sidecars(db_path: Path) -> None:
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(f"{db_path}{suffix}")
        try:
            sidecar.unlink()
        except FileNotFoundError:
            pass


def _remove_temp_snapshot(db_path: Path) -> None:
    try:
        db_path.unlink()
    except FileNotFoundError:
        pass
    _remove_sqlite_sidecars(db_path)


def _quick_check(db_path: Path) -> str:
    with closing(sqlite3.connect(str(db_path), timeout=30)) as conn:
        rows = conn.execute("PRAGMA quick_check").fetchall()
    messages = [str(row[0]) for row in rows if row]
    return "; ".join(messages)


def _backup_sqlite_database(source: Path, destination: Path) -> None:
    """使用 SQLite 在线备份 API 生成一致快照，并确保快照文件独立于 WAL。"""
    with closing(sqlite3.connect(str(source), timeout=30)) as source_conn:
        with closing(sqlite3.connect(str(destination), timeout=30)) as destination_conn:
            source_conn.backup(destination_conn)
            # 将快照改为独立单文件模式，避免恢复时依赖源库的 -wal/-shm。
            destination_conn.execute("PRAGMA journal_mode=DELETE").fetchone()


def _program_source_dir(data_dir: Path) -> Path:
    """返回程序目录配置路径，但不主动创建缺失目录，以保留“若存在则备份”的语义。"""
    raw = os.environ.get("MES_PROGRAM_DIR", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return data_dir / "programs"


def _ignore_forbidden_snapshot_entries(directory: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        lowered = name.casefold()
        if lowered.endswith(("-wal", "-shm", ".bak")):
            ignored.add(name)
            continue
        if lowered == "backups" and (Path(directory) / name).is_dir():
            ignored.add(name)
    return ignored


def _copy_optional_directory(source: Path, destination: Path) -> None:
    if source.is_dir():
        shutil.copytree(source, destination, ignore=_ignore_forbidden_snapshot_entries)


def _create_monthly_snapshot_if_missing(
    root: Path,
    daily_file: Path,
    moment: datetime,
    data_dir: Path,
) -> tuple[Path, bool]:
    monthly_root = root / "monthly"
    month_name = moment.strftime("%Y-%m")
    month_dir = monthly_root / month_name

    if month_dir.exists():
        if not month_dir.is_dir():
            raise NotADirectoryError(f"月级快照路径不是目录: {month_dir}")
        return month_dir, False

    monthly_root.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix=f".{month_name}-", dir=str(monthly_root)))
    try:
        shutil.copy2(daily_file, temp_dir / "mes.db")
        _remove_sqlite_sidecars(temp_dir / "mes.db")
        copied_check = _quick_check(temp_dir / "mes.db")
        if copied_check != "ok":
            raise RuntimeError(f"月级快照 quick_check 失败: {copied_check}")

        _copy_optional_directory(_program_source_dir(data_dir), temp_dir / "programs")
        _copy_optional_directory(data_dir / "db_to_csv_template", temp_dir / "db_to_csv_template")

        try:
            os.rename(temp_dir, month_dir)
        except OSError:
            if month_dir.is_dir():
                return month_dir, False
            raise
        return month_dir, True
    finally:
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)


def _cleanup_daily_snapshots(root: Path, today: date, keep_days: int) -> list[Path]:
    """只删除本机制生成且超过保留天数的日级快照。"""
    removed: list[Path] = []
    if not root.is_dir():
        return removed
    for entry in sorted(root.iterdir(), key=lambda path: path.name):
        if not entry.is_file():
            continue
        match = _DAILY_BACKUP_PATTERN.match(entry.name)
        if match is None:
            continue
        try:
            snapshot_date = datetime.strptime(match.group(1), "%Y%m%d").date()
        except ValueError:
            continue
        if (today - snapshot_date).days > keep_days:
            entry.unlink()
            removed.append(entry)
    return removed


def _directory_size(root: Path) -> int:
    total = 0
    if not root.is_dir():
        return total
    for path in root.rglob("*"):
        try:
            if path.is_file():
                total += path.stat().st_size
        except OSError:
            continue
    return total


def run_backup(*, now: datetime | None = None) -> dict:
    """执行一次备份并返回摘要；异常会写入日志后继续抛出。"""
    moment = now or datetime.now(config.timezone())
    log_file = _log_file(moment)

    try:
        source_db = config.db_path()
        root = backup_root()
        _append_log(log_file, moment, f"开始备份: db={source_db}, backup_dir={root}")

        if not source_db.is_file():
            raise FileNotFoundError(f"数据库文件不存在: {source_db}")

        keep_days = backup_keep_days()
        root.mkdir(parents=True, exist_ok=True)
        data_dir = config.data_dir()

        daily_file = root / f"mes-{moment.strftime('%Y%m%d-%H%M%S')}.db"
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{daily_file.name}.",
            suffix=".tmp",
            dir=str(root),
        )
        os.close(fd)
        temp_snapshot = Path(temp_name)
        try:
            _backup_sqlite_database(source_db, temp_snapshot)
            quick_check = _quick_check(temp_snapshot)
            if quick_check != "ok":
                raise RuntimeError(f"日级快照 quick_check 失败: {quick_check}")
            _remove_sqlite_sidecars(temp_snapshot)
            os.replace(temp_snapshot, daily_file)
            temp_snapshot = None
        finally:
            if temp_snapshot is not None:
                _remove_temp_snapshot(temp_snapshot)

        _remove_sqlite_sidecars(daily_file)
        daily_size = daily_file.stat().st_size
        _append_log(
            log_file,
            moment,
            f"日级快照: file={daily_file}, size={daily_size} bytes ({_human_size(daily_size)}), quick_check={quick_check}",
        )

        monthly_dir, monthly_created = _create_monthly_snapshot_if_missing(
            root,
            daily_file,
            moment,
            data_dir,
        )
        _append_log(
            log_file,
            moment,
            f"月级快照: created={str(monthly_created).lower()}, dir={monthly_dir}",
        )

        removed = _cleanup_daily_snapshots(root, moment.date(), keep_days)
        removed_text = ", ".join(str(path) for path in removed) if removed else "无"
        _append_log(
            log_file,
            moment,
            f"清理日级快照: 删除 {len(removed)} 个文件: {removed_text}",
        )

        total_size = _directory_size(root)
        _append_log(
            log_file,
            moment,
            f"当前备份根总占用: total={total_size} bytes ({_human_size(total_size)})",
        )
        _append_log(log_file, moment, "结束备份: 成功")

        return {
            "daily_file": str(daily_file),
            "daily_size_bytes": daily_size,
            "quick_check": quick_check,
            "monthly_dir": str(monthly_dir),
            "monthly_created": monthly_created,
            "removed_files": [str(path) for path in removed],
            "backup_root_size_bytes": total_size,
            "backup_root": str(root),
            "keep_days": keep_days,
            "log_file": str(log_file),
        }
    except Exception as exc:
        try:
            _append_log(log_file, moment, f"备份失败: {type(exc).__name__}: {exc}")
        except Exception:
            pass
        raise


def main() -> int:
    try:
        result = run_backup()
    except Exception as exc:
        print(f"备份失败: {exc}", file=sys.stderr)
        return 1

    monthly_state = "已新建" if result["monthly_created"] else "已存在，跳过"
    print(f"日级快照: {result['daily_file']} ({result['daily_size_bytes']} bytes)")
    print(f"quick_check: {result['quick_check']}")
    print(f"月级快照: {monthly_state} -> {result['monthly_dir']}")
    print(f"清理日级快照: {len(result['removed_files'])} 个")
    print(
        f"备份根占用: {result['backup_root_size_bytes']} bytes "
        f"({_human_size(result['backup_root_size_bytes'])})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())