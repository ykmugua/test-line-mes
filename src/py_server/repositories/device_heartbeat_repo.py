"""设备工位心跳仓储：按设备 + 工位保存 last_seen_at。"""

from __future__ import annotations

import time

from sqlalchemy import select

from .. import db, engine
from .base import Conn, with_conn, with_read_conn


table = engine.dashboard_device_heartbeats
devices = engine.devices


def _now_text(now_ts: int | None = None) -> tuple[int, str]:
    ts = int(now_ts if now_ts is not None else time.time())
    return ts, db.format_time(db.parse_ts(ts))


def _device(active: Conn, device_code: str) -> tuple[int, int]:
    row = active.execute(
        select(devices.c.id, devices.c.station_count).where(devices.c.device_code == device_code)
    ).fetchone()
    if row is None:
        raise KeyError(device_code)
    return int(row[0]), max(1, int(row[1] or 1))


def touch(
    device_id: str,
    station_no: int | None = None,
    *,
    conn: Conn | None = None,
    now_ts: int | None = None,
) -> int:
    """记录设备工位心跳；station_no 为空时兼容旧设备心跳，刷新该设备全部工位。"""
    ts, text = _now_text(now_ts)

    def _write(active: Conn) -> int:
        device_pk, station_count = _device(active, device_id)
        if station_no is None:
            stations = list(range(1, station_count + 1))
        else:
            station = int(station_no)
            if station <= 0 or station > station_count:
                raise ValueError(f"工位号 {station} 超出设备 {device_id} 的工位数")
            stations = [station]
        for station in stations:
            row = active.execute(
                select(table.c.device_id).where(
                    table.c.device_id == device_pk,
                    table.c.station_no == station,
                )
            ).fetchone()
            if row is None:
                active.execute(table.insert().values(
                    device_id=device_pk,
                    station_no=station,
                    last_seen_at=text,
                    created_at=text,
                    updated_at=text,
                ))
            else:
                active.execute(table.update().where(
                    table.c.device_id == device_pk,
                    table.c.station_no == station,
                ).values(last_seen_at=text, updated_at=text))
        return ts

    if conn is not None:
        return _write(conn)
    with with_conn() as own:
        return _write(own)


def last_seen_info(
    device_id: str,
    station_no: int = 1,
    *,
    conn: Conn | None = None,
) -> tuple[int | None, str]:
    """返回工位最后一次心跳的 epoch 秒和数据库时间字符串。"""
    def _read(active: Conn) -> tuple[int | None, str]:
        try:
            device_pk, station_count = _device(active, device_id)
        except KeyError:
            return None, ""
        station = int(station_no)
        if station <= 0 or station > station_count:
            return None, ""
        row = active.execute(
            select(table.c.last_seen_at).where(
                table.c.device_id == device_pk,
                table.c.station_no == station,
            )
        ).fetchone()
        text = str(row[0] or "") if row is not None else ""
        parsed = db.parse_ts(text)
        return (int(parsed.timestamp()) if parsed is not None else None), text

    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        return _read(own)


def last_seen_at(
    device_id: str,
    station_no: int = 1,
    *,
    conn: Conn | None = None,
) -> int | None:
    """返回最后一次心跳的 epoch 秒；没有心跳时返回 None。"""
    return last_seen_info(device_id, station_no, conn=conn)[0]
