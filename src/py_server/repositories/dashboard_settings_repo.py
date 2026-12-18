"""看板阈值配置仓储。"""

from __future__ import annotations

from sqlalchemy import select

from .. import constants, db, engine as eg
from .base import Conn, with_conn, with_read_conn


table = eg.dashboard_settings
DEFAULTS = {
    "heartbeat_timeout_seconds": constants.DEVICE_HEARTBEAT_TIMEOUT_SECONDS,
    "idle_threshold_seconds": constants.DEVICE_IDLE_THRESHOLD_SECONDS,
}


def _public(row) -> dict:
    return {
        "heartbeat_timeout_seconds": max(1, int(row.get("heartbeat_timeout_seconds") or DEFAULTS["heartbeat_timeout_seconds"])),
        "idle_threshold_seconds": max(1, int(row.get("idle_threshold_seconds") or DEFAULTS["idle_threshold_seconds"])),
    }


def _read(active: Conn) -> dict:
    row = active.execute(select(table).where(table.c.id == 1)).fetchone()
    if row is None:
        now = db.utc_now_iso()
        active.execute(table.insert().values(
            id=1,
            heartbeat_timeout_seconds=DEFAULTS["heartbeat_timeout_seconds"],
            idle_threshold_seconds=DEFAULTS["idle_threshold_seconds"],
            updated_at=now,
        ))
        row = active.execute(select(table).where(table.c.id == 1)).fetchone()
    return _public(dict(row) if row is not None else DEFAULTS)


def get_settings(*, conn: Conn | None = None) -> dict:
    """读取看板阈值；不存在时自动写入默认行。"""
    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        row = own.execute(select(table).where(table.c.id == 1)).fetchone()
        if row is not None:
            return _public(dict(row))
    with with_conn() as own:
        return _read(own)


def update_settings(
    heartbeat_timeout_seconds: int,
    idle_threshold_seconds: int,
    *,
    conn: Conn | None = None,
) -> dict:
    """保存看板阈值；两个参数均必须是正整数。"""
    heartbeat = int(heartbeat_timeout_seconds)
    idle = int(idle_threshold_seconds)
    if heartbeat <= 0:
        raise ValueError("离线判定阈值必须是正整数")
    if idle <= 0:
        raise ValueError("空闲判定阈值必须是正整数")

    def _write(active: Conn) -> dict:
        now = db.utc_now_iso()
        row = active.execute(select(table.c.id).where(table.c.id == 1)).fetchone()
        if row is None:
            active.execute(table.insert().values(
                id=1,
                heartbeat_timeout_seconds=heartbeat,
                idle_threshold_seconds=idle,
                updated_at=now,
            ))
        else:
            active.execute(table.update().where(table.c.id == 1).values(
                heartbeat_timeout_seconds=heartbeat,
                idle_threshold_seconds=idle,
                updated_at=now,
            ))
        return _read(active)

    if conn is not None:
        return _write(conn)
    with with_conn() as own:
        return _write(own)
