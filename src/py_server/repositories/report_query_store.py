"""测试记录查询：新版字段结构，旧 UI 小写字段名映射。"""

from __future__ import annotations

import json
from typing import Any, Iterator

from sqlalchemy import and_, or_, select

from .. import engine as eg
from ..constants import BOARD_LOCK, BOARD_NORMAL, MISSING_VALUE
from ..quick_search import SearchField, filter_rows as _quick_filter
from . import master_data_repo, report_details_store
from .base import rows_to_dicts, with_read_conn

DEFAULT_QUERY_LIMIT = 50

_STATION_TO_STEP = {
    "TEST-01": ("1", "S1"),
    "TEST-02": ("2", "S2"),
    "TEST-03": ("3", "S3"),
}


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


def _display_final_report(value: Any) -> str:
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"是", "1", "true"}:
            return "是"
        if normalized in {"否", "0", "false", ""}:
            return "否"
    try:
        return "是" if int(value) == 1 else "否"
    except (TypeError, ValueError):
        return str(value or "")


def _display_snapshot(value: Any) -> str:
    text = "" if value is None else str(value).strip()
    return text or MISSING_VALUE


# 中文表头是快速搜索的主要字段名；原始行键作为数据库兼容别名保留。
REPORT_SEARCH_FIELDS = (
    SearchField("test_no"),
    SearchField("barcode", ("工件条码",)),
    SearchField("component_code", ("产品型号",)),
    SearchField("process_code", ("工艺",)),
    SearchField("step_no", ("工序",)),
    SearchField("device_code", ("设备",)),
    SearchField("station_no", ("工位",), display=_display_ordinal, ordinal=True),
    SearchField("fixture_code", ("治具",)),
    SearchField("fixture_unit_no", ("治具单元",), display=_display_ordinal, ordinal=True),
    SearchField("program_code", ("程序号",), display=_display_snapshot),
    SearchField("program_version", ("程序版本",), display=_display_snapshot),
    SearchField("program_plan_name", ("程序计划",), display=_display_snapshot),
    SearchField("test_execute_time", ("测试时间",)),
    SearchField("test_long_time", ("耗时",)),
    SearchField("result", ("结果",), display=_display_result),
    SearchField("is_final_report", ("最终报告",), display=_display_final_report),
    SearchField("fail_count", ("失败数",)),
    SearchField("fail_test_steps", ("失败步骤",)),
    SearchField("create_time", ("创建时间",)),
)


def report_engines() -> Iterator[tuple[str, Any]]:
    yield "", eg.get_engine()


def _json_list(value: Any) -> list[str]:
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
        return [str(item) for item in parsed] if isinstance(parsed, list) else []
    except (TypeError, ValueError):
        return []


def _record_to_row(record: dict[str, Any]) -> dict[str, Any]:
    failed = _json_list(record.get("fail_test_steps"))
    step_no = str(record.get("step_no") or "")
    if not step_no:
        matched = _step_for_station(str(record.get("device_code") or ""))
        step_no = matched[0] if matched else ""
    return {
        "test_no": record.get("test_no") or "",
        "id": record.get("id"),
        "barcode": record.get("barcode") or "",
        "component_code": record.get("component_code") or "",
        "process_code": record.get("process_code") or "",
        "step_no": step_no,
        "device_code": record.get("device_code") or "",
        "device_id": record.get("device_id") or "",
        "station_no": record.get("station_no") if record.get("station_no") is not None else "",
        "fixture_code": record.get("fixture_code") or MISSING_VALUE,
        "fixture_unit_no": record.get("fixture_unit_no") if record.get("fixture_unit_no") is not None else "",
        "program_id": record.get("program_id"),
        "program_code": record.get("program_code") or "",
        "program_version_id": record.get("program_version_id"),
        "program_version": record.get("program_version") or "",
        "program_plan_id": record.get("program_plan_id"),
        "program_plan_name": record.get("program_plan_name") or "",
        "test_execute_time": record.get("test_execute_time") or "",
        "test_long_time": record.get("test_long_time") or 0,
        "result": int(record["result"]) if record.get("result") is not None else 0,
        "is_final_report": (
            int(record["is_final_report"])
            if record.get("is_final_report") is not None
            else 0
        ),
        "fail_count": int(record.get("fail_count") or 0),
        "fail_test_steps": failed,
        "create_time": record.get("create_time") or "",
        "source_table": "test_records",
        "record_id": record.get("id"),
    }


def _step_for_station(station: str) -> tuple[str, str]:
    """演示/历史报告没有工序列时，按工站映射工序。"""
    return _STATION_TO_STEP.get(station, ("", ""))


def list_report_index(barcode: str | None = None, step_no: str | None = None) -> list[dict]:
    return list_report_index_by_ids(record_ids=None, step_no=step_no)


def list_report_index_by_ids(record_ids: list[int] | None, step_no: str | None = None) -> list[dict]:
    """按流转明细关联的 test_record_id 精确读取测试报告。"""
    if not record_ids:
        return []
    records = report_details_store.list_records_by_ids([int(value) for value in record_ids])
    rows = [_record_to_row(record) for record in records]
    return [row for row in rows if not step_no or row["step_no"] == step_no]


def list_details(table: str, step_no: str | None = None) -> list[dict]:
    """table 是主表 id 的字符串。"""
    try:
        record_id = int(table)
    except (TypeError, ValueError):
        return []
    details = report_details_store.list_details(record_id)
    return [{
        "id": row.get("id"),
        "test_item": row.get("test_item") or "",
        "test_step": row.get("test_step") or "",
        "standard_value": row.get("standard_value") or "",
        "upper_value": row.get("upper_value") or "",
        "lower_value": row.get("lower_value") or "",
        "measure_value": row.get("measure_value") or "",
        "measure_unit": row.get("measure_unit") or "",
        "test_result": int(row.get("test_result") or 0),
        "test_begin_time": row.get("test_begin_time") or "",
        "test_end_time": row.get("test_end_time") or "",
    } for row in details]


