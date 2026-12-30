"""功能模块注册表、作用域解析、配置审计与管理员写接口鉴权测试。"""

from __future__ import annotations

from sqlalchemy import text

from py_server.domain.feature_modules import catalog, resolve_modules
from py_server.repositories.base import with_read_conn
from tests.helpers import SHA_A, make_7z


EXPECTED_KEYS = {
    "test_report", "flow", "program_manage", "program_download",
    "checkin.product_route", "checkin.device_station", "checkin.fixture",
    "checkin.tray", "checkin.interlock", "checkin.fixture_usage_limit",
    "checkin.program.registered", "checkin.program.enabled", "checkin.program.binding_match",
    "program.report.registered", "program.report.enabled", "program.report.binding_match",
    "fixture_usage.track",
    "program.download.resolve_by_binding", "program.download.enabled_only",
    "upload.fail_lock", "upload.fail_offline", "upload.pass_advance_step",
}


def _admin_headers(client) -> dict[str, str]:
    response = client.post(
        "/api/ui/users/login",
        json={"username": "admin", "password": "admin"},
    )
    assert response.status_code == 200, response.text
    token = response.json().get("token")
    assert token
    return {"Authorization": f"Bearer {token}"}


def _set_module(
    client,
    key: str,
    enabled: bool | None,
    *,
    scope_type: str = "global",
    scope_id: str = "",
    headers: dict[str, str] | None = None,
):
    response = client.put(
        f"/api/ui/feature-modules/{key}",
        json={"scope_type": scope_type, "scope_id": scope_id, "enabled": enabled},
        headers=headers or _admin_headers(client),
    )
    assert response.status_code == 200, response.text
    return response.json()


def _module(client, key: str, *, process_code: str = "", step_no: str = "") -> dict:
    response = client.get(
        "/api/ui/feature-modules",
        params={"process_code": process_code, "step_no": step_no},
    )
    assert response.status_code == 200, response.text
    return next(item for item in response.json()["modules"] if item["key"] == key)


def _upload_payload(**overrides) -> dict:
    payload = {
        "barcode": "FM-REPORT-001",
        "componentcode": "P-1001",
        "devicecode": "TEST-01",
        "stationunit": "0",
        "fixturecode": "F-NBA-1",
        "fixtureunit": "0",
        "programcode": "1",
        "programversion": "v1.2.0",
        "programplanname": "MAIN-PLAN",
        "testexecutetime": "2026/12/29 10:00:00.000",
        "testlongtime": "00:00:01.000",
        "result": 1,
        "isfinalreport": 1,
        "details": [{
            "TestItem": "温度",
            "TestStep": "S1",
            "StandardValue": "1",
            "UpperValue": "2",
            "LowerValue": "0",
            "MeasureValue": "1.2",
            "MeasureUnit": "℃",
            "TestResult": 1,
            "TestBeginTime": "10:00:00.000",
            "TestEndTime": "10:00:01.000",
        }],
    }
    payload.update(overrides)
    return payload


def _count(table: str) -> int:
    with with_read_conn() as conn:
        return int(conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())


def test_first_batch_catalog_and_defaults():
    definitions = {item.key: item for item in catalog()}
    assert set(definitions) == EXPECTED_KEYS
    for key in ("test_report", "flow", "program_manage", "program_download"):
        assert definitions[key].supported_scopes == ("global",)
    assert definitions["program_download"].dependencies == ("program_manage",)
    for key in (
        "checkin.product_route",
        "checkin.device_station",
        "checkin.fixture",
        "checkin.tray",
        "checkin.interlock",
    ):
        assert definitions[key].dependencies == ("flow",)
        assert definitions[key].default_enabled is True
        assert definitions[key].supported_scopes == ("global", "process", "step")
    assert definitions["checkin.fixture_usage_limit"].dependencies == ("fixture_usage.track",)
    assert definitions["checkin.fixture_usage_limit"].default_enabled is True
    assert definitions["checkin.program.registered"].default_enabled is True
    assert definitions["checkin.program.enabled"].default_enabled is False
    assert definitions["checkin.program.binding_match"].default_enabled is False
    assert definitions["checkin.program.registered"].dependencies == ("program_manage",)
    assert definitions["checkin.program.enabled"].dependencies == ("program_manage",)
    assert definitions["checkin.program.binding_match"].dependencies == ("program_manage", "flow")
    assert definitions["fixture_usage.track"].dependencies == ("test_report",)
    assert definitions["program.report.registered"].default_enabled is True
    assert definitions["program.report.enabled"].default_enabled is False
    assert definitions["program.report.binding_match"].default_enabled is False
    assert definitions["program.download.resolve_by_binding"].default_enabled is False
    assert definitions["program.download.enabled_only"].default_enabled is True
    assert definitions["upload.fail_lock"].default_enabled is True
    assert definitions["upload.fail_offline"].default_enabled is True
    assert definitions["upload.pass_advance_step"].default_enabled is True


