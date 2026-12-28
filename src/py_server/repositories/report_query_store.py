"""测试记录查询：新版字段结构，旧 UI 小写字段名映射。"""

from __future__ import annotations

import json
from typing import Any, Iterator

from .. import config, engine as eg
from ..constants import BOARD_LOCK, BOARD_NORMAL, MISSING_VALUE
from ..quick_search import filter_rows as _quick_filter
from . import master_data_repo, report_details_store

REPORT_SEARCH_FIELDS = (
    "test_no", "barcode", "component_code", "process_code", "step_no",
    "device_code", "station_no", "fixture_code", "fixture_unit_no",
    "program_code", "program_version", "program_plan_name",
    "test_execute_time", "test_long_time", "result", "is_final_report",
    "fail_count", "fail_test_steps", "create_time",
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
    mapping = {"TEST-01": ("1", "S1"), "TEST-02": ("2", "S2"), "TEST-03": ("3", "S3")}
    return mapping.get(station, ("", ""))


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


def filter_options() -> dict:
    records = report_details_store.list_records(limit=10000)
    products = {str(r.get("component_code") or "") for r in records}
    barcodes = {str(r.get("barcode") or "") for r in records}
    fixturecodes = {str(r.get("fixture_code") or "") for r in records}
    stations = {str(r.get("device_code") or "") for r in records}
    step_values = {str(r.get("step_no") or "") for r in records}
    process_codes = {str(r.get("process_code") or "") for r in records}
    for values in (products, barcodes, fixturecodes, stations, step_values, process_codes):
        values.discard("")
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


def query_reports(*, component_code: str | None = None, process_code: str | None = None,
                  step_no: str | None = None, barcode: str | None = None,
                  fixture_code: str | None = None, result: int | None = None,
                  is_final_report: int | None = None, device_code: str | None = None,
                  quick_search: str | None = None, limit: int = 200) -> list[dict]:
    records = report_details_store.list_records(barcode=barcode, devicecode=device_code, result=result, limit=limit)
    rows = [_record_to_row(record) for record in records]
    filtered = []
    for row in rows:
        if step_no and row["step_no"] != step_no:
            continue
        if component_code and row["component_code"] != component_code:
            continue
        if process_code and row["process_code"] != process_code:
            continue
        if fixture_code and row["fixture_code"] != fixture_code:
            continue
        if is_final_report is not None and row["is_final_report"] != int(is_final_report):
            continue
        filtered.append(row)
    filtered.sort(key=lambda row: (row["test_execute_time"], row["test_no"]), reverse=True)
    filtered = _quick_filter(filtered, quick_search, REPORT_SEARCH_FIELDS)
    return filtered[:limit]
