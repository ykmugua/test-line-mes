"""测试报告与工件流转查询的整库检索、排序与字段语义测试。"""

from __future__ import annotations

from datetime import datetime, timedelta
import json

import pytest
from sqlalchemy import select

from py_server import engine as eg, master_seed
from py_server.repositories import flow_store
from py_server.repositories.base import with_conn


@pytest.fixture()
def clean_master(isolated):
    """只写主数据，不注入演示报告/流转，避免影响整库查询断言。"""
    master_seed.seed_master_data()
    return isolated


def _ts(minute: int, *, year: int = 2026, month: int = 1, day: int = 1) -> str:
    value = datetime(year, month, day) + timedelta(minutes=minute)
    return value.strftime("%Y/%m/%d %H:%M:%S.000")


def _id_by(conn, table, column, value):
    row = conn.execute(select(table.c.id).where(column == value)).fetchone()
    assert row is not None, value
    return int(row[0])


def _insert_report(
    conn,
    *,
    seq: int,
    barcode: str,
    component_code: str = "P-1001",
    process_code: str = "PROC-001",
    step_no: str = "1",
    device_code: str = "TEST-01",
    station_no: int = 0,
    fixture_code: str = "F-NBA-1",
    fixture_unit_no: int = 0,
    program_code: str = "1",
    program_version: str = "v1.2.0",
    program_plan_name: str = "MAIN-PLAN",
    test_execute_time: str | None = None,
    result: int = 1,
    is_final_report: int = 0,
    fail_test_steps: list[str] | None = None,
) -> int:
    timestamp = test_execute_time or _ts(seq)
    failed_steps = list(fail_test_steps or [])
    wp = flow_store.get_or_create_workpiece(conn, barcode, "P-1001", timestamp)
    conn.execute(eg.test_records.insert().values(
        test_no=f"TEST-{seq:04d}-{barcode}",
        workpiece_id=wp["id"],
        barcode=barcode,
        component_code=component_code,
        process_code=process_code,
        step_no=step_no,
        device_code=device_code,
        fixture_code=fixture_code,
        station_no=station_no,
        fixture_unit_no=fixture_unit_no,
        program_code=program_code,
        program_version=program_version,
        program_plan_name=program_plan_name,
        test_execute_time=timestamp,
        test_long_time="00:00:01.000",
        result=result,
        is_final_report=is_final_report,
        fail_count=len(failed_steps),
        fail_test_steps=json.dumps(failed_steps, ensure_ascii=False),
        create_time=timestamp,
    ))
    assert conn.lastrowid is not None
    return int(conn.lastrowid)


def _insert_flow(
    conn,
    *,
    barcode: str,
    component_code: str = "P-1001",
    process_code: str = "PROC-001",
    flow_status: str = "IN_PROCESS",
    current_step: str = "1",
    next_step: str = "2",
    updated_at: str | None = None,
    last_test_result: int | None = 1,
    last_test_device_code: str | None = "TEST-03",
) -> tuple[int, int]:
    timestamp = updated_at or _ts(0)
    wp = flow_store.get_or_create_workpiece(conn, barcode, component_code, timestamp)
    process_id = _id_by(conn, eg.processes, eg.processes.c.process_code, "PROC-001")
    device_id = None
    if last_test_device_code:
        device_id = _id_by(conn, eg.devices, eg.devices.c.device_code, last_test_device_code)
    conn.execute(eg.flow_product_overview.insert().values(
        workpiece_id=wp["id"],
        process_id=process_id,
        process_code=process_code,
        flow_status=flow_status,
        current_step=current_step,
        next_step=next_step,
        last_test_result=last_test_result,
        last_test_device_id=device_id,
        last_test_device_code=last_test_device_code,
        last_event_type="INBOUND",
        last_event_note="初始事件",
        updated_at=timestamp,
    ))
    assert conn.lastrowid is not None
    return int(conn.lastrowid), int(wp["id"])


