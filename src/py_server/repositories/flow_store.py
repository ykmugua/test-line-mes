"""新版 Flow 模块仓储：工件档案、当前在制、流转快照与审计日志。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from .. import constants, db, engine as eg
from ..quick_search import SearchField, filter_rows as _quick_filter
from .base import Conn, resolve_device_code, resolve_device_id, rows_to_dicts, with_conn, with_read_conn

DEFAULT_QUERY_LIMIT = 50
FLOW_SENTINEL_REMARK = "内置流转标记，不显示"


def _display_ordinal(value: Any) -> str:
    if value is None or value == "":
        return ""
    try:
        return str(int(value) + 1)
    except (TypeError, ValueError):
        return str(value)


def _display_result(value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        normalized = value.strip().upper()
        if normalized in {"PASS", "1", "TRUE"}:
            return "PASS"
        if normalized in {"FAIL", "0", "FALSE"}:
            return "FAIL"
    try:
        return "PASS" if int(value) == 1 else "FAIL" if int(value) == 0 else str(value)
    except (TypeError, ValueError):
        return str(value)


FLOW_SEARCH_FIELDS = (
    SearchField("barcode", ("工件条码",)),
    SearchField("component_code", ("产品型号",)),
    SearchField("process_code", ("工艺",)),
    SearchField("flow_status", ("流转状态",)),
    SearchField("current_step", ("当前工序",)),
    SearchField("next_step", ("下一工序",)),
    SearchField("tray_code", ("载具号",)),
    SearchField("tray_slot", ("仓位",), display=_display_ordinal, ordinal=True),
    SearchField("last_event_type", ("最近事件",)),
    SearchField("last_event_note", ("最近说明",)),
    SearchField("updated_at", ("更新时间",)),
    SearchField("last_test_result", display=_display_result),
    SearchField("last_test_device_code"),
    SearchField("latest_event_device_code"),
)
SYSTEM_ACTIONS = {"托盘解绑", "载具解绑", "工件释放", "工件下线", "手动入站", "手动解锁"}
UNKNOWN_COMPONENT_CODE = ""


def _dict(row) -> dict:
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)



def _lookup_id(conn: Conn, table, code_col: str, code) -> int | None:
    if not code:
        return None
    row = conn.execute(select(table.c.id).where(table.c[code_col] == code)).fetchone()
    return int(row[0]) if row is not None else None

def get_or_create_workpiece(conn: Conn, barcode: str, component_code: str, now: str) -> dict:
    component_code = component_code or UNKNOWN_COMPONENT_CODE
    if not component_code:
        raise KeyError("componentcode 未注册：（空值）")
    component = conn.execute(
        select(eg.components.c.id).where(eg.components.c.component_code == component_code)
    ).fetchone()
    if component is None:
        raise KeyError(f"componentcode 未注册：{component_code}")
    component_id = int(component[0])
    row = conn.execute(
        select(eg.flow_workpieces).where(eg.flow_workpieces.c.barcode == barcode)
    ).fetchone()
    if row is not None:
        return _dict(row)
    conn.execute(eg.flow_workpieces.insert().values(
        barcode=barcode,
        component_id=component_id,
        component_code=component_code,
        workpiece_status="PENDING",
        is_locked=0,
        lock_reason=None,
        locked_at=None,
        lock_device_id=None,
        created_at=now,
        updated_at=now,
    ))
    pk = conn.inserted_primary_key
    workpiece_id = int(pk[0]) if pk and pk[0] is not None else 0
    if not workpiece_id:
        row = conn.execute(select(eg.flow_workpieces.c.id).where(eg.flow_workpieces.c.barcode == barcode)).fetchone()
        workpiece_id = int(row[0]) if row is not None else 0
    return {
        "id": int(workpiece_id), "barcode": barcode, "component_code": component_code,
        "workpiece_status": "PENDING", "is_locked": 0, "lock_reason": None,
    }


def get_workpiece(conn: Conn, barcode: str) -> dict | None:
    row = conn.execute(select(eg.flow_workpieces).where(eg.flow_workpieces.c.barcode == barcode)).fetchone()
    return _dict(row) if row is not None else None


def set_workpiece_status(conn: Conn, barcode: str, *, status: str, locked: bool | None = None,
                         lock_reason: str | None = None, lock_device_id: str | None = None,
                         now: str | None = None) -> None:
    internal_lock_device_id = None
    if lock_device_id:
        try:
            internal_lock_device_id = resolve_device_id(conn, lock_device_id)[0]
        except KeyError:
            internal_lock_device_id = None
    values: dict[str, Any] = {"workpiece_status": status, "updated_at": now or db.utc_now_iso()}
    if locked is not None:
        values["is_locked"] = int(locked)
    if lock_reason is not None:
        values["lock_reason"] = lock_reason
    if locked is False:
        values["lock_reason"] = None
        values["locked_at"] = None
        values["lock_device_id"] = None
    if locked is True:
        values["locked_at"] = now or db.utc_now_iso()
        values["lock_device_id"] = internal_lock_device_id if lock_device_id else None
    conn.execute(eg.flow_workpieces.update().where(eg.flow_workpieces.c.barcode == barcode).values(**values))


def list_locked(conn: Conn | None = None) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        rows = rows_to_dicts(active.execute(
            select(eg.flow_workpieces).where(eg.flow_workpieces.c.is_locked == 1)
        ).fetchall())
        overviews = {row["workpiece_id"]: row for row in _overview_rows(active)}
        result = []
        for row in rows:
            overview = overviews.get(row["id"], {})
            result.append({
                **row,
                "workpiece": row["barcode"],
                "product": row["component_code"],
                "status": row["workpiece_status"],
                "barcode": row["barcode"],
                "componentcode": row["component_code"],
                "process_code": overview.get("process_code") or "",
                "traycode": "",
                "tray_slot": "",
                "board_status": constants.BOARD_LOCK,
                "current_step": overview.get("current_step") or "",
                "next_step": overview.get("next_step") or "",
                "last_report_device": resolve_device_code(active, overview.get("last_test_device_id")) if overview.get("last_test_device_id") else "",
                "last_report_note": row.get("lock_reason") or "",
                "updated_at": row.get("updated_at") or "",
                "active": False,
            })
        return result
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def _overview_rows(conn: Conn) -> list[dict]:
    return rows_to_dicts(conn.execute(select(eg.flow_product_overview)).fetchall())


def refresh_overview_snapshot(conn: Conn, *, barcode: str) -> None:
    """按新版 Excel 来源刷新工件当前快照。

    测试摘要取最新测试报告；事件摘要取最新流转事件。只更新快照，不新增历史。
    """
    wp = get_workpiece(conn, barcode)
    if wp is None:
        return
    overview = conn.execute(
        select(eg.flow_product_overview)
        .where(eg.flow_product_overview.c.workpiece_id == wp["id"])
    ).fetchone()
    if overview is None:
        return
    values: dict[str, Any] = {}
    latest_report = conn.execute(
        select(eg.test_records)
        .where(eg.test_records.c.workpiece_id == wp["id"])
        .order_by(eg.test_records.c.create_time.desc(), eg.test_records.c.id.desc())
        .limit(1)
    ).fetchone()
    if latest_report is not None:
        report = _dict(latest_report)
        report_device_code = str(report.get("device_code") or "")
        if not report_device_code and report.get("device_id"):
            report_device_code = str(resolve_device_code(conn, report.get("device_id")) or "")
        values.update({
            "last_test_result": report.get("result"),
            "last_test_device_id": report.get("device_id"),
            "last_test_device_code": report_device_code,
            "last_test_at": report.get("create_time"),
        })
    latest_event = conn.execute(
        select(eg.flow_product_route_logs)
        .where(eg.flow_product_route_logs.c.workpiece_id == wp["id"])
        .order_by(eg.flow_product_route_logs.c.occurred_at.desc(), eg.flow_product_route_logs.c.id.desc())
        .limit(1)
    ).fetchone()
    if latest_event is not None:
        event = _dict(latest_event)
        values.update({
            "last_event_type": event.get("event_type"),
            "last_event_note": event.get("note"),
        })
    if not values:
        return
    values["updated_at"] = db.utc_now_iso()
    conn.execute(
        eg.flow_product_overview.update()
        .where(eg.flow_product_overview.c.workpiece_id == wp["id"])
        .values(**values)
    )


def get_or_create_overview(conn: Conn, *, barcode: str, process_code: str,
                           flow_status: str = constants.FLOW_STATUS_NOT_ENTERED, current_step: str | None = None,
                           next_step: str | None = None, now: str | None = None) -> dict:
    """工件入站时建立/更新唯一流转快照；历史只写 route log。"""
    wp = get_workpiece(conn, barcode)
    if wp is None:
        wp = get_or_create_workpiece(conn, barcode, process_code, now or db.utc_now_iso())
    def _validate_ref(value: str | None, table, field: str, label: str) -> str | None:
        if not value or value in constants.INTERNAL_FLOW_STEP_NOS:
            return value or None
        if conn.execute(select(table.c.id).where(table.c[field] == value)).fetchone() is None:
            raise KeyError(f"{label} 未注册：{value}")
        return value
    process_code = _validate_ref(process_code, eg.processes, "process_code", "process_code") or ""
    current_step = _validate_ref(current_step, eg.steps, "step_no", "step_no")
    next_step = _validate_ref(next_step, eg.steps, "step_no", "step_no")
    row = conn.execute(
        select(eg.flow_product_overview).where(eg.flow_product_overview.c.workpiece_id == wp["id"])
    ).fetchone()
    values = {
        "process_id": _lookup_id(conn, eg.processes, "process_code", process_code),
        "process_code": process_code,
        "flow_status": flow_status,
        "current_step_id": _lookup_id(conn, eg.steps, "step_no", current_step),
        "current_step": current_step,
        "next_step_id": _lookup_id(conn, eg.steps, "step_no", next_step),
        "next_step": next_step,
        "updated_at": now or db.utc_now_iso(),
    }
    if row is None:
        conn.execute(eg.flow_product_overview.insert().values(
            workpiece_id=wp["id"], **values,
        ))
    else:
        conn.execute(eg.flow_product_overview.update()
                     .where(eg.flow_product_overview.c.workpiece_id == wp["id"])
                     .values(**values))
    return get_overview_by_barcode(barcode, conn=conn) or values


def _assemble_overview_item(
    row: dict, wp: dict, active_data: dict, latest_event: dict | None, device_codes: dict[int, str]
) -> dict:
    """组装单条流转台账行。

    _overview_items 与 _overview_item_by_barcode 共用本函数；字段派生逻辑
    （board_status、tray/最新事件覆盖、设备编号解析等）只在这里定义一处，
    任何变化两处路径自动同步，不要复制派生逻辑。
    """

    def device_code(device_id: Any) -> str:
        try:
            internal_id = int(device_id)
        except (TypeError, ValueError):
            return str(device_id or "")
        return device_codes.get(internal_id, str(internal_id))

    row_device_code = (
        device_code(row.get("last_test_device_id"))
        if row.get("last_test_device_id") else ""
    )
    item = {
        **row,
        "barcode": wp.get("barcode") or "",
        "component_code": wp.get("component_code") or "",
        "tray_code": active_data.get("traycode") or constants.MISSING_VALUE,
        "tray_slot": (
            active_data.get("tray_slot")
            if active_data.get("tray_slot") is not None
            else constants.MISSING_VALUE
        ),
        "lock_status": "LOCKED" if wp.get("is_locked") else "NORMAL",
        "last_test_device_id": row.get("last_test_device_id") or "",
        "last_test_device_code": row_device_code,
        # 兼容其他页面沿用旧字段；产品查询 UI 使用上方新字段。
        "componentcode": wp.get("component_code") or "",
        "traycode": active_data.get("traycode") or "",
        "board_status": constants.BOARD_LOCK if wp.get("is_locked") else (
            constants.BOARD_FINAL if row.get("flow_status") in {
                constants.FLOW_STATUS_COMPLETED,
                constants.FLOW_STATUS_OFFLINE,
            } else constants.BOARD_NORMAL
        ),
        "last_report_device": row_device_code,
        "last_report_note": row.get("last_event_note") or "",
    }
    if latest_event is not None:
        event_device = str(latest_event.get("device_code") or "")
        if not event_device and latest_event.get("device_id"):
            event_device = device_code(latest_event.get("device_id"))
        item["flow_status"] = str(latest_event.get("flow_status_after") or "")
        item["current_step"] = str(
            latest_event.get("to_step")
            or latest_event.get("from_step")
            or ""
        )
        item["tray_code"] = str(latest_event.get("traycode") or "")
        item["traycode"] = item["tray_code"]
        item["tray_slot"] = (
            "" if latest_event.get("tray_slot") is None
            else str(latest_event.get("tray_slot"))
        )
        item["latest_event_device_code"] = event_device
        item["last_test_device_code"] = event_device
        item["last_event_type"] = str(latest_event.get("event_type") or "")
        item["last_event_note"] = str(latest_event.get("note") or "")
        item["updated_at"] = str(latest_event.get("occurred_at") or "")
        item["last_test_at"] = str(latest_event.get("occurred_at") or "")
    return item


def _overview_items(active: Conn) -> list[dict]:
    """组装全库流转台账行；最新事件覆盖快照，排序字段与展示保持一致。

    单行字段派生在 _assemble_overview_item；快路径 _overview_item_by_barcode
    与本函数共用同一组装逻辑。
    """
    workpieces = {
        row["id"]: row
        for row in rows_to_dicts(active.execute(select(eg.flow_workpieces)).fetchall())
    }
    active_rows = {
        row["workpiece_id"]: row
        for row in rows_to_dicts(active.execute(select(eg.flow_active_components)).fetchall())
    }
    device_codes = {
        int(row["id"]): str(row.get("device_code") or "")
        for row in rows_to_dicts(active.execute(
            select(eg.devices.c.id, eg.devices.c.device_code)
        ).fetchall())
    }

    latest_events: dict[Any, dict] = {}
    event_rows = rows_to_dicts(active.execute(
        select(eg.flow_product_route_logs).order_by(
            eg.flow_product_route_logs.c.occurred_at.desc(),
            eg.flow_product_route_logs.c.id.desc(),
        )
    ).fetchall())
    for event in event_rows:
        latest_events.setdefault(event.get("workpiece_id"), event)

    items: list[dict] = []
    for row in _overview_rows(active):
        items.append(_assemble_overview_item(
            row,
            workpieces.get(row.get("workpiece_id"), {}),
            active_rows.get(row.get("workpiece_id"), {}),
            latest_events.get(row.get("workpiece_id")),
            device_codes,
        ))
    return items


def _flow_sort_key(row: dict) -> tuple[str, int]:
    raw_id = row.get("id")
    try:
        row_id = int(raw_id or 0)
    except (TypeError, ValueError):
        row_id = 0
    return (str(row.get("updated_at") or ""), row_id)


def _has_text(value: str | None) -> bool:
    return bool(str(value or "").strip())


def list_overview(*, barcode: str | None = None, componentcode: str | None = None,
                  traycode: str | None = None, tray_slot: str | None = None,
                  device: str | None = None, board_status: str | None = None,
                  current_step: str | None = None, process_code: str | None = None,
                  quick_search: str | None = None, limit: int | None = None,
                  default_limit: int | None = DEFAULT_QUERY_LIMIT,
                  conn: Conn | None = None) -> list[dict]:
    """返回 flow_product_overview 新字段视图。

    无条件且未显式传 limit 时只返回最新 ``default_limit`` 条（默认 50）。
    任一筛选条件或快速搜索生效时在整库范围筛选并返回全部匹配项，除非
    调用方显式传 limit。内部需要全量快照时可传 ``default_limit=None``。
    """
    if limit is not None and limit < 0:
        raise ValueError("limit 不能为负数")
    has_filters = any((
        _has_text(barcode), _has_text(componentcode), _has_text(traycode),
        tray_slot is not None and str(tray_slot) != "",
        _has_text(device), _has_text(board_status), _has_text(current_step),
        _has_text(process_code),
    ))
    has_quick = _has_text(quick_search)
    effective_limit = limit if limit is not None else (
        None if has_filters or has_quick else default_limit
    )

    def _query(active: Conn) -> list[dict]:
        rows: list[dict] = []
        for item in _overview_items(active):
            if _has_text(barcode) and str(item.get("barcode") or "") != str(barcode):
                continue
            if _has_text(componentcode) and item.get("component_code") != componentcode:
                continue
            if _has_text(traycode) and str(item.get("tray_code") or "") != str(traycode):
                continue
            if tray_slot is not None and str(tray_slot) != "" and str(item.get("tray_slot")) != str(tray_slot):
                continue
            if _has_text(device) and str(
                item.get("latest_event_device_code")
                or item.get("last_test_device_code")
                or item.get("last_test_device_id")
                or ""
            ) != str(device):
                continue
            if _has_text(board_status) and str(item.get("flow_status") or "").lower() != str(board_status).lower():
                continue
            if _has_text(current_step) and str(item.get("current_step") or "") != str(current_step):
                continue
            if _has_text(process_code) and str(item.get("process_code") or "") != str(process_code):
                continue
            rows.append(item)
        rows = _quick_filter(rows, quick_search, FLOW_SEARCH_FIELDS)
        rows.sort(key=_flow_sort_key, reverse=True)
        if effective_limit is not None:
            return rows[:effective_limit]
        return rows
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def filter_options(*, conn: Conn | None = None) -> dict:
    """从全库流转台账取去重筛选项，不受最近 50 条或当前查询结果影响。"""
    def _query(active: Conn) -> dict:
        items = _overview_items(active)
        def values(key: str) -> list[str]:
            return sorted({
                str(item.get(key) or "")
                for item in items
                if str(item.get(key) or "").strip()
            })

        return {
            "barcodes": values("barcode"),
            "component_codes": values("component_code"),
            "process_codes": values("process_code"),
            "tray_codes": values("tray_code"),
        }
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def _overview_item_by_barcode(active: Conn, barcode: str) -> dict | None:
    """按条码精确取一条流转台账（快路径）。

    语义与 ``list_overview(barcode=barcode, limit=1)`` 的首条一致：精确等值匹配，
    多条候选取 _flow_sort_key（updated_at, id）降序首条。字段组装复用
    _assemble_overview_item，与 _overview_items 同源；派生逻辑变化两处自动同步。
    """
    workpieces = rows_to_dicts(
        active.execute(select(eg.flow_workpieces).where(eg.flow_workpieces.c.barcode == barcode)).fetchall()
    )
    if not workpieces:
        return None
    wp_by_id = {row["id"]: row for row in workpieces}
    wp_ids = list(wp_by_id.keys())

    overview_rows = rows_to_dicts(
        active.execute(
            select(eg.flow_product_overview).where(eg.flow_product_overview.c.workpiece_id.in_(wp_ids))
        ).fetchall()
    )
    if not overview_rows:
        return None

    active_rows = {
        row["workpiece_id"]: row
        for row in rows_to_dicts(
            active.execute(
                select(eg.flow_active_components).where(eg.flow_active_components.c.workpiece_id.in_(wp_ids))
            ).fetchall()
        )
    }

    latest_events: dict[Any, dict] = {}
    event_rows = rows_to_dicts(active.execute(
        select(eg.flow_product_route_logs)
        .where(eg.flow_product_route_logs.c.workpiece_id.in_(wp_ids))
        .order_by(
            eg.flow_product_route_logs.c.occurred_at.desc(),
            eg.flow_product_route_logs.c.id.desc(),
        )
    ).fetchall())
    for event in event_rows:
        latest_events.setdefault(event.get("workpiece_id"), event)

    device_ids: set[int] = set()
    for row in overview_rows:
        if row.get("last_test_device_id"):
            try:
                device_ids.add(int(row["last_test_device_id"]))
            except (TypeError, ValueError):
                pass
    for event in latest_events.values():
        if event.get("device_id"):
            try:
                device_ids.add(int(event["device_id"]))
            except (TypeError, ValueError):
                pass
    device_codes: dict[int, str] = {}
    if device_ids:
        device_codes = {
            int(row["id"]): str(row.get("device_code") or "")
            for row in rows_to_dicts(
                active.execute(
                    select(eg.devices.c.id, eg.devices.c.device_code).where(eg.devices.c.id.in_(device_ids))
                ).fetchall()
            )
        }

    items = [
        _assemble_overview_item(
            row,
            wp_by_id.get(row.get("workpiece_id"), {}),
            active_rows.get(row.get("workpiece_id"), {}),
            latest_events.get(row.get("workpiece_id")),
            device_codes,
        )
        for row in overview_rows
    ]
    items.sort(key=_flow_sort_key, reverse=True)
    return items[0]


def get_overview_by_barcode(barcode: str, conn: Conn | None = None) -> dict | None:
    """按条码精确取一条流转台账；优先走快路径，避免全库加载。

    返回结构与 list_overview(barcode=..., limit=1) 的首条完全一致
    （找不到工件或快照时返回 None）。
    """

    def _query(active: Conn) -> dict | None:
        return _overview_item_by_barcode(active, barcode)

    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def backfill_overview_device_code(conn: Conn | None = None) -> int:
    """回填 flow_product_overview.test_device_code 快照；只补空值。"""
    def _run(active: Conn) -> int:
        rows = active.execute(
            select(
                eg.flow_product_overview.c.id,
                eg.flow_product_overview.c.last_test_device_id,
            ).where(
                (eg.flow_product_overview.c.last_test_device_code.is_(None))
                | (eg.flow_product_overview.c.last_test_device_code == "")
            )
        ).fetchall()
        updated = 0
        for row in rows:
            device_id = row["last_test_device_id"]
            if not device_id:
                continue
            active.execute(
                eg.flow_product_overview.update()
                .where(eg.flow_product_overview.c.id == row["id"])
                .values(last_test_device_code=str(resolve_device_code(active, device_id) or ""))
            )
            updated += 1
        return updated
    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)


def list_test_record_ids(barcode: str, conn: Conn | None = None) -> list[int]:
    """按条码列出测试记录 ID（由新到旧）；不依赖 flow_workpieces 关联。"""
    def _query(active: Conn) -> list[int]:
        rows = active.execute(
            select(eg.test_records.c.id)
            .where(eg.test_records.c.barcode == barcode)
            .order_by(eg.test_records.c.id.desc())
        ).fetchall()
        return [int(row[0]) for row in rows if row[0] is not None]
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def get_active(barcode: str, conn: Conn | None = None) -> dict | None:
    def _query(active: Conn) -> dict | None:
        wp = get_workpiece(active, barcode)
        if wp is None:
            return None
        row = active.execute(
            select(eg.flow_active_components).where(eg.flow_active_components.c.workpiece_id == wp["id"])
        ).fetchone()
        return _dict(row) if row is not None else None
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def list_active(conn: Conn | None = None) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        workpieces = {row["id"]: row for row in rows_to_dicts(active.execute(select(eg.flow_workpieces)).fetchall())}
        overviews = {
            row["workpiece_id"]: row
            for row in rows_to_dicts(active.execute(select(eg.flow_product_overview)).fetchall())
        }
        rows = []
        for row in rows_to_dicts(active.execute(select(eg.flow_active_components)).fetchall()):
            wp = workpieces.get(row.get("workpiece_id"), {})
            overview = overviews.get(row.get("workpiece_id"), {})
            rows.append({
                "barcode": wp.get("barcode") or "",
                "componentcode": wp.get("component_code") or "",
                "traycode": row.get("tray_code") or "",
                "tray_slot": "" if row.get("tray_slot") is None else str(row.get("tray_slot")),
                "board_status": constants.BOARD_LOCK if wp.get("is_locked") else constants.BOARD_NORMAL,
                "process_code": overview.get("process_code") or "",
                "current_step": overview.get("current_step") or "",
                "next_step": overview.get("next_step") or "",
                "last_report_device": overview.get("last_test_device_id") or row.get("current_device_id") or "",
                "last_report_note": overview.get("last_event_note") or "",
                "created_at": row.get("created_at") or "",
                "updated_at": row.get("updated_at") or "",
            })
        return rows
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def delete_active_barcodes(barcodes: list[str], conn: Conn | None = None) -> None:
    def _delete(active: Conn) -> None:
        for barcode in barcodes:
            wp = get_workpiece(active, barcode)
            if wp is None:
                continue
            active.execute(eg.flow_active_components.delete().where(eg.flow_active_components.c.workpiece_id == wp["id"]))
    if conn is not None:
        _delete(conn)
        return
    with with_conn() as own:
        _delete(own)


def append_route_log(conn: Conn, *, barcode: str, event_type: str, from_step: str | None = None,
                     to_step: str | None = None, flow_status_after: str | None = None,
                     device_id: str | None = None, operator: str | None = None,
                     note: str | None = None, test_record_id: int | None = None,
                     occurred_at: str | None = None,
                     tray_id: int | None = None, traycode: str | None = None,
                     tray_slot: int | None = None) -> None:
    wp = get_workpiece(conn, barcode)
    if wp is None:
        return
    if tray_id is None and traycode is None and tray_slot is None:
        active = conn.execute(
            select(eg.flow_active_components).where(eg.flow_active_components.c.workpiece_id == wp["id"])
        ).fetchone()
        if active is not None:
            tray_id = active["tray_id"]
            traycode = active["traycode"]
            tray_slot = active["tray_slot"]
    if tray_id is None and traycode:
        tray = conn.execute(select(eg.trays.c.id).where(eg.trays.c.traycode == traycode)).fetchone()
        tray_id = int(tray[0]) if tray is not None else None
    if tray_id is None or not traycode or tray_slot is None:
        tray_id = None
        traycode = None
        tray_slot = None
    elif tray_id is not None and traycode and tray_slot is not None:
        pass
    overview = get_overview_by_barcode(barcode, conn=conn) or {}
    process_code = overview.get("process_code") or _dict(wp).get("component_code")
    sentinel_steps = constants.INTERNAL_FLOW_STEP_NOS
    if process_code and not conn.execute(
        select(eg.processes.c.id).where(eg.processes.c.process_code == process_code)
    ).fetchone():
        raise KeyError(f"process_code 未注册：{process_code}")
    for step in (from_step, to_step):
        if not step or step in sentinel_steps:
            continue
        if step and not conn.execute(select(eg.steps.c.id).where(eg.steps.c.step_no == step)).fetchone():
            raise KeyError(f"step_no 未注册：{step}")
    internal_device_id = None
    if device_id and device_id not in SYSTEM_ACTIONS:
        try:
            internal_device_id = resolve_device_id(conn, device_id)[0]
        except KeyError:
            internal_device_id = None
    conn.execute(eg.flow_product_route_logs.insert().values(
        workpiece_id=wp["id"],
        process_id=_lookup_id(conn, eg.processes, "process_code", process_code),
        process_code=process_code,
        event_type=event_type,
        from_step_id=_lookup_id(conn, eg.steps, "step_no", from_step),
        from_step=(
            from_step if from_step in sentinel_steps or (
                from_step and conn.execute(select(eg.steps.c.id).where(eg.steps.c.step_no == from_step)).fetchone()
            ) else None
        ),
        to_step_id=_lookup_id(conn, eg.steps, "step_no", to_step),
        to_step=(
            to_step if to_step in sentinel_steps or (
                to_step and conn.execute(select(eg.steps.c.id).where(eg.steps.c.step_no == to_step)).fetchone()
            ) else None
        ),
        flow_status_after=flow_status_after,
        device_id=internal_device_id,
        device_code=device_id if device_id and device_id not in SYSTEM_ACTIONS else None,
        tray_id=tray_id,
        traycode=traycode,
        tray_slot=tray_slot,
        operator=operator,
        test_record_id=test_record_id,
        note=note or "",
        occurred_at=occurred_at or db.utc_now_iso(),
    ))
    refresh_overview_snapshot(conn, barcode=barcode)


def list_flow(barcode: str, conn: Conn | None = None) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        wp = get_workpiece(active, barcode)
        if wp is None:
            return []
        rows = rows_to_dicts(active.execute(
            select(eg.flow_product_route_logs).where(eg.flow_product_route_logs.c.workpiece_id == wp["id"])
        ).fetchall())
        columns = [
            "process_code", "event_type", "from_step", "to_step",
            "flow_status_after", "device_code", "traycode", "tray_slot",
            "operator", "test_record_id", "note", "occurred_at",
        ]
        result = []
        for row in rows:
            item = {key: row.get(key) or "" for key in columns}
            if not item.get("device_code") and row.get("device_id"):
                item["device_code"] = str(resolve_device_code(active, row.get("device_id")) or "")
            result.append(item)
        return result
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def append_lock_log(conn: Conn, *, barcode: str, action: str, reason: str | None,
                    operator: str | None, device_id: str | None = None,
                    occurred_at: str | None = None) -> None:
    wp = get_workpiece(conn, barcode)
    if wp is None:
        return
    device = device_id or None
    internal_device_id = None
    if device and device not in SYSTEM_ACTIONS:
        try:
            internal_device_id = resolve_device_id(conn, device)[0]
        except KeyError:
            internal_device_id = None
    conn.execute(eg.flow_product_lock_logs.insert().values(
        workpiece_id=wp["id"], action=action, reason=reason or "", operator=operator or "",
        device_id=internal_device_id, occurred_at=occurred_at or db.utc_now_iso(), route_log_id=None,
    ))


def last_unlock(conn: Conn, barcode: str) -> dict | None:
    """读取工件最近一次人工解锁审计记录。"""
    wp = get_workpiece(conn, barcode)
    if wp is None:
        return None
    row = conn.execute(
        select(eg.flow_product_lock_logs)
        .where(
            eg.flow_product_lock_logs.c.workpiece_id == wp["id"],
            eg.flow_product_lock_logs.c.action == "UNLOCK",
        )
        .order_by(eg.flow_product_lock_logs.c.id.desc())
        .limit(1)
    ).fetchone()
    if row is None:
        return None
    data = _dict(row)
    return {
        "workpiece": barcode,
        "operator": data.get("operator") or "",
        "reason": data.get("reason") or "",
        "unlocked_at": data.get("occurred_at") or "",
    }


def reset_all() -> None:
    with with_conn() as conn:
        for table in (eg.flow_product_lock_logs, eg.flow_product_route_logs, eg.flow_product_overview,
                      eg.flow_active_components, eg.flow_workpieces):
            conn.execute(table.delete())
