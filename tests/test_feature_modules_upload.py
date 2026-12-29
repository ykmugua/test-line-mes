"""功能模块接入测试：flow 关闭上传、整单 result 驱动、动作开关与事务回滚。"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

from sqlalchemy import text

from py_server.repositories import fixture_testunit_repo, flow_store, process_resource_repo
from py_server.repositories.base import with_conn, with_read_conn
from tests.helpers import push_result

BARCODE = "FM-FLOW-001"


def _admin_headers(client) -> dict[str, str]:
    login = client.post(
        "/api/ui/users/login",
        json={"username": "admin", "password": "admin"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['token']}"}


def _set_module(client, key: str, enabled: bool, *, scope_type: str = "global", scope_id: str = "") -> None:
    response = client.put(
        f"/api/ui/feature-modules/{key}",
        json={"scope_type": scope_type, "scope_id": scope_id, "enabled": enabled},
        headers=_admin_headers(client),
    )
    assert response.status_code == 200, response.text


def _now_protocol() -> str:
    now = datetime.now()
    return now.strftime("%Y/%m/%d %H:%M:%S.") + f"{now.microsecond // 1000:03d}"


def _payload(
    *,
    barcode: str = BARCODE,
    result: int = 1,
    detail_result: int | None = None,
    devicecode: str = "TEST-01",
    stationunit: str = "0",
    fixturecode: str = "F-NBA-1",
    test_time: str | None = None,
    isfinal: int = 1,
    programcode: str = "1",
    programversion: str = "v1.2.0",
    programplanname: str = "MAIN-PLAN",
    componentcode: str = "P-1001",
) -> dict:
    if detail_result is None:
        detail_result = result
    return {
        "barcode": barcode,
        "componentcode": componentcode,
        "devicecode": devicecode,
        "stationunit": stationunit,
        "fixturecode": fixturecode,
        "fixtureunit": "0",
        "programcode": programcode,
        "programversion": programversion,
        "programplanname": programplanname,
        "testexecutetime": test_time or _now_protocol(),
        "testlongtime": "00:00:01.000",
        "result": result,
        "isfinalreport": isfinal,
        "details": [{
            "TestItem": "温度",
            "TestStep": "S1",
            "StandardValue": "1",
            "UpperValue": "2",
            "LowerValue": "0",
            "MeasureValue": "1.2",
            "MeasureUnit": "℃",
            "TestResult": detail_result,
            "TestBeginTime": "10:00:00.000",
            "TestEndTime": "10:00:01.000",
        }],
    }


def _count(table: str) -> int:
    with with_read_conn() as conn:
        return int(conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())


def _usage_count(fixture_code: str = "F-NBA-1", unit_no: int = 0) -> int:
    with with_read_conn() as conn:
        row = conn.execute(
            text(
                "SELECT s.usage_count FROM fixture_testunit_states s "
                "JOIN fixtures f ON f.id=s.fixture_id "
                "WHERE f.fixture_code=:code AND s.fixture_unit_no=:unit"
            ),
            {"code": fixture_code, "unit": unit_no},
        ).fetchone()
    return int(row[0]) if row is not None else 0


def test_flow_closed_report_upload_has_null_workpiece_and_stats_csv_work(client, seeded_master):
    _set_module(client, "flow", False)
    # flow 关闭时不依赖流程/工序路线配置。
    with with_conn() as conn:
        conn.execute(text("DELETE FROM process_step_station_fixtures"))
        conn.execute(text("DELETE FROM process_step_program_bindings"))
        conn.execute(text("DELETE FROM process_step_device_models"))
        conn.execute(text("DELETE FROM process_step_tray_models"))
        conn.execute(text("DELETE FROM process_routes"))

    before_counts = {
        table: _count(table)
        for table in (
            "test_records", "test_record_details", "flow_workpieces",
            "flow_active_components", "flow_product_overview", "flow_product_route_logs",
        )
    }
    before_usage = _usage_count()
    payload = _payload(barcode=BARCODE, result=1)
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["success"] is True

    with with_read_conn() as conn:
        row = conn.execute(
            text(
                "SELECT id, workpiece_id, process_code, step_no, process_id, step_id "
                "FROM test_records WHERE barcode=:barcode"
            ),
            {"barcode": BARCODE},
        ).fetchone()
    assert row is not None
    assert row["workpiece_id"] is None
    assert row["process_code"] == ""
    assert row["step_no"] == ""
    assert row["process_id"] is None
    assert row["step_id"] is None
    assert _count("flow_workpieces") == before_counts["flow_workpieces"]
    assert _count("flow_active_components") == before_counts["flow_active_components"]
    assert _count("flow_product_overview") == before_counts["flow_product_overview"]
    assert _count("flow_product_route_logs") == before_counts["flow_product_route_logs"]
    assert _usage_count() == before_usage + 1
    assert _count("test_records") == before_counts["test_records"] + 1
    assert _count("test_record_details") == before_counts["test_record_details"] + 1

    duplicate = client.post("/api/v1/test-results", json=payload).json()
    assert duplicate["success"] is False
    assert duplicate["code"] == "400"
    assert _usage_count() == before_usage + 1

    reports = client.get(
        "/api/ui/product/report-query", params={"barcode": BARCODE}
    ).json()
    assert reports and reports[0]["barcode"] == BARCODE
    assert client.get("/api/ui/dashboard").status_code == 200
    assert client.get("/api/ui/dashboard/live").status_code == 200

    templates = client.get("/api/ui/product/report-csv/templates").json()["templates"]
    assert templates
    csv = client.get(
        "/api/ui/product/report-csv",
        params={"record_id": reports[0]["record_id"], "template": templates[0]},
    )
    assert csv.status_code == 200, csv.text
    assert BARCODE in csv.json()["content"]


def test_payload_result_drives_workpiece_state_not_detail_results(client, seeded_master):
    passed = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-RESULT-PASS", result=1, detail_result=0),
    )
    assert passed.json()["success"] is True
    with with_read_conn() as conn:
        wp = conn.execute(
            text("SELECT workpiece_status, is_locked FROM flow_workpieces WHERE barcode='FM-RESULT-PASS'")
        ).fetchone()
        detail = conn.execute(
            text(
                "SELECT d.test_result FROM test_record_details d "
                "JOIN test_records r ON r.id=d.record_id WHERE r.barcode='FM-RESULT-PASS'"
            )
        ).fetchone()
    assert wp["workpiece_status"] == "PASS"
    assert int(wp["is_locked"]) == 0
    assert int(detail["test_result"]) == 0

    failed = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-RESULT-FAIL", result=0, detail_result=1),
    )
    assert failed.json()["success"] is True
    with with_read_conn() as conn:
        wp = conn.execute(
            text("SELECT workpiece_status, is_locked FROM flow_workpieces WHERE barcode='FM-RESULT-FAIL'")
        ).fetchone()
    assert wp["workpiece_status"] == "FAIL"
    assert int(wp["is_locked"]) == 1


def test_fail_lock_and_fail_offline_are_independent(client, seeded_master):
    _set_module(client, "upload.fail_lock", False)
    no_lock = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-NO-LOCK", result=0),
    )
    assert no_lock.json()["success"] is True
    with with_read_conn() as conn:
        wp = conn.execute(
            text("SELECT workpiece_status, is_locked FROM flow_workpieces WHERE barcode='FM-NO-LOCK'")
        ).fetchone()
        overview = conn.execute(
            text(
                "SELECT o.flow_status FROM flow_product_overview o "
                "JOIN flow_workpieces w ON w.id=o.workpiece_id WHERE w.barcode='FM-NO-LOCK'"
            )
        ).fetchone()
    assert wp["workpiece_status"] == "FAIL"
    assert int(wp["is_locked"]) == 0
    assert overview["flow_status"] == "OFFLINE"

    _set_module(client, "upload.fail_lock", True)
    _set_module(client, "upload.fail_offline", False)
    no_offline = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-NO-OFFLINE", result=0),
    )
    assert no_offline.json()["success"] is True
    with with_read_conn() as conn:
        wp = conn.execute(
            text("SELECT workpiece_status, is_locked FROM flow_workpieces WHERE barcode='FM-NO-OFFLINE'")
        ).fetchone()
        overview = conn.execute(
            text(
                "SELECT o.flow_status FROM flow_product_overview o "
                "JOIN flow_workpieces w ON w.id=o.workpiece_id WHERE w.barcode='FM-NO-OFFLINE'"
            )
        ).fetchone()
    assert wp["workpiece_status"] == "FAIL"
    assert int(wp["is_locked"]) == 1
    assert overview["flow_status"] == "IN_PROCESS"


def test_pass_advance_step_controls_advance_and_terminal_completion(client, seeded_master):
    _set_module(client, "upload.pass_advance_step", False)
    stayed = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-NO-ADVANCE", result=1),
    )
    assert stayed.json()["success"] is True
    with with_read_conn() as conn:
        row = conn.execute(
            text(
                "SELECT o.flow_status, o.current_step FROM flow_product_overview o "
                "JOIN flow_workpieces w ON w.id=o.workpiece_id WHERE w.barcode='FM-NO-ADVANCE'"
            )
        ).fetchone()
    assert row["flow_status"] == "IN_PROCESS"
    assert str(row["current_step"]) == "1"

    _set_module(client, "upload.pass_advance_step", True)
    advanced = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-ADVANCE", result=1),
    )
    assert advanced.json()["success"] is True
    overview = flow_store.get_overview_by_barcode("FM-ADVANCE")
    assert overview is not None
    assert overview["flow_status"] == "IN_PROCESS"
    assert str(overview["current_step"]) == "2"

    terminal = client.post(
        "/api/v1/test-results",
        json=_payload(
            barcode="FM-TERMINAL",
            result=1,
            devicecode="TEST-03",
            fixturecode="F-NBC-1",
            programcode="3",
            programversion="v1.0.0",
            programplanname="FINAL-PLAN",
        ),
    )
    assert terminal.json()["success"] is True
    terminal_overview = flow_store.get_overview_by_barcode("FM-TERMINAL")
    assert terminal_overview is not None
    assert terminal_overview["flow_status"] == "COMPLETED"


def test_fail_offline_retains_active_position_and_tray(client, seeded_master):
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "process_code": "PROC-001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": ["FM-ACTIVE-FAIL"],
            "tray_slots": ["0"],
            "operator": "op",
        },
    )
    assert inbound.status_code == 200, inbound.text
    result = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-ACTIVE-FAIL", result=0, fixturecode="F-NBA-1"),
    )
    assert result.json()["success"] is True
    with with_read_conn() as conn:
        active = conn.execute(
            text(
                "SELECT a.traycode, a.tray_slot, o.flow_status FROM flow_active_components a "
                "JOIN flow_workpieces w ON w.id=a.workpiece_id "
                "JOIN flow_product_overview o ON o.workpiece_id=w.id "
                "WHERE w.barcode='FM-ACTIVE-FAIL'"
            )
        ).fetchone()
    assert active is not None
    assert active["traycode"] == "T02001"
    assert int(active["tray_slot"]) == 0
    assert active["flow_status"] == "OFFLINE"


def test_flow_action_failure_rolls_back_report_and_allows_retry(client, seeded_master, monkeypatch):
    before_counts = {
        table: _count(table)
        for table in (
            "test_records", "test_record_details", "flow_workpieces",
            "flow_product_overview", "flow_product_route_logs",
        )
    }
    before_usage = _usage_count()
    payload = _payload(barcode="FM-ROLLBACK", result=1)

    def boom(*args, **kwargs):
        raise RuntimeError("flow action boom")

    with monkeypatch.context() as patch:
        patch.setattr(flow_store, "append_route_log", boom)
        response = client.post("/api/v1/test-results", json=payload)
        assert response.status_code == 500, response.text
        assert response.json()["success"] is False
        for table, count in before_counts.items():
            assert _count(table) == count, table
        assert _usage_count() == before_usage

    retry = client.post("/api/v1/test-results", json=payload)
    assert retry.status_code == 200, retry.text
    assert retry.json()["success"] is True
    assert _count("test_records") == before_counts["test_records"] + 1
    assert _count("test_record_details") == before_counts["test_record_details"] + 1
    assert _usage_count() == before_usage + 1

def test_flow_capability_off_blocks_flow_ui_endpoints_without_writes(client, seeded_master):
    before = {
        table: _count(table)
        for table in (
            "flow_workpieces", "flow_active_components",
            "flow_product_overview", "flow_product_route_logs",
        )
    }
    _set_module(client, "flow", False)
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "process_code": "PROC-001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": ["FM-FLOW-OFF-INBOUND"],
            "tray_slots": ["0"],
            "operator": "op",
        },
    )
    assert inbound.status_code == 403
    assert "工件流转功能已关闭" in inbound.json()["detail"]

    overview = client.get("/api/ui/product/flow-overview")
    assert overview.status_code == 403
    assert "工件流转功能已关闭" in overview.json()["detail"]
    for table, count in before.items():
        assert _count(table) == count, table

def test_fixture_usage_track_off_skips_usage_but_keeps_report(client, seeded_master):
    before_records = _count("test_records")
    before_usage = _usage_count()
    _set_module(client, "fixture_usage.track", False)
    response = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-NO-USAGE", result=1),
    )
    assert response.json()["success"] is True
    assert _count("test_records") == before_records + 1
    assert _usage_count() == before_usage

def test_backfill_time_comparison_uses_parsed_datetime(client, seeded_master):
    """未补零的旧日期字符串不能因字典序更大而覆盖更新状态。"""
    newest = client.post(
        "/api/v1/test-results",
        json=_payload(
            barcode="FM-BACKFILL-TIME",
            result=1,
            test_time="2026/12/29 10:00:00.000",
        ),
    )
    assert newest.json()["success"] is True
    with with_read_conn() as conn:
        before_routes = int(conn.execute(text("SELECT COUNT(*) FROM flow_product_route_logs")).scalar_one())
        before_active = int(conn.execute(text("SELECT COUNT(*) FROM flow_active_components")).scalar_one())
    before_usage = _usage_count()

    older = client.post(
        "/api/v1/test-results",
        json=_payload(
            barcode="FM-BACKFILL-TIME",
            result=0,
            test_time="2026/9/9 23:59:59.000",
        ),
    )
    assert older.json()["success"] is True

    with with_read_conn() as conn:
        wp = conn.execute(
            text("SELECT workpiece_status, is_locked FROM flow_workpieces WHERE barcode='FM-BACKFILL-TIME'")
        ).fetchone()
        overview = conn.execute(
            text(
                "SELECT o.flow_status, o.current_step FROM flow_product_overview o "
                "JOIN flow_workpieces w ON w.id=o.workpiece_id WHERE w.barcode='FM-BACKFILL-TIME'"
            )
        ).fetchone()
        reports = conn.execute(
            text("SELECT result FROM test_records WHERE barcode='FM-BACKFILL-TIME' ORDER BY id")
        ).fetchall()
        after_routes = int(conn.execute(text("SELECT COUNT(*) FROM flow_product_route_logs")).scalar_one())
        after_active = int(conn.execute(text("SELECT COUNT(*) FROM flow_active_components")).scalar_one())
    assert wp["workpiece_status"] == "PASS"
    assert int(wp["is_locked"]) == 0
    assert overview["flow_status"] == "IN_PROCESS"
    assert str(overview["current_step"]) == "2"
    assert [int(row[0]) for row in reports] == [1, 0]
    assert after_routes == before_routes
    assert after_active == before_active
    assert _usage_count() == before_usage + 1


def _active_row(barcode: str):
    with with_read_conn() as conn:
        return conn.execute(
            text(
                "SELECT a.traycode, a.tray_slot, a.updated_at "
                "FROM flow_active_components a "
                "JOIN flow_workpieces w ON w.id=a.workpiece_id "
                "WHERE w.barcode=:barcode"
            ),
            {"barcode": barcode},
        ).fetchone()


def _barcode_active_exists(barcode: str) -> bool:
    with with_read_conn() as conn:
        row = conn.execute(
            text(
                "SELECT 1 FROM flow_active_components a "
                "JOIN flow_workpieces w ON w.id=a.workpiece_id WHERE w.barcode=:barcode"
            ),
            {"barcode": barcode},
        ).fetchone()
    return row is not None


def _turn_off_all_upload_actions(client) -> None:
    _set_module(client, "upload.fail_lock", False)
    _set_module(client, "upload.fail_offline", False)
    _set_module(client, "upload.pass_advance_step", False)


def test_all_actions_off_pass_final_skips_active_upsert_but_keeps_ledger(client, seeded_master):
    _turn_off_all_upload_actions(client)
    before_records = _count("test_records")
    response = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-ALL-OFF-PASS", result=1),
    )
    assert response.json()["success"] is True
    assert _count("test_records") == before_records + 1
    assert _count("flow_workpieces") >= 1
    assert not _barcode_active_exists("FM-ALL-OFF-PASS")
    with with_read_conn() as conn:
        wp = conn.execute(
            text(
                "SELECT workpiece_status, is_locked FROM flow_workpieces "
                "WHERE barcode='FM-ALL-OFF-PASS'"
            )
        ).fetchone()
        overview = conn.execute(
            text(
                "SELECT o.flow_status, o.current_step FROM flow_product_overview o "
                "JOIN flow_workpieces w ON w.id=o.workpiece_id "
                "WHERE w.barcode='FM-ALL-OFF-PASS'"
            )
        ).fetchone()
        events = conn.execute(
            text(
                "SELECT event_type FROM flow_product_route_logs l "
                "JOIN flow_workpieces w ON w.id=l.workpiece_id "
                "WHERE w.barcode='FM-ALL-OFF-PASS'"
            )
        ).fetchall()
    assert wp["workpiece_status"] == "PASS"
    assert int(wp["is_locked"]) == 0
    assert overview is not None
    assert overview["flow_status"] == "IN_PROCESS"
    assert str(overview["current_step"]) == "1"
    assert [row["event_type"] for row in events] == ["TEST_PASS"]


def test_all_actions_off_fail_final_skips_active_upsert_without_lock(client, seeded_master):
    _turn_off_all_upload_actions(client)
    response = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-ALL-OFF-FAIL", result=0),
    )
    assert response.json()["success"] is True
    assert not _barcode_active_exists("FM-ALL-OFF-FAIL")
    with with_read_conn() as conn:
        wp = conn.execute(
            text(
                "SELECT workpiece_status, is_locked FROM flow_workpieces "
                "WHERE barcode='FM-ALL-OFF-FAIL'"
            )
        ).fetchone()
        overview = conn.execute(
            text(
                "SELECT o.flow_status FROM flow_product_overview o "
                "JOIN flow_workpieces w ON w.id=o.workpiece_id "
                "WHERE w.barcode='FM-ALL-OFF-FAIL'"
            )
        ).fetchone()
        events = conn.execute(
            text(
                "SELECT event_type FROM flow_product_route_logs l "
                "JOIN flow_workpieces w ON w.id=l.workpiece_id "
                "WHERE w.barcode='FM-ALL-OFF-FAIL'"
            )
        ).fetchall()
    assert wp["workpiece_status"] == "FAIL"
    assert int(wp["is_locked"]) == 0
    assert overview["flow_status"] == "IN_PROCESS"
    assert [row["event_type"] for row in events] == ["TEST_FAIL"]


def test_fail_lock_enabled_still_upserts_active_and_locks(client, seeded_master):
    _set_module(client, "upload.fail_lock", True)
    _set_module(client, "upload.fail_offline", False)
    _set_module(client, "upload.pass_advance_step", False)
    response = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-LOCK-ON", result=0),
    )
    assert response.json()["success"] is True
    assert _barcode_active_exists("FM-LOCK-ON")
    with with_read_conn() as conn:
        wp = conn.execute(
            text(
                "SELECT workpiece_status, is_locked FROM flow_workpieces "
                "WHERE barcode='FM-LOCK-ON'"
            )
        ).fetchone()
    assert wp["workpiece_status"] == "FAIL"
    assert int(wp["is_locked"]) == 1


def test_pass_advance_enabled_still_upserts_active(client, seeded_master):
    _set_module(client, "upload.fail_lock", True)
    _set_module(client, "upload.fail_offline", True)
    _set_module(client, "upload.pass_advance_step", True)
    response = client.post(
        "/api/v1/test-results",
        json=_payload(barcode="FM-ADV-ON", result=1),
    )
    assert response.json()["success"] is True
    assert _barcode_active_exists("FM-ADV-ON")
    overview = flow_store.get_overview_by_barcode("FM-ADV-ON")
    assert overview is not None
    assert str(overview["current_step"]) == "2"


def test_all_actions_off_active_component_untouched(client, seeded_master):
    barcode = "FM-ALL-OFF-KEEP"
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "process_code": "PROC-001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": [barcode],
            "tray_slots": ["0"],
            "operator": "op",
        },
    )
    assert inbound.status_code == 200, inbound.text
    before = _active_row(barcode)
    assert before is not None
    _turn_off_all_upload_actions(client)
    response = client.post(
        "/api/v1/test-results",
        json=_payload(barcode=barcode, result=1, fixturecode="F-NBA-1"),
    )
    assert response.json()["success"] is True
    after = _active_row(barcode)
    assert after is not None
    assert tuple(after) == tuple(before)