def _insert_flow_event(
    conn,
    *,
    workpiece_id: int,
    process_code: str = "PROC-001",
    event_type: str = "TEST_PASS",
    from_step: str = "1",
    to_step: str = "2",
    flow_status: str = "IN_PROCESS",
    device_code: str = "TEST-02",
    traycode: str = "T02001",
    tray_slot: int = 0,
    note: str = "流转事件",
    occurred_at: str | None = None,
) -> None:
    process_id = _id_by(conn, eg.processes, eg.processes.c.process_code, "PROC-001")
    device_id = _id_by(conn, eg.devices, eg.devices.c.device_code, device_code)
    tray_id = _id_by(conn, eg.trays, eg.trays.c.traycode, "T02001")
    conn.execute(eg.flow_product_route_logs.insert().values(
        workpiece_id=workpiece_id,
        process_id=process_id,
        process_code=process_code,
        event_type=event_type,
        from_step=from_step,
        to_step=to_step,
        flow_status_after=flow_status,
        device_id=device_id,
        device_code=device_code,
        tray_id=tray_id,
        traycode=traycode,
        tray_slot=tray_slot,
        operator="测试员",
        note=note,
        occurred_at=occurred_at or _ts(0),
    ))


def _barcodes(rows: list[dict]) -> set[str]:
    return {str(row["barcode"]) for row in rows}


def test_report_query_defaults_to_latest_50_and_filters_entire_database(client, clean_master):
    with with_conn() as conn:
        for index in range(65):
            timestamp_minute = 63 if index == 64 else index
            _insert_report(
                conn,
                seq=index,
                barcode=f"RPT-{index:03d}",
                component_code="P-EARLY" if index == 0 else "P-1001",
                process_code=(
                    "PROC-EARLY" if index == 0
                    else "PROC-BULK" if index <= 60
                    else "PROC-LATE"
                ),
                fixture_code=(
                    "F-EARLY" if index == 0
                    else "F-BULK" if index <= 60
                    else "F-LATE"
                ),
                test_execute_time=_ts(timestamp_minute),
                result=1 if index % 2 == 0 else 0,
                is_final_report=1 if index % 3 == 0 else 0,
                fail_test_steps=[] if index % 2 == 0 else ["S1_01", "S2_02"],
            )

    default_rows = client.get("/api/ui/product/report-query").json()
    assert len(default_rows) == 50
    assert [row["barcode"] for row in default_rows[:2]] == ["RPT-064", "RPT-063"]
    assert "RPT-000" not in _barcodes(default_rows)
    assert [
        (row["test_execute_time"], row["record_id"]) for row in default_rows
    ] == sorted(
        [(row["test_execute_time"], row["record_id"]) for row in default_rows],
        reverse=True,
    )

    bulk = client.get(
        "/api/ui/product/report-query",
        params={"process_code": "PROC-BULK"},
    ).json()
    assert len(bulk) == 60
    assert "RPT-001" in _barcodes(bulk)
    assert [
        (row["test_execute_time"], row["record_id"]) for row in bulk
    ] == sorted(
        [(row["test_execute_time"], row["record_id"]) for row in bulk],
        reverse=True,
    )

    early_by_filter = client.get(
        "/api/ui/product/report-query",
        params={"barcode": "RPT-000"},
    ).json()
    assert _barcodes(early_by_filter) == {"RPT-000"}

    early_by_search = client.get(
        "/api/ui/product/report-query",
        params={"quick_search": "RPT-000"},
    ).json()
    assert _barcodes(early_by_search) == {"RPT-000"}

    combined = client.get(
        "/api/ui/product/report-query",
        params={"process_code": "PROC-BULK", "quick_search": "结果=FAIL"},
    ).json()
    assert len(combined) == 30
    assert all(row["process_code"] == "PROC-BULK" and row["result"] == 0 for row in combined)

    limited = client.get(
        "/api/ui/product/report-query",
        params={"process_code": "PROC-BULK", "limit": 7},
    ).json()
    assert len(limited) == 7

    options = client.get("/api/ui/product/report-filter-options").json()
    assert "RPT-000" in options["barcodes"]
    assert "P-EARLY" in options["component_codes"]
    assert "PROC-EARLY" in options["process_codes"]
    assert "F-EARLY" in options["fixture_codes"]


