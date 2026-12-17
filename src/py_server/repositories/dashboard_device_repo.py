"""测试数据看板监控设备配置仓储。"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from .. import db, engine as eg
from .base import Conn, rows_to_dicts, with_conn, with_read_conn


def _public(row) -> dict:
    """返回 UI 使用的看板设备配置；工艺归属由主数据动态计算。"""
    return {
        "device_id": row["device_id"],
        "name": row["name"],
        "visible": bool(row.get("visible", 1)),
        "enable": bool(row.get("enable", 1)),
        "sort_order": int(row.get("sort_order") or 0),
    }


def list_devices(*, conn: Conn | None = None) -> list[dict]:
    """按展示顺序读取监控设备配置，包含暂未绑定工艺的休眠行。"""
    def _query(active: Conn) -> list[dict]:
        rows = active.execute(
            select(eg.dashboard_devices)
            .order_by(eg.dashboard_devices.c.sort_order, eg.dashboard_devices.c.id)
        ).fetchall()
        return [_public(row) for row in rows_to_dicts(rows)]
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def replace_devices(rows: list[dict], *, conn: Conn | None = None) -> list[dict]:
    """整表替换看板监控设备配置，保留调用方未提供的显示开关。"""
    def _replace(active: Conn) -> list[dict]:
        now = db.utc_now_iso()
        existing_rows = {
            str(row.get("device_id") or ""): row
            for row in rows_to_dicts(active.execute(select(eg.dashboard_devices)).fetchall())
        }
        keep: set[str] = set()
        for order, row in enumerate(rows):
            device_id = str(row.get("device_id") or "").strip()
            if not device_id:
                continue
            keep.add(device_id)
            existing = existing_rows.get(device_id)
            values = dict(
                name=str(row.get("name") or device_id).strip(),
                visible=int(bool(row.get("visible", existing.get("visible", 1) if existing else 1))),
                enable=int(bool(row.get("enable", existing.get("enable", 1) if existing else 1))),
                sort_order=order,
                created_at=existing.get("created_at") or now if existing else now,
                updated_at=now,
            )
            if existing is None:
                active.execute(eg.dashboard_devices.insert().values(device_id=device_id, **values))
            else:
                active.execute(
                    eg.dashboard_devices.update()
                    .where(eg.dashboard_devices.c.id == existing["id"])
                    .values(**values)
                )
        active.execute(
            eg.dashboard_devices.delete()
            .where(eg.dashboard_devices.c.device_id.notin_(keep))
        )
        return list_devices(conn=active)
    if conn is not None:
        return _replace(conn)
    with with_conn() as own:
        return _replace(own)


def ensure_devices(candidates: list[dict], *, conn: Conn | None = None) -> tuple[list[dict], int]:
    """补充尚不存在的监控设备，不覆盖既有名称、显示状态和顺序。"""
    def _ensure(active: Conn) -> tuple[list[dict], int]:
        existing = rows_to_dicts(active.execute(select(eg.dashboard_devices)).fetchall())
        existing_ids = {str(row.get("device_id") or "") for row in existing}
        next_order = max((int(row.get("sort_order") or 0) for row in existing), default=-1) + 1
        now = db.utc_now_iso()
        added = 0
        for candidate in candidates:
            device_id = str(candidate.get("device_id") or "").strip()
            if not device_id or device_id in existing_ids:
                continue
            existing_ids.add(device_id)
            active.execute(eg.dashboard_devices.insert().values(
                device_id=device_id,
                name=str(candidate.get("name") or device_id).strip() or device_id,
                visible=1,
                enable=1,
                sort_order=next_order,
                created_at=now,
                updated_at=now,
            ))
            next_order += 1
            added += 1
        return list_devices(conn=active), added
    if conn is not None:
        return _ensure(conn)
    with with_conn() as own:
        return _ensure(own)


def reorder_devices(device_ids: list[str], *, conn: Conn | None = None) -> list[dict]:
    """只调整给定设备在前，其余休眠或旧设备保持相对顺序跟随。"""
    def _reorder(active: Conn) -> list[dict]:
        rows = rows_to_dicts(active.execute(
            select(eg.dashboard_devices)
            .order_by(eg.dashboard_devices.c.sort_order, eg.dashboard_devices.c.id)
        ).fetchall())
        by_id = {str(row.get("device_id") or ""): row for row in rows}
        ordered_ids: list[str] = []
        seen: set[str] = set()
        for raw_id in device_ids:
            device_id = str(raw_id or "")
            if device_id in by_id and device_id not in seen:
                ordered_ids.append(device_id)
                seen.add(device_id)
        for row in rows:
            device_id = str(row.get("device_id") or "")
            if device_id not in seen:
                ordered_ids.append(device_id)
        now = db.utc_now_iso()
        for order, device_id in enumerate(ordered_ids):
            active.execute(
                eg.dashboard_devices.update()
                .where(eg.dashboard_devices.c.device_id == device_id)
                .values(sort_order=order, updated_at=now)
            )
        return list_devices(conn=active)
    if conn is not None:
        return _reorder(conn)
    with with_conn() as own:
        return _reorder(own)


def set_visible(device_id: str, visible: bool, *, conn: Conn | None = None) -> bool:
    """设置单个监控设备是否显示看板卡片，不影响设备开启状态。"""
    def _update(active: Conn) -> bool:
        result = active.execute(
            eg.dashboard_devices.update()
            .where(eg.dashboard_devices.c.device_id == device_id)
            .values(visible=1 if visible else 0, updated_at=db.utc_now_iso())
        )
        return bool(result.rowcount)
    if conn is not None:
        return _update(conn)
    with with_conn() as own:
        return _update(own)


def set_enabled(device_id: str, enabled: bool, *, conn: Conn | None = None) -> bool:
    """设置单个监控设备的开启状态。"""
    def _update(active: Conn) -> bool:
        result = active.execute(
            eg.dashboard_devices.update()
            .where(eg.dashboard_devices.c.device_id == device_id)
            .values(enable=1 if enabled else 0, updated_at=db.utc_now_iso())
        )
        return bool(result.rowcount)
    if conn is not None:
        return _update(conn)
    with with_conn() as own:
        return _update(own)


def is_enabled(device_id: str, *, conn: Conn | None = None) -> bool | None:
    """返回配置中的设备开启状态；设备不在配置中返回 None。"""
    def _read(active: Conn) -> bool | None:
        row = active.execute(
            select(eg.dashboard_devices.c.enable).where(
                eg.dashboard_devices.c.device_id == device_id,
            )
        ).fetchone()
        if row is None:
            return None
        return bool(row[0])
    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        return _read(own)


def migrate_from_json(path: Path, *, conn: Conn | None = None) -> int:
    """从旧 device_config.json 迁移配置；仅在目标表为空时写入。"""
    if not path.exists():
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    rows = list(data.get("devices") or [])
    if not rows:
        return 0

    def _run(active: Conn) -> int:
        if active.execute(select(eg.dashboard_devices.c.id).limit(1)).fetchone() is not None:
            return 0
        replace_devices(rows, conn=active)
        return len(rows)

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)
