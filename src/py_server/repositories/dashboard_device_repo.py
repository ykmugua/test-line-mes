"""测试数据看板：按工艺、设备工位保存显示配置，并对内使用代理键、对外使用业务编号。"""

from __future__ import annotations

from sqlalchemy import select

from .. import db, engine as eg
from .base import Conn, rows_to_dicts, with_conn, with_read_conn


def _public(row) -> dict:
    """返回 UI 使用的业务编号视图；数据库内部使用代理键和工位号。"""
    return {
        "process_code": str(row.get("process_code") or ""),
        "device_id": str(row.get("device_code") or ""),
        "station_no": int(row.get("station_no") if row.get("station_no") is not None else 0),
        "visible": bool(row.get("visible", 1)),
        "sort_order": int(row.get("sort_order") or 0),
    }


def _resolve_process(active: Conn, process_code: str) -> dict | None:
    row = active.execute(
        select(eg.processes.c.id, eg.processes.c.process_code).where(
            eg.processes.c.process_code == process_code,
        )
    ).fetchone()
    return None if row is None else {"id": int(row["id"]), "process_code": str(row["process_code"] or "")}


def _resolve_device(active: Conn, device_code: str) -> dict | None:
    row = active.execute(
        select(eg.devices.c.id, eg.devices.c.device_code, eg.devices.c.station_count).where(
            eg.devices.c.device_code == device_code,
        )
    ).fetchone()
    return None if row is None else {
        "id": int(row["id"]),
        "device_code": str(row["device_code"] or ""),
        "station_count": max(1, int(row.get("station_count") or 1)),
    }


def list_devices(process_code: str | None = None, *, conn: Conn | None = None) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        statement = select(eg.dashboard_devices)
        if process_code is not None:
            process = _resolve_process(active, process_code)
            if process is None:
                return []
            statement = statement.where(eg.dashboard_devices.c.process_id == process["id"])
        rows = active.execute(
            statement.order_by(
                eg.dashboard_devices.c.sort_order,
                eg.dashboard_devices.c.station_no,
                eg.dashboard_devices.c.id,
            )
        ).fetchall()
        return [_public(row) for row in rows_to_dicts(rows)]
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def ensure_devices(
    process_code: str,
    candidates: list[dict],
    *,
    conn: Conn | None = None,
) -> tuple[list[dict], int]:
    """补齐指定工艺的设备工位配置，不覆盖既有显示状态和顺序。"""
    def _ensure(active: Conn) -> tuple[list[dict], int]:
        process = _resolve_process(active, process_code)
        if process is None:
            return [], 0
        existing = rows_to_dicts(active.execute(
            select(eg.dashboard_devices).where(eg.dashboard_devices.c.process_id == process["id"])
        ).fetchall())
        existing_keys = {
            (int(row.get("device_id") or 0), int(row.get("station_no") if row.get("station_no") is not None else 0))
            for row in existing
        }
        next_order = max((int(row.get("sort_order") or 0) for row in existing), default=-1) + 1
        now = db.utc_now_iso()
        added = 0
        for candidate in candidates:
            device_code = str(candidate.get("device_id") or candidate.get("device_code") or "").strip()
            device = _resolve_device(active, device_code)
            raw_station = candidate.get("station_no")
            try:
                station_no = int(raw_station) if raw_station not in (None, "") else None
            except (TypeError, ValueError):
                station_no = None
            if device is None or station_no is None or station_no < 0 or station_no >= device["station_count"]:
                continue
            key = (device["id"], station_no)
            if key in existing_keys:
                continue
            existing_keys.add(key)
            active.execute(eg.dashboard_devices.insert().values(
                process_id=process["id"],
                process_code=process["process_code"],
                device_id=device["id"],
                device_code=device["device_code"],
                station_no=station_no,
                visible=1,
                sort_order=next_order,
                created_at=now,
                updated_at=now,
            ))
            next_order += 1
            added += 1
        return list_devices(process_code, conn=active), added
    if conn is not None:
        return _ensure(conn)
    with with_conn() as own:
        return _ensure(own)


def reorder_devices(
    process_code: str,
    stations: list[dict],
    *,
    conn: Conn | None = None,
) -> list[dict]:
    """保存指定工艺的设备工位显示顺序。"""
    def _reorder(active: Conn) -> list[dict]:
        process = _resolve_process(active, process_code)
        if process is None:
            return []
        rows = rows_to_dicts(active.execute(
            select(eg.dashboard_devices)
            .where(eg.dashboard_devices.c.process_id == process["id"])
            .order_by(eg.dashboard_devices.c.sort_order, eg.dashboard_devices.c.id)
        ).fetchall())
        by_key = {
            (int(row.get("device_id") or 0), int(row.get("station_no") if row.get("station_no") is not None else 0)): row
            for row in rows
        }
        ordered_keys: list[tuple[int, int]] = []
        seen: set[tuple[int, int]] = set()
        for station in stations:
            device = _resolve_device(active, str(station.get("device_id") or station.get("device_code") or ""))
            raw_station = station.get("station_no")
            if raw_station in (None, ""):
                raw_station = station.get("stationunit")
            try:
                station_no = int(raw_station) if raw_station not in (None, "") else None
            except (TypeError, ValueError):
                station_no = None
            if device is None or station_no is None or station_no < 0:
                continue
            key = (device["id"], station_no)
            if key in by_key and key not in seen:
                ordered_keys.append(key)
                seen.add(key)
        for row in rows:
            key = (int(row.get("device_id") or 0), int(row.get("station_no") if row.get("station_no") is not None else 0))
            if key not in seen:
                ordered_keys.append(key)
        now = db.utc_now_iso()
        for order, (device_pk, station_no) in enumerate(ordered_keys):
            active.execute(
                eg.dashboard_devices.update()
                .where(
                    eg.dashboard_devices.c.process_id == process["id"],
                    eg.dashboard_devices.c.device_id == device_pk,
                    eg.dashboard_devices.c.station_no == station_no,
                )
                .values(sort_order=order, updated_at=now)
            )
        return list_devices(process_code, conn=active)
    if conn is not None:
        return _reorder(conn)
    with with_conn() as own:
        return _reorder(own)


def set_visible(
    process_code: str,
    device_id: str,
    station_no: int,
    visible: bool,
    *,
    conn: Conn | None = None,
) -> bool:
    """设置指定工艺、设备、工位的看板卡片显示状态。"""
    def _update(active: Conn) -> bool:
        process = _resolve_process(active, process_code)
        device = _resolve_device(active, device_id)
        if process is None or device is None or station_no is None or station_no < 0:
            return False
        result = active.execute(
            eg.dashboard_devices.update()
            .where(
                eg.dashboard_devices.c.process_id == process["id"],
                eg.dashboard_devices.c.device_id == device["id"],
                eg.dashboard_devices.c.station_no == station_no,
            )
            .values(visible=1 if visible else 0, updated_at=db.utc_now_iso())
        )
        return bool(result.rowcount)
    if conn is not None:
        return _update(conn)
    with with_conn() as own:
        return _update(own)