def test_report_quick_search_aliases_display_values_and_ordinal_semantics(client, clean_master):
    with with_conn() as conn:
        _insert_report(
            conn,
            seq=1,
            barcode="SEM-A",
            station_no=0,
            fixture_unit_no=1,
            result=1,
            is_final_report=0,
            fail_test_steps=[],
        )
        _insert_report(
            conn,
            seq=2,
            barcode="SEM-B",
            station_no=1,
            fixture_unit_no=0,
            result=0,
            is_final_report=1,
            fail_test_steps=["S1_01", "S1_02"],
        )
        _insert_report(
            conn,
            seq=3,
            barcode="SEM-C",
            station_no=0,
            fixture_unit_no=0,
            result=1,
            is_final_report=1,
            fail_test_steps=["S9_99"],
        )

    def search(text: str) -> set[str]:
        response = client.get("/api/ui/product/report-query", params={"quick_search": text})
        assert response.status_code == 200, (text, response.text)
        return _barcodes(response.json())

    assert search("结果=PASS") == {"SEM-A", "SEM-C"}
    assert search("结果=1") == {"SEM-A", "SEM-C"}
    assert search("result=PASS") == {"SEM-A", "SEM-C"}
    assert search("结果=FAIL") == {"SEM-B"}
    assert search("result=0") == {"SEM-B"}
    assert search("最终报告=是") == {"SEM-B", "SEM-C"}
    assert search("最终报告=1") == {"SEM-B", "SEM-C"}
    assert search("is_final_report=是") == {"SEM-B", "SEM-C"}
    assert search("最终报告=否") == {"SEM-A"}
    assert search("is_final_report=0") == {"SEM-A"}

    assert search("工位=1") == {"SEM-A", "SEM-C"}
    assert search("工位=2") == {"SEM-B"}
    assert search("工位=0") == set()
    assert search("station_no=0") == {"SEM-A", "SEM-C"}
    assert search("station_no=1") == {"SEM-B"}
    assert search("治具单元=1") == {"SEM-B", "SEM-C"}
    assert search("治具单元=2") == {"SEM-A"}
    assert search("fixture_unit_no=0") == {"SEM-B", "SEM-C"}
    assert search("fixture_unit_no=1") == {"SEM-A"}

    assert search("PASS") == {"SEM-A", "SEM-C"}
    assert search("FAIL") == {"SEM-B"}
    assert search("S1_01、S1_02") == {"SEM-B"}
    assert search("S1_01, S1_02") == {"SEM-B"}
    assert search("失败步骤=S1_01") == {"SEM-B"}
    assert search("失败步骤=S1_01、S1_02") == {"SEM-B"}
    assert search("工件条码=SEM-A && 结果=PASS") == {"SEM-A"}
    assert search("(工件条码=SEM-A || 工件条码=SEM-B) && station_no=1") == {"SEM-B"}
    assert search("工件条码!=SEM-A") == {"SEM-B", "SEM-C"}
    assert search("component_code=P-1001") == {"SEM-A", "SEM-B", "SEM-C"}

    for invalid in ("不存在=1", "=PASS", "工件条码=PASS &&", "(工件条码=SEM-A"):
        response = client.get(
            "/api/ui/product/report-query",
            params={"quick_search": invalid},
        )
        assert response.status_code == 400, (invalid, response.text)
        assert response.json()["detail"]