def test_scope_priority_inheritance_and_parent_dependency():
    overrides = {
        ("checkin.product_route", "global", ""): False,
        ("checkin.product_route", "process", "PROC-001"): True,
        ("checkin.product_route", "step", "1"): False,
    }
    resolved = resolve_modules(overrides, process_code="PROC-001", step_no="1")
    assert resolved["checkin.product_route"].effective is False
    assert resolved["checkin.product_route"].base_source == "step"

    process_only = resolve_modules(overrides, process_code="PROC-001", step_no="2")
    assert process_only["checkin.product_route"].effective is True
    assert process_only["checkin.product_route"].base_source == "process"

    other_process = resolve_modules(overrides, process_code="PROC-002", step_no="2")
    assert other_process["checkin.product_route"].effective is False
    assert other_process["checkin.product_route"].base_source == "global"

    defaults = resolve_modules({})
    assert defaults["checkin.product_route"].base_source == "default"
    assert defaults["checkin.product_route"].effective is True

    flow_off = resolve_modules({("flow", "global", ""): False})
    assert flow_off["checkin.product_route"].effective is False
    assert "flow" in flow_off["checkin.product_route"].blocked_by
    assert flow_off["upload.fail_lock"].effective is False

    report_off = resolve_modules({("test_report", "global", ""): False})
    assert report_off["fixture_usage.track"].effective is False
    assert "test_report" in report_off["fixture_usage.track"].blocked_by
    assert report_off["checkin.fixture_usage_limit"].effective is False
    assert "fixture_usage.track" in report_off["checkin.fixture_usage_limit"].blocked_by

    program_off = resolve_modules({("program_manage", "global", ""): False})
    assert program_off["program_download"].effective is False
    assert program_off["program.report.registered"].effective is False
    assert program_off["program.report.enabled"].effective is False
    assert program_off["program.report.binding_match"].effective is False
    assert program_off["checkin.program.registered"].effective is False
    assert program_off["checkin.program.enabled"].effective is False
    assert program_off["checkin.program.binding_match"].effective is False

    flow_off_program = resolve_modules({("flow", "global", ""): False})
    assert flow_off_program["checkin.program.binding_match"].effective is False
    assert "flow" in flow_off_program["checkin.program.binding_match"].blocked_by


