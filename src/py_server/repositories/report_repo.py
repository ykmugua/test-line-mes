"""测试记录仓储入口。"""

from __future__ import annotations

from . import report_details_store
from .. import constants
from .base import Conn


def get_by_request_id(conn: Conn, request_id: str) -> dict | None:
    record = report_details_store.get_by_test_no(conn, request_id)
    if record is None:
        return None
    return {
        "request_id": record.get("test_no") or "",
        "barcode": record.get("barcode") or "",
        "devicecode": record.get("device_code") or "",
        "result": record.get("result"),
    }


def insert_report(conn: Conn, *, report: dict, details: list[dict], report_engine=None,
                  workpiece_id: int | None = None, bind_workpiece: bool = True) -> int:
    return report_details_store.insert_record(
        conn,
        test_no=report["request_id"],
        barcode=report["barcode"],
        componentcode=report["componentcode"],
        component_id=report.get("component_id"),
        devicecode=report.get("devicecode") or "",
        device_id=report.get("device_id"),
        stationunit=int(report.get("stationunit") or 0),
        fixturecode=report.get("fixturecode") or constants.MISSING_VALUE,
        fixture_id=report.get("fixture_id"),
        program_version_id=report.get("program_version_id"),
        program_id=report.get("program_id"),
        program_code=report.get("program_code") or "",
        program_plan_id=report.get("program_plan_id"),
        program_plan_name=report.get("program_plan_name") or "",
        program_version=report.get("program_version") or "",
        fixtureunit=report.get("fixtureunit"),
        traycode=report.get("traycode") or constants.MISSING_VALUE,
        step_no=report.get("step_no"),
        process_code=report.get("process_code"),
        process_id=report.get("process_id"),
        step_id=report.get("step_id"),
        testexecutetime=report["testexecutetime"],
        testlongtime=report["testlongtime"],
        result=report["result"],
        isfinalreport=report["isfinalreport"],
        create_time=report["created_at"],
        details=details,
        workpiece_id=workpiece_id,
        bind_workpiece=bind_workpiece,
    )


def list_reports(barcode: str, conn: Conn, limit: int = 50, report_engine=None) -> list[dict]:
    records = report_details_store.list_reports(barcode, conn=conn, limit=limit)
    for record in records:
        record["request_id"] = record.get("test_no") or ""
        record["componentcode"] = record.get("component_code") or ""
        record["devicecode"] = record.get("device_code") or ""
        record["fixturecode"] = record.get("fixture_code") or constants.MISSING_VALUE
        record["programcode"] = record.get("program_code") or ""
        record["programversion"] = record.get("program_version") or ""
        record["programplanname"] = record.get("program_plan_name") or ""
        record["testexecutetime"] = record.get("test_execute_time") or ""
        record["testlongtime"] = record.get("test_long_time") or ""
        record["result"] = record.get("result")
        record["isfinalreport"] = int(record.get("is_final_report") or 0)
    return records


def has_barcode(conn: Conn, barcode: str) -> bool:
    return report_details_store.has_barcode(conn, barcode)

def list_test_execute_times(conn: Conn, barcode: str) -> list[str]:
    return report_details_store.list_test_execute_times(conn, barcode)
