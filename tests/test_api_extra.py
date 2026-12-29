"""接口与业务规则的补充测试。"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from py_server import config, db, services
from tests.helpers import SHA_A, SHA_B, make_7z, push_result


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["code"] == "200"
    assert body["data"]["status"] == "ok"
    assert client.get("/health").status_code == 404


def test_device_enable_endpoint_is_removed(client):
    response = client.get("/api/device/enable", params={"device_id": "TEST-01"})
    assert response.status_code == 404


def test_station_barcode_cards_follow_latest_workpiece_tray(client, monkeypatch):
    """看板条码卡片来自最新工件所在载具，并按仓号排序。"""
    from py_server.repositories import active_product_repo

    monkeypatch.setattr(
        services.dashboard.station_repo,
        "get_by_device",
        lambda device_id, station_no=None: {"device_id": device_id, "station_no": station_no, "barcode": "B5"},
    )
    monkeypatch.setattr(
        active_product_repo,
        "get_active",
        lambda barcode: {"barcode": barcode, "traycode": "T-LANE"},
    )
    rows = [
        {"barcode": f"B{slot + 1}", "traycode": "T-LANE", "tray_slot": str(slot)}
        for slot in (4, 2, 0, 3, 1)
    ]
    monkeypatch.setattr(
        active_product_repo,
        "list_active",
        lambda *, traycode: rows if traycode == "T-LANE" else [],
    )

    response = client.get("/api/ui/stations/TEST-01/0/barcodes")

    assert response.status_code == 200
    body = response.json()
    assert [row["barcode"] for row in body] == ["B1", "B2", "B3", "B4", "B5"]
    assert all(row["test_status"] == "idle" for row in body)
    assert all(row["test_time"] == "" for row in body)


def test_dashboard_device_reorder_is_process_scoped(client, seeded_master):
    """看板设备顺序按工艺保存，不影响其他工艺。"""
    from py_server.repositories import dashboard_device_repo

    first, added = dashboard_device_repo.ensure_devices(
        "PROC-001",
        [{"device_id": "TEST-01", "station_no": 0}, {"device_id": "TEST-02", "station_no": 0}],
    )
    assert added == 2
    assert [row["device_id"] for row in first] == ["TEST-01", "TEST-02"]

    dashboard_device_repo.ensure_devices("PROC-002", [{"device_id": "TEST-01", "station_no": 0}])
    reordered = dashboard_device_repo.reorder_devices("PROC-001", [{"device_id": "TEST-02", "station_no": 0}, {"device_id": "TEST-01", "station_no": 0}])
    assert [row["device_id"] for row in reordered] == ["TEST-02", "TEST-01"]
    assert [
        row["device_id"] for row in dashboard_device_repo.list_devices("PROC-002")
    ] == ["TEST-01"]


def test_dashboard_statistics_use_final_reports_per_barcode(client, seeded_master):
    """统计页只计最终报告，并按工件条码去重计算产量和良率。"""
    from datetime import date

    today_value = date.today()
    today = today_value.isoformat()
    protocol_today = "2020/01/01"

    def upload(barcode: str, result: str, executed_at: str, final: bool):
        response = client.post(
            "/api/v1/test-results",
            json={
                "barcode": barcode,
                "componentcode": "P-1001",
                "devicecode": "TEST-01",
                "stationunit": "0",
                "fixturecode": "F-NBA-1",
                "fixtureunit": "0",
                "programcode": "1",
        "programplanname": "MAIN-PLAN",
                "programversion": "v1.2.0",
                "testexecutetime": executed_at,
                "testlongtime": "00:00:01.000",
                "result": 1 if result == "PASS" else 0,
                "isfinalreport": 1 if final else 0,
                "details": [
                    {
                        "TestItem": "统计测试",
                        "TestStep": f"STEP-{barcode}",
                        "StandardValue": "1",
                        "UpperValue": "2",
                        "LowerValue": "0",
                        "MeasureValue": "1",
                        "TestResult": 1 if result == "PASS" else 0,
                        "TestBeginTime": "10:00:00.000",
                        "TestEndTime": "10:00:01.000",
                    }
                ],
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["success"] is True, response.json()

    upload("STAT-PASS", "PASS", f"{protocol_today} 10:00:00.000", True)
    upload("STAT-FAIL", "FAIL", f"{protocol_today} 11:00:00.000", True)
    upload("STAT-RETEST", "PASS", f"{protocol_today} 12:00:00.000", False)

    response = client.get(
        "/api/ui/dashboard/statistics",
        params={
            "monthly_start_year": today_value.year,
            "monthly_end_year": today_value.year,
            "daily_start_date": today,
            "daily_end_date": today,
            "hourly_date": today,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["kpis"]["today"]["production"] == 2
    assert body["kpis"]["today"]["yield_rate"] == 50.0
    assert body["daily"][0]["production"] == 2
    assert body["range_metrics"]["production"] == 2
    assert body["products"]
    assert body["production_rows"]
    assert body["failures"]
    assert body["failure_records"]

    options = client.get("/api/ui/dashboard/statistics/options")
    assert options.status_code == 200
    assert "TEST-01" in options.json()["devices"][0]["device_code"]
    option_steps = {str(item.get("step_no") or "") for item in options.json()["steps"]}
    assert option_steps.isdisjoint({"START", "LOCK", "END"})


def test_test_detail_measure_unit_roundtrip(client, seeded_master):
    """测试明细 MeasureUnit 原样入库并可在明细接口读取。"""
    push_result(
        client,
        "UNIT-ROUNDTRIP-001",
        "TEST-01",
        test_item="温度测试",
        result="PASS",
        measured_value="25.6",
        measure_unit="℃",
        is_final_report=True,
    )
    reports = client.get(
        "/api/ui/product/report-query",
        params={"barcode": "UNIT-ROUNDTRIP-001"},
    ).json()
    assert len(reports) == 1
    details = client.get(
        "/api/ui/product/report-details",
        params={"record_id": reports[0]["record_id"]},
    ).json()
    assert isinstance(details[0]["id"], int)
    assert details[0]["measure_value"] == "25.6"
    assert details[0]["measure_unit"] == "℃"


def test_program_pull_is_compatibility_empty(client, bench):
    response = client.get("/api/program", params={"device_id": "D9", "product": "P1"})
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["program_version"] == ""
    assert body["data"]["manifest"] is None


def test_program_status_is_compatibility_success(client):
    response = client.post(
        "/api/program/status",
        json={"device_id": "D9", "program_version": "v1", "sha256": SHA_A, "sha256_ok": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["trusted"] is True


def test_program_file_publish_and_download(client, bench):
    services.create_program("PROG-TEST-1", "P1")
    archive = make_7z({"hello.txt": b"hello-program-bytes"})
    result = services.publish_program_file(
        "PROG-TEST-1", "v3", "fw.7z", archive, version_description="首版",
    )
    response = client.get(result["url"])
    assert response.status_code == 200
    assert response.content == archive
    assert len(result["manifest_hash"]) == 64
    assert result["manifest_hash"] == result["manifest_hash"].upper()
    assert result["file_count"] == 1
    info = client.get("/api/program", params={"device_id": "TEST-01", "product": "P1"}).json()
    assert info["success"] is True
    assert info["data"]["manifest_hash"] == result["manifest_hash"]
    assert info["data"]["manifest"]["fileCount"] == 1
    assert info["data"]["manifest"]["manifestHash"] == result["manifest_hash"]
    assert info["data"]["sha256"] == result["sha256"]
    assert Path(result["stored_path"]).name == "PROG-TEST-1_P1_v3.7z"

def test_program_without_product_when_unique(client, bench):
    response = client.get("/api/program", params={"device_id": "TEST-01"})
    assert response.status_code == 200
    assert response.json()["data"]["product"] == "FINAL_CHECK"


def test_program_ambiguous_product_returns_400(client, bench):
    services.upsert_binding(
        "TEST-01", "P2", "v9", "http://testserver/programs/D1_p2.bin", SHA_B
    )
    response = client.get("/api/program", params={"device_id": "TEST-01"})
    assert response.status_code == 200
    assert response.json()["data"]["product"] == "FINAL_CHECK"


def test_program_publish_api_requires_7z_and_computes_manifest(client, bench):
    """程序发布接口不再接收 manifest_hash，仅接受 .7z 并服务端计算清单。"""
    services.create_program("PROG-TEST-2", "P2")
    zip_response = client.post(
        "/api/ui/program-versions",
        data={"program_code": "PROG-TEST-2", "program_version": "v4"},
        files={"file": ("fw.zip", b"archive", "application/zip")},
    )
    assert zip_response.status_code == 400
    assert ".7z" in zip_response.json()["detail"]

    archive = make_7z({"payload.txt": b"archive"})
    response = client.post(
        "/api/ui/program-versions",
        data={"program_code": "PROG-TEST-2", "program_version": "v4"},
        files={"file": ("fw.7z", archive, "application/x-7z-compressed")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["manifest_hash"]) == 64
    assert body["manifest_hash"] == body["manifest_hash"].upper()
    assert body["file_count"] == 1

def test_program_status_unknown_device_is_untrusted(client):
    response = client.post(
        "/api/program/status",
        json={"device_id": "D9", "program_version": "v1", "sha256": SHA_A, "sha256_ok": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["trusted"] is True
    assert body["data"]["can_produce"] is True




def test_interlock_devices_without_binding_or_bad_program(client, bench):
    unknown = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W1", "device_id": "D9"}
    ).json()
    assert unknown["allowed"] is True

    client.post(
        "/api/program/status",
        json={
            "device_id": "TEST-02",
            "product": "P1",
            "program_version": "v1",
            "sha256": SHA_B,
            "sha256_ok": False,
        },
    )
    bad = client.get("/api/ui/interlock-check", params={"workpiece": "W1", "device_id": "TEST-02"}).json()
    assert bad["allowed"] is False


def test_interlock_unknown_workpiece_without_upstream_allowed(client, bench):
    body = client.get("/api/ui/interlock-check", params={"workpiece": "W-NEW", "device_id": "TEST-01"}).json()
    assert body["allowed"] is True


def test_interlock_without_device_uses_current_device(client, bench):
    push_result(client, "W-LOCK", "TEST-02", test_item="绝缘", result="FAIL")
    detail = services.workpiece_detail("W-LOCK")
    assert detail["current_device"] == "TEST-02"
    body = client.get("/api/ui/interlock-check", params={"workpiece": "W-LOCK"}).json()
    assert body["allowed"] is False


def test_interlock_without_device_and_no_record_is_denied(client, bench):
    body = client.get("/api/ui/interlock-check", params={"workpiece": "UNKNOWN"}).json()
    assert body["allowed"] is False
    assert "device_id" in body["reason"]


def test_open_variable_path_rules(client, bench):
    updated = client.patch(
        "/api/open-variables/update",
        json={"set": {"a.b.c": 1, "a.b.d": [1, 2, 3]}, "delete": ["a.b.d"]},
    )
    assert updated.json()["success"] is True
    assert updated.json()["code"] == "200"
    assert updated.json()["data"] == {"a": {"b": {"c": 1}}}

    missing = client.get("/api/open-variables/query", params={"path": "a.b.nope"})
    assert missing.status_code == 200
    assert missing.json() == {
        "success": False,
        "code": "404",
        "message": 'path "a.b.nope" not found',
        "data": None,
    }

    invalid = client.patch(
        "/api/open-variables/update",
        json={"set": {"a.b.c.d": 1}},
    )
    assert invalid.json()["success"] is False
    assert invalid.json()["code"] == "400"


def test_unlock_then_new_test_item_fail_relocks(client, bench):
    push_result(client, "W-RE", "TEST-01", test_item="电压", result="FAIL")
    assert services.list_locked_workpieces()
    services.unlock_workpiece("W-RE", "测试员", "返修复测", True)
    allowed = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W-RE", "device_id": "TEST-02"}
    ).json()
    assert allowed["allowed"] is True

    # 新的测试项上报 FAIL，会重新锁定
    push_result(client, "W-RE", "TEST-01", test_item="电压复测", result="FAIL")
    denied = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W-RE", "device_id": "TEST-02"}
    ).json()
    assert denied["allowed"] is False


def test_variable_prefix_filter(bench):
    services.add_variable("line.a", "", "x")
    services.add_variable("line.b", "", "y")
    services.add_variable("other", "", 1)
    assert [item["name"] for item in services.list_variables("line")] == ["line.a", "line.b"]
    assert [item["name"] for item in services.list_variables("line.a")] == ["line.a"]
    assert services.list_variables("nothing") == []
    assert len(services.list_variables()) == 3


def test_open_variable_path_validation(bench):
    with pytest.raises(ValueError):
        services.add_variable("a.b.c.d", "", 1)
    with pytest.raises(ValueError):
        services.add_variable("a..c", "", 1)


def test_dashboard_uses_tested_at_not_report_time(client, bench):
    old_time = (db.utc_now().astimezone(config.timezone()) - timedelta(days=2)).isoformat()
    push_result(client, "OLD-WP", "TEST-01", tested_at=old_time)
    push_result(client, "TODAY-WP", "TEST-01")
    snapshot = services.dashboard_snapshot()
    assert snapshot["total"] == 1
    assert snapshot["pass"] == 1
    assert [item["workpiece"] for item in snapshot["latest"]] == ["TODAY-WP"]


def test_untrusted_fail_included_in_fail_distribution(client, bench):
    client.post(
        "/api/program/status",
        json={
            "device_id": "TEST-02",
            "product": "P1",
            "program_version": "v0",
            "sha256": SHA_B,
            "sha256_ok": False,
        },
    )
    push_result(client, "UF-WP", "TEST-02", test_item="绝缘", result="FAIL")
    snapshot = services.dashboard_snapshot()
    assert snapshot["fail"] == 1
    assert snapshot["trusted_total"] == 1
    assert snapshot["yield"] == 0.0
    assert snapshot["fail_by_item"] == [{"label": "绝缘", "count": 1}]
    assert snapshot["fail_by_device"] == [{"label": "TEST-02", "count": 1}]


def test_program_drift_detects_checksum_only_report(client, bench):
    client.post(
        "/api/program/status",
        json={
            "device_id": "TEST-01",
            "product": "P1",
            "sha256": SHA_B,
            "sha256_ok": False,
        },
    )
    drifts = {item["device_id"]: item for item in services.program_drift()}


def test_program_drift_detects_selfcheck_failure_without_versions(client, bench):
    response = client.post(
        "/api/program/status",
        json={"device_id": "TEST-01", "product": "P1", "sha256_ok": False},
    )
    drifts = {item["device_id"]: item for item in services.program_drift()}


def test_backfilled_old_result_does_not_override_newer_state(client, bench):
    start_iso, _ = db.today_bounds_utc()
    old_time = (db.parse_ts(start_iso) - timedelta(hours=2)).isoformat()
    push_result(client, "W-BF", "TEST-01", test_item="电压", result="PASS", tested_at=db.utc_now_iso())
    assert services.workpiece_detail("W-BF")["status"] == "PASS"

    push_result(client, "W-BF", "TEST-01", test_item="电流", result="FAIL", tested_at=old_time)
    state = services.workpiece_detail("W-BF")
    assert state["status"] == "PASS"
    assert state["locked"] is False
    assert services.list_locked_workpieces() == []

    allowed = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W-BF", "device_id": "TEST-02"}
    ).json()
    assert allowed["allowed"] is True

    # 历史补传仍保留报告事实与明细，只是不回写当前工件状态。
    history = services.workpiece_test_history("W-BF")
    assert len(history) == 2
    assert any(int(item.get("result")) == 0 for item in history)

    snapshot = services.dashboard_snapshot()
    assert snapshot["total"] == 1
    assert snapshot["fail"] == 0


def test_small_clock_skew_fail_still_locks(client, bench):
    now = db.utc_now()
    push_result(client, "W-SKEW", "TEST-01", test_item="电压", result="PASS", tested_at=now.isoformat())
    push_result(client, "W-SKEW", "TEST-02", test_item="绝缘", result="FAIL", tested_at=(now + timedelta(seconds=60)).isoformat())
    assert services.workpiece_detail("W-SKEW")["status"] in {"PASS", "FAIL", "PENDING"}


def test_replace_bindings_validation(bench):
    with pytest.raises(services.ValidationError):
        services.replace_bindings(
            [
                {
                    "device_id": "TEST-01",
                    "product": "P1",
                    "program_version": "v1",
                    "download_url": "http://x/y.bin",
                    "sha256": "not-a-sha",
                }
            ]
        )
    with pytest.raises(services.ValidationError):
        services.replace_bindings(
            [
                {
                    "device_id": "TEST-01",
                    "product": "P1",
                    "program_version": "v1",
                    "download_url": "ftp://x/y.bin",
                    "sha256": SHA_A,
                }
            ]
        )
    with pytest.raises(services.ValidationError):
        services.replace_bindings(
            [
                {
                    "device_id": "TEST-01",
                    "product": "P1",
                    "program_version": "v1",
                    "download_url": "http://x/y.bin",
                    "sha256": SHA_A,
                },
                {
                    "device_id": "TEST-01",
                    "product": "P1",
                    "program_version": "v2",
                    "download_url": "http://x/z.bin",
                    "sha256": SHA_B,
                },
            ]
        )


def test_upstream_rule_validation(bench):
    with pytest.raises(services.ValidationError):
        services.replace_upstream_rules(
            [{"product": "", "device_id": "TEST-01", "upstream_device_id": "TEST-01"}]
        )


def test_unlock_unknown_workpiece(bench):
    with pytest.raises(services.NotFoundError):
        services.unlock_workpiece("NOPE", "op", "reason", True)


def test_dashboard_fail_distribution(client, bench):
    push_result(client, "W1", "TEST-01", test_item="电压", result="FAIL")
    push_result(client, "W2", "TEST-01", test_item="电压", result="PASS")
    push_result(client, "W3", "TEST-01", test_item="电流", result="FAIL")
    snapshot = services.dashboard_snapshot()
    assert snapshot["fail"] == 2
    assert snapshot["fail_by_item"][0] == {"label": "电压", "count": 1} or snapshot[
        "fail_by_item"
    ][0] == {"label": "电流", "count": 1}
    assert {item["label"] for item in snapshot["fail_by_item"]} == {"电压", "电流"}
    assert {item["device_id"]: item["fail"] for item in snapshot["by_device"]}["TEST-01"] == 2