def test_feature_config_api_requires_admin_token_and_records_audit(client, seeded_master):
    catalog_response = client.get("/api/ui/feature-modules")
    assert catalog_response.status_code == 200
    assert {item["key"] for item in catalog_response.json()["modules"]} == EXPECTED_KEYS

    unauthorized = client.put(
        "/api/ui/feature-modules/checkin.product_route",
        json={"scope_type": "global", "scope_id": "", "enabled": False},
    )
    assert unauthorized.status_code == 401
    forged = client.put(
        "/api/ui/feature-modules/checkin.product_route",
        json={"scope_type": "global", "scope_id": "", "enabled": False},
        headers={"Authorization": "Bearer forged", "X-User": "admin", "X-Role": "admin"},
    )
    assert forged.status_code == 401

    engineer = client.post(
        "/api/ui/users",
        json={"username": "engineer-fm", "password": "secret-1", "role": "engineer"},
    )
    assert engineer.status_code == 201, engineer.text
    engineer_login = client.post(
        "/api/ui/users/login",
        json={"username": "engineer-fm", "password": "secret-1"},
    ).json()
    engineer_headers = {"Authorization": f"Bearer {engineer_login['token']}"}
    forbidden = client.put(
        "/api/ui/feature-modules/checkin.product_route",
        json={"scope_type": "global", "scope_id": "", "enabled": False},
        headers=engineer_headers,
    )
    assert forbidden.status_code == 403

    admin_headers = _admin_headers(client)
    global_update = _set_module(
        client, "checkin.product_route", False, headers=admin_headers
    )
    assert global_update["changed"] is True
    assert global_update["old_value"] is None
    assert global_update["new_value"] is False

    assert _module(client, "checkin.product_route")["effective"] is False
    assert _module(client, "checkin.product_route")["effective_source"] == "global"

    _set_module(
        client, "checkin.product_route", True, scope_type="process", scope_id="PROC-001", headers=admin_headers
    )
    process_module = _module(client, "checkin.product_route", process_code="PROC-001")
    assert process_module["effective"] is True
    assert process_module["effective_source"] == "process"

    _set_module(
        client, "checkin.product_route", False, scope_type="step", scope_id="1", headers=admin_headers
    )
    step_module = _module(client, "checkin.product_route", process_code="PROC-001", step_no="1")
    assert step_module["effective"] is False
    assert step_module["effective_source"] == "step"

    # 清除工序覆盖后回落到工艺覆盖。
    cleared = _set_module(
        client, "checkin.product_route", None, scope_type="step", scope_id="1", headers=admin_headers
    )
    assert cleared["changed"] is True
    assert cleared["new_value"] is None
    assert _module(client, "checkin.product_route", process_code="PROC-001", step_no="1")["effective"] is True

    audit = client.get(
        "/api/ui/feature-modules/audit",
        params={"module_key": "checkin.product_route"},
    )
    assert audit.status_code == 200
    rows = audit.json()
    assert len(rows) == 4
    assert rows[0]["new_value"] is None
    assert rows[0]["scope_type"] == "step"
    assert rows[0]["scope_id"] == "1"
    assert all(row["changed_by"] == "admin" for row in rows)
    assert any(row["old_value"] is None and row["new_value"] is True for row in rows)

    with with_read_conn() as conn:
        stored = conn.execute(
            text(
                "SELECT scope_type, scope_id, enabled FROM feature_module_settings "
                "WHERE module_key='checkin.product_route' ORDER BY id"
            )
        ).fetchall()
        audit_count = conn.execute(
            text("SELECT COUNT(*) FROM feature_module_audit_logs WHERE module_key='checkin.product_route'")
        ).scalar_one()
    assert [(str(r[0]), str(r[1]), int(r[2])) for r in stored] == [
        ("global", "", 0),
        ("process", "PROC-001", 1),
    ]
    assert audit_count == 4


def test_feature_config_rejects_invalid_scope(client):
    headers = _admin_headers(client)
    unsupported = client.put(
        "/api/ui/feature-modules/test_report",
        json={"scope_type": "process", "scope_id": "PROC-001", "enabled": False},
        headers=headers,
    )
    assert unsupported.status_code == 400
    missing_process = client.put(
        "/api/ui/feature-modules/checkin.product_route",
        json={"scope_type": "process", "scope_id": "NO-SUCH", "enabled": False},
        headers=headers,
    )
    assert missing_process.status_code == 400
    missing_step = client.put(
        "/api/ui/feature-modules/checkin.product_route",
        json={"scope_type": "step", "scope_id": "NO-SUCH", "enabled": False},
        headers=headers,
    )
    assert missing_step.status_code == 400


def test_test_report_capability_closed_rejects_without_writes(client, seeded_master):
    before = {
        table: _count(table)
        for table in ("test_records", "test_record_details", "flow_workpieces", "flow_product_overview")
    }
    _set_module(client, "test_report", False)
    response = client.post("/api/v1/test-results", json=_upload_payload())
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "403"
    assert "测试报告" in body["message"]
    for table, count in before.items():
        assert _count(table) == count, table