def latest_traycodes() -> list[dict]:
    rows = report_details_store.list_records(limit=10000)
    latest: dict[str, tuple[str, int]] = {}
    for row in rows:
        barcode = str(row.get("barcode") or "")
        if not barcode:
            continue
        key = (str(row.get("tray_code") or MISSING_VALUE), int(row.get("id") or 0))
        if barcode not in latest or key[1] > latest[barcode][1]:
            latest[barcode] = key
    return [{"barcode": barcode, "tray_code": value[0]} for barcode, value in sorted(latest.items())]


def _distinct_values(conn, column) -> set[str]:
    rows = conn.execute(
        select(column).where(column.is_not(None)).distinct()
    ).fetchall()
    return {
        str(row[0])
        for row in rows
        if row[0] is not None and str(row[0]).strip()
    }


def filter_options() -> dict:
    """从 test_records 全库取去重筛选项，不受最近 50 条或当前查询结果影响。"""
    with with_read_conn() as conn:
        products = _distinct_values(conn, eg.test_records.c.component_code)
        barcodes = _distinct_values(conn, eg.test_records.c.barcode)
        fixturecodes = _distinct_values(conn, eg.test_records.c.fixture_code)
        stations = _distinct_values(conn, eg.test_records.c.device_code)
        step_values = _distinct_values(conn, eg.test_records.c.step_no)
        process_codes = _distinct_values(conn, eg.test_records.c.process_code)
    step_names = {
        str(row.get("step_no") or ""): str(row.get("step_name") or "")
        for row in master_data_repo.list_steps()
    }
    steps = [
        {"step_no": step_no, "step_name": step_names.get(step_no, ""), "source_table": "test_records"}
        for step_no in sorted(set(step_names) | step_values) if step_no
    ]
    return {
        "component_codes": sorted(products), "barcodes": sorted(barcodes),
        "process_codes": sorted(process_codes),
        "fixture_codes": sorted(fixturecodes),
        "device_codes": sorted(stations), "steps": steps,
    }


def get_report(record_id: int) -> dict | None:
    """按 test_records 主键读取单条报告业务快照。"""
    rows = report_details_store.list_records_by_ids([int(record_id)])
    return _record_to_row(rows[0]) if rows else None


def _has_text(value: str | None) -> bool:
    return bool(str(value or "").strip())


def _fallback_devices_for_step(step_no: str) -> tuple[str, ...]:
    return tuple(
        device for device, (mapped_step, _) in _STATION_TO_STEP.items()
        if mapped_step == str(step_no)
    )


def query_reports(*, component_code: str | None = None, process_code: str | None = None,
                  step_no: str | None = None, barcode: str | None = None,
                  fixture_code: str | None = None, result: int | None = None,
                  is_final_report: int | None = None, device_code: str | None = None,
                  quick_search: str | None = None, limit: int | None = None) -> list[dict]:
    """查询测试报告。

    无条件且未显式传 limit 时只返回最新 50 条；任一条件或快速搜索生效时
    在整库范围内筛选并返回全部匹配项，除非调用方显式限制 limit。
    """
    if limit is not None and limit < 0:
        raise ValueError("limit 不能为负数")
    has_quick = _has_text(quick_search)
    has_filters = any((
        _has_text(barcode), _has_text(component_code), _has_text(process_code),
        _has_text(step_no), _has_text(device_code), _has_text(fixture_code),
        result is not None, is_final_report is not None,
    ))
    effective_limit = limit if limit is not None else (
        None if has_filters or has_quick else DEFAULT_QUERY_LIMIT
    )

    def _query(active) -> list[dict]:
        stmt = select(eg.test_records)
        if _has_text(barcode):
            stmt = stmt.where(eg.test_records.c.barcode == barcode)
        if _has_text(device_code):
            stmt = stmt.where(eg.test_records.c.device_code == device_code)
        if result is not None:
            stmt = stmt.where(eg.test_records.c.result == int(result))
        if _has_text(component_code):
            stmt = stmt.where(eg.test_records.c.component_code == component_code)
        if _has_text(process_code):
            stmt = stmt.where(eg.test_records.c.process_code == process_code)
        if _has_text(fixture_code):
            stmt = stmt.where(eg.test_records.c.fixture_code == fixture_code)
        if is_final_report is not None:
            stmt = stmt.where(eg.test_records.c.is_final_report == int(is_final_report))
        if _has_text(step_no):
            step_column = eg.test_records.c.step_no
            step_clause = step_column == step_no
            fallback_devices = _fallback_devices_for_step(str(step_no))
            if fallback_devices:
                step_clause = or_(
                    step_clause,
                    and_(
                        or_(step_column.is_(None), step_column == ""),
                        eg.test_records.c.device_code.in_(fallback_devices),
                    ),
                )
            stmt = stmt.where(step_clause)
        stmt = stmt.order_by(
            eg.test_records.c.test_execute_time.desc(),
            eg.test_records.c.id.desc(),
        )
        if not has_quick and effective_limit is not None:
            stmt = stmt.limit(effective_limit)
        records = rows_to_dicts(active.execute(stmt).fetchall())
        rows = [_record_to_row(record) for record in records]
        if not has_quick:
            return rows
        rows = _quick_filter(rows, quick_search, REPORT_SEARCH_FIELDS)
        if effective_limit is not None:
            return rows[:effective_limit]
        return rows

    with with_read_conn() as conn:
        return _query(conn)