def test_flow_query_defaults_to_latest_50_filters_entire_database_and_options(client, clean_master):
    with with_conn() as conn:
        early_workpiece_id = 0
        for index in range(65):
            timestamp_minute = 63 if index == 64 else index
            _overview_id, workpiece_id = _insert_flow(
                conn,
                barcode=f"FLOW-{index:03d}",
                component_code="P-1002" if index == 0 else "P-1001",
                process_code=(
                    "PROC-EARLY" if index == 0
                    else "PROC-BULK" if index <= 60
                    else "PROC-LATE"
                ),
                updated_at=_ts(timestamp_minute),
                flow_status="IN_PROCESS",
            )
            if index == 0:
                early_workpiece_id = workpiece_id
        _insert_flow_event(
            conn,
            workpiece_id=early_workpiece_id,
            process_code="PROC-EARLY",
            event_type="OFFLINE",
            from_step="1",
            to_step="2",
            flow_status="OFFLINE",
            device_code="TEST-02",
            traycode="TRAY-EARLY",
            tray_slot=0,
            note="早期流转",
            occurred_at=_ts(30, year=2025, month=12, day=31),
        )

    default_rows = client.get("/api/ui/product/flow-overview").json()
    assert len(default_rows) == 50
    assert [row["barcode"] for row in default_rows[:2]] == ["FLOW-064", "FLOW-063"]
    assert "FLOW-000" not in _barcodes(default_rows)
    assert [
        (row["updated_at"], row["id"]) for row in default_rows
    ] == sorted(
        [(row["updated_at"], row["id"]) for row in default_rows],
        reverse=True,
    )

    bulk = client.get(
        "/api/ui/product/flow-overview",
        params={"process_code": "PROC-BULK"},
    ).json()
    assert len(bulk) == 60
    assert "FLOW-001" in _barcodes(bulk)
    assert [
        (row["updated_at"], row["id"]) for row in bulk
    ] == sorted(
        [(row["updated_at"], row["id"]) for row in bulk],
        reverse=True,
    )

    early_by_filter = client.get(
        "/api/ui/product/flow-overview",
        params={"barcode": "FLOW-000"},
    ).json()
    assert _barcodes(early_by_filter) == {"FLOW-000"}
    early = early_by_filter[0]
    assert early["flow_status"] == "OFFLINE"
    assert early["current_step"] == "2"
    assert early["tray_code"] == "TRAY-EARLY"
    assert early["tray_slot"] == "0"
    assert early["updated_at"].startswith("2025/12/31")

    by_tray = client.get(
        "/api/ui/product/flow-overview",
        params={"tray_code": "TRAY-EARLY"},
    ).json()
    assert _barcodes(by_tray) == {"FLOW-000"}

    assert _barcodes(client.get(
        "/api/ui/product/flow-overview",
        params={"quick_search": "工件条码=FLOW-000"},
    ).json()) == {"FLOW-000"}
    assert _barcodes(client.get(
        "/api/ui/product/flow-overview",
        params={"quick_search": "载具号=TRAY-EARLY"},
    ).json()) == {"FLOW-000"}
    assert _barcodes(client.get(
        "/api/ui/product/flow-overview",
        params={"quick_search": "流转状态=OFFLINE"},
    ).json()) == {"FLOW-000"}

    combined = client.get(
        "/api/ui/product/flow-overview",
        params={"process_code": "PROC-BULK", "quick_search": "流转状态=IN_PROCESS"},
    ).json()
    assert len(combined) == 60
    assert all(row["process_code"] == "PROC-BULK" for row in combined)

    limited = client.get(
        "/api/ui/product/flow-overview",
        params={"process_code": "PROC-BULK", "limit": 7},
    ).json()
    assert len(limited) == 7

    options = client.get("/api/ui/product/flow-filter-options").json()
    assert "FLOW-000" in options["barcodes"]
    assert "P-1002" in options["component_codes"]
    assert "PROC-EARLY" in options["process_codes"]
    assert "TRAY-EARLY" in options["tray_codes"]