def test_program_manage_capability_gates_writes_and_download(client, seeded_master):
    _set_module(client, "program_manage", False)

    download = client.get("/api/program", params={"device_id": "TEST-01", "product": "P-1001"})
    assert download.status_code == 200
    assert download.json()["success"] is False
    assert download.json()["code"] == "403"

    create = client.post(
        "/api/ui/programs",
        data={"program_code": "PROG-OFF", "program_name": "关闭测试", "enabled": "true"},
    )
    assert create.status_code == 403
    toggle = client.patch(
        "/api/ui/master/programs/enabled",
        json={"record_id": "1", "enabled": False},
    )
    assert toggle.status_code == 403

    # 程序状态兼容接口保持成功，不因程序管理关闭而改变既有行为。
    status = client.post(
        "/api/program/status",
        json={"device_id": "TEST-01", "program_version": "v1", "sha256": SHA_A, "sha256_ok": True},
    )
    assert status.status_code == 200
    assert status.json()["success"] is True


def test_program_download_capability_gates_device_endpoints_but_keeps_management(client, seeded_master):
    created = client.post(
        "/api/ui/programs",
        data={"program_code": "PROG-DL-OFF", "program_name": "下载切换", "enabled": "true"},
    )
    assert created.status_code == 200, created.text
    published = client.post(
        "/api/ui/program-versions",
        data={"program_code": "PROG-DL-OFF", "program_version": "v1", "enabled": "true"},
        files={"file": ("fw.7z", make_7z({"a.txt": b"a"}), "application/x-7z-compressed")},
    )
    assert published.status_code == 200, published.text
    url = published.json()["url"]
    filename = url.rsplit("/", 1)[-1]

    _set_module(client, "program_download", False)
    info = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "program_code": "PROG-DL-OFF"},
    )
    assert info.status_code == 200
    assert info.json()["success"] is False
    assert info.json()["code"] == "403"

    file_response = client.get(f"/programs/{filename}")
    assert file_response.status_code == 403
    assert file_response.json()["success"] is False
    assert file_response.json()["code"] == "403"

    # 程序管理 API 保留，不随 program_download 一起关闭。
    another = client.post(
        "/api/ui/programs",
        data={"program_code": "PROG-DL-STILL", "program_name": "仍可管理", "enabled": "true"},
    )
    assert another.status_code == 200, another.text

def test_report_capability_gates_report_queries_statistics_and_csv(client, seeded_master):
    _set_module(client, "test_report", False)
    before = {
        table: _count(table)
        for table in (
            "test_records", "test_record_details", "flow_workpieces",
            "flow_active_components", "flow_product_overview",
            "flow_product_route_logs", "fixture_testunit_states",
        )
    }
    endpoints = [
        ("/api/ui/product/report-index", {"barcode": "SN-V1-001"}),
        ("/api/ui/product/report-csv/templates", None),
        ("/api/ui/product/report-csv", {"record_id": 1, "template": "x.csv"}),
        ("/api/ui/product/report-details", {"record_id": 1}),
        ("/api/ui/product/report-traycodes", None),
        ("/api/ui/product/report-filter-options", None),
        ("/api/ui/product/report-query", None),
        (
            "/api/ui/dashboard/statistics",
            {
                "monthly_start_year": 2026,
                "monthly_end_year": 2026,
                "daily_start_date": "2026-12-29",
                "daily_end_date": "2026-12-29",
                "hourly_date": "2026-12-29",
            },
        ),
        (
            "/api/ui/dashboard/statistics",
            {"start": "2026-12-29T00:00", "end": "2026-12-29T23:59"},
        ),
        ("/api/ui/dashboard/statistics/options", None),
    ]
    for path, params in endpoints:
        response = client.get(path, params=params)
        assert response.status_code == 403, (path, response.text)
        assert "测试报告功能已关闭" in response.json()["detail"], path
    for table, count in before.items():
        assert _count(table) == count, table


def test_flow_capability_gates_flow_query_endpoints(client, seeded_master):
    _set_module(client, "flow", False)
    endpoints = [
        "/api/ui/product/workpieces",
        "/api/ui/product/workpiece/W1/detail",
        "/api/ui/product/workpiece/W1/history",
        "/api/ui/product/route/P-1001",
        "/api/ui/product/flow-filter-options",
        "/api/ui/product/flow-overview",
        "/api/ui/product/active-products",
    ]
    for path in endpoints:
        response = client.get(path)
        assert response.status_code == 403, (path, response.text)
        assert "工件流转功能已关闭" in response.json()["detail"], path
    flow_details = client.get("/api/ui/product/flow-details", params={"barcode": "W1"})
    assert flow_details.status_code == 403
    assert "工件流转功能已关闭" in flow_details.json()["detail"]
