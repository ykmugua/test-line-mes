"""产品进站校验的只读查询：新版字段。"""

from __future__ import annotations

from sqlalchemy import select

from .. import constants, engine as eg
from . import process_resource_repo
from .base import Conn


def _row_dict(row) -> dict:
    """把 SQLAlchemy 行或适配后的 Row 统一转为 dict。"""
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    if mapping is not None:
        return dict(mapping)
    keys = getattr(row, "keys", None)
    if callable(keys):
        return {key: row[key] for key in keys()}
    return dict(row)


def find_active_product(conn: Conn, barcode: str) -> dict | None:
    """读取当前在制工件，并合并产品型号、工艺和当前工序快照。"""
    wp = conn.execute(select(eg.flow_workpieces).where(eg.flow_workpieces.c.barcode == barcode)).fetchone()
    if wp is None:
        return None
    wp_data = _row_dict(wp)
    active = conn.execute(
        select(eg.flow_active_components).where(eg.flow_active_components.c.workpiece_id == wp_data.get("id"))
    ).fetchone()
    if active is None:
        return None
    active_data = _row_dict(active)
    overview = conn.execute(
        select(eg.flow_product_overview).where(eg.flow_product_overview.c.workpiece_id == wp_data.get("id"))
    ).fetchone()
    overview_data = _row_dict(overview)
    return {
        **wp_data,
        **active_data,
        "componentcode": wp_data.get("component_code") or "",
        "process_code": overview_data.get("process_code") or "",
        "current_step": overview_data.get("current_step") or "",
        "traycode": active_data.get("traycode") or constants.MISSING_VALUE,
        "tray_slot": "" if active_data.get("tray_slot") is None else active_data.get("tray_slot"),
    }


def find_component_code(conn: Conn, barcode: str) -> str:
    row = conn.execute(select(eg.flow_workpieces.c.component_code).where(eg.flow_workpieces.c.barcode == barcode)).fetchone()
    return str(row[0] or "") if row is not None else ""


def find_process_for_product(conn: Conn, componentcode: str) -> dict | None:
    """按新组件程序绑定反推第一个可用工艺。"""
    rows = process_resource_repo.usable_processes_for_component(conn, componentcode)
    rows.sort(key=lambda item: (int(item.get("id") or 0), str(item.get("process_code") or "")))
    return rows[0] if rows else None


def find_process_route(conn: Conn, process_code: str, step_no: str) -> dict | None:
    row = conn.execute(
        select(eg.process_routes)
        .where(
            eg.process_routes.c.process_code == process_code,
            eg.process_routes.c.step_no == step_no,
            eg.process_routes.c.deleted == 0,
        )
    ).fetchone()
    if row is None:
        return None
    data = _row_dict(row)
    next_sequence = int(data.get("sequence_no") or 0) + 1
    next_row = conn.execute(
        select(eg.process_routes.c.step_no).where(
            eg.process_routes.c.process_code == process_code,
            eg.process_routes.c.sequence_no == next_sequence,
            eg.process_routes.c.deleted == 0,
        )
    ).fetchone()
    data["success_next_step"] = str(next_row[0]) if next_row is not None else constants.NEXT_END
    data["fail_next_step"] = constants.NEXT_LOCK
    return data


def find_step_for_station(
    conn: Conn,
    process_code: str,
    device_model: str,
    station_no: int,
) -> str:
    """按工序设备型号层与工位治具表匹配工序。"""
    return process_resource_repo.find_step_for_station(conn, process_code, device_model, station_no)


def find_first_step(conn: Conn, process_code: str) -> str:
    """按 sequence_no 返回串行工艺路线的第一道工序。"""
    row = conn.execute(
        select(eg.process_routes.c.step_no)
        .where(
            eg.process_routes.c.process_code == process_code,
            eg.process_routes.c.deleted == 0,
        )
        .order_by(eg.process_routes.c.sequence_no, eg.process_routes.c.id)
        .limit(1)
    ).fetchone()
    return str(row[0]) if row is not None and row[0] is not None else ""


def find_step_configuration(conn: Conn, process_code: str, step_no: str) -> dict | None:
    """读取工序当前有效的载具型号和设备工位治具配置。"""
    return process_resource_repo.find_step_configuration(conn, process_code, step_no)


def find_device(conn: Conn, station: str) -> dict | None:
    row = conn.execute(
        select(eg.devices).where(
            eg.devices.c.device_code == station,
            eg.devices.c.deleted == 0,
        )
    ).fetchone()
    return _row_dict(row) if row is not None else None


def find_fixture(conn: Conn, fixturecode: str) -> dict | None:
    row = conn.execute(
        select(eg.fixtures).where(
            eg.fixtures.c.fixture_code == fixturecode,
            eg.fixtures.c.deleted == 0,
        )
    ).fetchone()
    return _row_dict(row) if row is not None else None


def find_tray(conn: Conn, traycode: str) -> dict | None:
    row = conn.execute(
        select(eg.trays).where(
            eg.trays.c.traycode == traycode,
            eg.trays.c.deleted == 0,
        )
    ).fetchone()
    return _row_dict(row) if row is not None else None


def upstream_devices(conn: Conn, componentcode: str, station: str) -> list[str]:
    from . import upstream_repo
    return upstream_repo.upstream_devices(conn, componentcode, station)


def has_trusted_pass(conn: Conn, *, barcode: str, device_id: str, componentcode: str) -> bool:
    from . import upstream_repo
    return upstream_repo.has_trusted_pass(conn, workpiece=barcode, device_id=device_id, product=componentcode)
