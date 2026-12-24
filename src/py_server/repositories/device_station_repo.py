"""工位启用状态仓储。"""

from __future__ import annotations

from sqlalchemy import select

from .. import db, engine as eg
from .base import Conn, with_conn, with_read_conn


states = eg.device_station_states
devices = eg.devices


def _dict(row) -> dict:
    if row is None:
        return {}
    return dict(row)


def _device(active: Conn, device_code: str) -> dict | None:
    row = active.execute(
        select(
            devices.c.id,
            devices.c.device_code,
            devices.c.device_name,
            devices.c.station_count,
            devices.c.enabled,
        ).where(devices.c.device_code == device_code)
    ).fetchone()
    return _dict(row) or None


def _station_no(raw: int | str) -> int:
    try:
        station_no = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("工位号必须是非负整数") from exc
    if station_no < 0:
        raise ValueError("工位号必须是非负整数")
    return station_no


def _station_count(raw: int | str) -> int:
    try:
        count = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("设备工位数必须是大于 0 的整数") from exc
    if count <= 0:
        raise ValueError("设备工位数必须是大于 0 的整数")
    return count


def sync_device_stations(
    conn: Conn,
    device_pk: int,
    station_count: int,
    *,
    updated_at: str | None = None,
) -> bool:
    """按设备工位数补齐 0..N-1 工位状态，并删除超出当前工位数的旧记录。"""
    count = _station_count(station_count)
    device_id = int(device_pk)
    deleted = conn.execute(
        states.delete().where(
            states.c.device_id == device_id,
            states.c.station_no >= count,
        )
    ).rowcount or 0
    existing = {
        int(row[0])
        for row in conn.execute(
            select(states.c.station_no).where(states.c.device_id == device_id)
        ).fetchall()
    }
    now = updated_at or db.utc_now_iso()
    inserted = 0
    for station_no in range(0, count):
        if station_no in existing:
            continue
        conn.execute(states.insert().values(
            device_id=device_id,
            station_no=station_no,
            enabled=1,
            updated_at=now,
        ))
        inserted += 1
    return bool(deleted or inserted)


def sync_all_device_stations(conn: Conn) -> bool:
    """为全部未删除设备补齐当前工位状态，并清理越界工位记录。"""
    rows = conn.execute(
        select(devices.c.id, devices.c.station_count)
        .where(devices.c.deleted == 0)
    ).fetchall()
    now = db.utc_now_iso()
    changed = False
    for row in rows:
        if sync_device_stations(conn, int(row[0]), max(1, int(row[1] or 1)), updated_at=now):
            changed = True
    return changed


def station_enabled_map(conn: Conn, device_ids: list[int]) -> dict[int, dict[int, bool]]:
    """批量读取工位启用状态；未写入记录的工位由调用方按默认启用处理。"""
    ids = sorted({int(device_id) for device_id in device_ids if device_id is not None})
    if not ids:
        return {}
    rows = conn.execute(
        select(states.c.device_id, states.c.station_no, states.c.enabled)
        .where(states.c.device_id.in_(ids))
    ).fetchall()
    result: dict[int, dict[int, bool]] = {}
    for row in rows:
        result.setdefault(int(row[0]), {})[int(row[1])] = bool(row[2])
    return result


def get_station_state(device_code: str, station_no: int | str, *, conn: Conn | None = None) -> dict | None:
    """读取工位启用状态；没有状态记录时默认启用。"""
    def _read(active: Conn) -> dict | None:
        device = _device(active, device_code)
        if device is None:
            return None
        station = _station_no(station_no)
        count = max(1, int(device.get("station_count") or 1))
        if station >= count:
            return None
        row = active.execute(
            select(states.c.enabled).where(
                states.c.device_id == int(device["id"]),
                states.c.station_no == station,
            )
        ).fetchone()
        station_enabled = bool(row[0]) if row is not None else True
        device_enabled = bool(device.get("enabled"))
        return {
            "device_id": str(device.get("device_code") or device_code),
            "device_pk": int(device["id"]),
            "station_no": station,
            "station_count": count,
            "station_enabled": station_enabled,
            "device_enabled": device_enabled,
            "enabled": device_enabled and station_enabled,
        }

    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        return _read(own)


def set_station_enabled(
    device_code: str,
    station_no: int | str,
    enabled: bool,
    *,
    conn: Conn | None = None,
) -> dict | None:
    """设置工位启用/禁用状态；设备或工位不存在时返回 None。"""
    def _write(active: Conn) -> dict | None:
        device = _device(active, device_code)
        if device is None:
            return None
        station = _station_no(station_no)
        count = max(1, int(device.get("station_count") or 1))
        if station >= count:
            return None
        now = db.utc_now_iso()
        row = active.execute(
            select(states.c.id).where(
                states.c.device_id == int(device["id"]),
                states.c.station_no == station,
            )
        ).fetchone()
        if row is None:
            active.execute(states.insert().values(
                device_id=int(device["id"]),
                station_no=station,
                enabled=1 if enabled else 0,
                updated_at=now,
            ))
        else:
            active.execute(states.update().where(states.c.id == int(row[0])).values(
                enabled=1 if enabled else 0,
                updated_at=now,
            ))
        return get_station_state(device_code, station, conn=active)

    if conn is not None:
        return _write(conn)
    with with_conn() as own:
        return _write(own)