def test_flow_quick_search_aliases_hidden_fields_and_ordinal_semantics(client, clean_master):
    with with_conn() as conn:
        _overview_a, wp_a = _insert_flow(
            conn,
            barcode="FLOW-SEM-A",
            component_code="P-1001",
            process_code="PROC-001",
            updated_at=_ts(10),
            last_test_result=1,
            last_test_device_code="TEST-03",
        )
        _insert_flow_event(
            conn,
            workpiece_id=wp_a,
            event_type="测试通过",
            from_step="1",
            to_step="1",
            flow_status="IN_PROCESS",
            device_code="TEST-01",
            traycode="TRAY-A",
            tray_slot=0,
            note="第一站",
            occurred_at=_ts(99),
        )
        _overview_b, wp_b = _insert_flow(
            conn,
            barcode="FLOW-SEM-B",
            component_code="P-1001",
            process_code="PROC-001",
            updated_at=_ts(20),
            last_test_result=0,
            last_test_device_code="TEST-03",
        )
        _insert_flow_event(
            conn,
            workpiece_id=wp_b,
            event_type="测试失败",
            from_step="2",
            to_step="2",
            flow_status="COMPLETED",
            device_code="TEST-02",
            traycode="TRAY-B",
            tray_slot=1,
            note="第二站",
            occurred_at=_ts(21),
        )

    ordered = client.get("/api/ui/product/flow-overview").json()
    assert [row["barcode"] for row in ordered[:2]] == ["FLOW-SEM-A", "FLOW-SEM-B"]
    assert ordered[0]["updated_at"] == _ts(99)

    def search(text: str) -> set[str]:
        response = client.get("/api/ui/product/flow-overview", params={"quick_search": text})
        assert response.status_code == 200, (text, response.text)
        return _barcodes(response.json())

    assert search("仓位=1") == {"FLOW-SEM-A"}
    assert search("tray_slot=0") == {"FLOW-SEM-A"}
    assert search("仓位=2") == {"FLOW-SEM-B"}
    assert search("tray_slot=1") == {"FLOW-SEM-B"}
    assert search("仓位=0") == set()
    assert search("流转状态=IN_PROCESS") == {"FLOW-SEM-A"}
    assert search("flow_status=COMPLETED") == {"FLOW-SEM-B"}
    assert search("当前工序=1") == {"FLOW-SEM-A"}
    assert search("next_step=2") == {"FLOW-SEM-A", "FLOW-SEM-B"}
    assert search("下一工序=2") == {"FLOW-SEM-A", "FLOW-SEM-B"}
    assert search("载具号=TRAY-A") == {"FLOW-SEM-A"}
    assert search("tray_code=TRAY-B") == {"FLOW-SEM-B"}
    assert search("最近事件=测试通过") == {"FLOW-SEM-A"}
    assert search("最近说明=第一站") == {"FLOW-SEM-A"}
    assert search("last_event_type=测试失败") == {"FLOW-SEM-B"}
    assert search("last_test_result=1") == {"FLOW-SEM-A"}
    assert search("last_test_result=PASS") == {"FLOW-SEM-A"}
    assert search("last_test_device_code=TEST-01") == {"FLOW-SEM-A"}
    assert search("latest_event_device_code=TEST-02") == {"FLOW-SEM-B"}
    assert search("PASS") == {"FLOW-SEM-A"}
    assert search("TRAY-A、TRAY-B") == set()
    assert search("(工件条码=FLOW-SEM-A || 工件条码=FLOW-SEM-B) && 仓位=2") == {"FLOW-SEM-B"}

    for invalid in ("不存在=1", "=IN_PROCESS", "工件条码=FLOW-SEM-A ||"):
        response = client.get(
            "/api/ui/product/flow-overview",
            params={"quick_search": invalid},
        )
        assert response.status_code == 400, (invalid, response.text)
        assert response.json()["detail"]
