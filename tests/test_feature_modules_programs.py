"""程序下载解析与报告程序校验模块测试。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import text

from py_server.repositories import process_resource_repo
from py_server.repositories.base import with_conn, with_read_conn
from tests.helpers import make_7z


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


def _module(client, key: str, *, process_code: str = "", step_no: str = "") -> dict:
    response = client.get(
        "/api/ui/feature-modules",
        params={"process_code": process_code, "step_no": step_no},
    ).json()
    return next(item for item in response["modules"] if item["key"] == key)


def _publish_program(client, *, code: str, name: str, version: str, plan_name: str = "PLAN-A", enabled: bool = True) -> dict:
    master = client.get("/api/ui/master").json()
    if not any(str(item.get("program_code")) == code for item in master.get("programs", [])):
        created = client.post(
            "/api/ui/programs",
            data={"program_code": code, "program_name": name, "enabled": "true", "remark": ""},
        )
        assert created.status_code == 200, created.text
    archive = make_7z({"payload.txt": b"payload"})
    published = client.post(
        "/api/ui/program-versions",
        data={
            "program_code": code,
            "program_version": version,
            "version_description": "feature test",
            "enabled": "true" if enabled else "false",
        },
        files={"file": ("fw.7z", archive, "application/x-7z-compressed")},
    )
    assert published.status_code == 200, published.text
    master = client.get("/api/ui/master").json()
    version_row = next(
        item for item in master["program_versions"]
        if str(item.get("program_code")) == code and str(item.get("program_version")) == version
    )
    if plan_name:
        added = client.post(
            f"/api/ui/program-versions/{version_row['id']}/plans",
            json={"program_plan_name": plan_name},
        )
        assert added.status_code == 200, added.text
    master = client.get("/api/ui/master").json()
    plan_row = next(
        (
            item for item in master.get("program_plans", [])
            if int(item.get("program_version_id") or 0) == int(version_row["id"])
            and str(item.get("program_plan_name")) == plan_name
        ),
        None,
    )
    return {"version": version_row, "plan": plan_row, "published": published.json(), "archive": archive}


def _upload_payload(*, barcode: str, program_code: str = "1", program_version: str = "v1.2.0", program_plan_name: str = "MAIN-PLAN") -> dict:
    now = datetime.now()
    fixed_time = now.strftime("%Y/%m/%d %H:%M:%S.") + f"{now.microsecond // 1000:03d}"
    return {
        "barcode": barcode,
        "componentcode": "P-1001",
        "devicecode": "TEST-01",
        "stationunit": "0",
        "fixturecode": "F-NBA-1",
        "fixtureunit": "0",
        "programcode": program_code,
        "programversion": program_version,
        "programplanname": program_plan_name,
        "testexecutetime": fixed_time,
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


def test_program_response_fields_and_default_behavior(client, seeded_master):
    response = client.get("/api/program", params={"device_id": "TEST-01"})
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    data = body["data"]
    assert "program_code" in data
    assert "program_plan_name" in data
    assert "server_time" in data
    assert "last_pull_at" not in data
    assert data["program_version"]

    accepted = client.get(
        "/api/program",
        params={
            "device_id": "TEST-01",
            "component_code": "P-1001",
            "process_code": "PROC-001",
            "step_no": "1",
            "barcode": "ANY",
            "program_code": "1",
            "program_version": "v1.2.0",
            "program_plan_name": "MAIN-PLAN",
        },
    )
    assert accepted.status_code == 200


def test_download_resolver_explicit_binding_unique_and_errors(client, seeded_master):
    _set_module(client, "program.download.resolve_by_binding", True)

    exact = client.get(
        "/api/program",
        params={
            "device_id": "TEST-01",
            "program_code": "1",
            "program_version": "v1.2.0",
            "program_plan_name": "MAIN-PLAN",
        },
    ).json()
    assert exact["success"] is True
    assert exact["data"]["program_code"] == "1"
    assert exact["data"]["program_plan_name"] == "MAIN-PLAN"

    explicit_single = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "program_code": "1"},
    ).json()
    assert explicit_single["success"] is True
    assert explicit_single["data"]["program_version"] == "v1.2.0"

    _publish_program(
        client, code="1", name="TEST_MAIN", version="v1.3.0", plan_name="PLAN-NEW", enabled=True
    )
    explicit_ambiguous = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "program_code": "1"},
    ).json()
    assert explicit_ambiguous["success"] is False
    assert explicit_ambiguous["code"] == "400"
    assert "多个" in explicit_ambiguous["message"]

    binding = client.get(
        "/api/program",
        params={
            "device_id": "TEST-01",
            "component_code": "P-1001",
            "process_code": "PROC-001",
            "step_no": "1",
        },
    ).json()
    assert binding["success"] is True
    assert binding["data"]["program_code"] == "1"
    assert binding["data"]["program_plan_name"] == "MAIN-PLAN"

    unique = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "component_code": "P-1001"},
    ).json()
    assert unique["success"] is True
    assert unique["data"]["program_version"] == "v1.2.0"

    no_match = client.get(
        "/api/program",
        params={
            "device_id": "TEST-01",
            "component_code": "P-1001",
            "process_code": "PROC-002",
            "step_no": "1",
        },
    ).json()
    assert no_match["success"] is False
    assert no_match["code"] == "400"
    assert "未找到" in no_match["message"]

    # 再增加一条同设备型号/组件绑定，唯一绑定解析必须报多匹配而不是静默选最新版本。
    rows = process_resource_repo.list_process_step_program_bindings()
    rows.append({
        "process_code": "PROC-002",
        "step_no": "1",
        "device_model": "DM-T01",
        "component_code": "P-1001",
        "program_code": "1",
        "program_version": "v1.2.0",
        "program_plan_name": "MAIN-PLAN",
    })
    with with_conn() as conn:
        process_resource_repo.replace_process_step_program_bindings(conn, rows)
    ambiguous = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "component_code": "P-1001"},
    ).json()
    assert ambiguous["success"] is False
    assert ambiguous["code"] == "400"
    assert "多个" in ambiguous["message"]


def test_download_resolver_barcode_flow_and_flow_off(client, seeded_master):
    _set_module(client, "program.download.resolve_by_binding", True)
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "process_code": "PROC-001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": ["FM-PROG-BARCODE"],
            "tray_slots": ["0"],
            "operator": "op",
        },
    )
    assert inbound.status_code == 200, inbound.text
    by_barcode = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "barcode": "FM-PROG-BARCODE"},
    ).json()
    assert by_barcode["success"] is True
    assert by_barcode["data"]["program_code"] == "1"

    _set_module(client, "flow", False)
    blocked_barcode = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "barcode": "FM-PROG-BARCODE"},
    ).json()
    assert blocked_barcode["success"] is False
    assert blocked_barcode["code"] == "400"
    assert "工件流转" in blocked_barcode["message"]

    exact_while_flow_off = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "program_code": "1", "program_version": "v1.2.0", "program_plan_name": "MAIN-PLAN"},
    ).json()
    assert exact_while_flow_off["success"] is True


def test_enabled_only_controls_query_and_file_endpoint_rejects_disabled_version(client, seeded_master):
    published = _publish_program(
        client, code="PROG-DISABLED", name="禁用版本程序", version="v1", plan_name="PLAN-OFF", enabled=False
    )
    version = published["version"]
    plan = published["plan"]
    filename = published["published"]["url"].rsplit("/", 1)[-1]

    default_query = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "product": "禁用版本程序"},
    ).json()
    assert default_query["success"] is True
    assert default_query["data"]["program_version"] == ""

    _set_module(client, "program.download.enabled_only", False)
    disabled_query = client.get(
        "/api/program",
        params={"device_id": "TEST-01", "product": "禁用版本程序"},
    ).json()
    assert disabled_query["success"] is True
    assert disabled_query["data"]["program_code"] == "PROG-DISABLED"
    assert disabled_query["data"]["program_version"] == "v1"

    # 文件下载始终只服务未删除且启用版本，关闭 enabled_only 也不能下载停用版本。
    file_response = client.get(f"/programs/{filename}")
    assert file_response.status_code == 404

    # 启用后文件可下载；随后软删除版本也必须拒绝。
    _set_module(client, "program.download.enabled_only", True)
    enabled = client.patch(
        f"/api/ui/program-versions/{version['id']}",
        json={"version_description": "启用", "enabled": True},
    )
    assert enabled.status_code == 200, enabled.text
    ok = client.get(f"/programs/{filename}")
    assert ok.status_code == 200
    assert ok.content == published["archive"]
    deleted = client.delete(f"/api/ui/program-version/{version['id']}")
    assert deleted.status_code == 200, deleted.text
    deleted_file = client.get(f"/programs/{filename}")
    assert deleted_file.status_code == 404


def test_report_program_enabled_and_registered_modules(client, seeded_master):
    disabled = _publish_program(
        client, code="PROG-REPORT-OFF", name="报告停用版本", version="v1", plan_name="PLAN-OFF", enabled=False
    )
    _set_module(client, "program.report.enabled", True)

    blocked = client.post(
        "/api/v1/test-results",
        json=_upload_payload(
            barcode="FM-REPORT-DISABLED",
            program_code="PROG-REPORT-OFF",
            program_version="v1",
            program_plan_name="PLAN-OFF",
        ),
    ).json()
    assert blocked["success"] is False
    assert blocked["code"] == "400"
    assert "未启用" in blocked["message"]
    with with_read_conn() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM test_records WHERE barcode='FM-REPORT-DISABLED'")).scalar_one() == 0

    enabled = client.patch(
        f"/api/ui/program-versions/{disabled['version']['id']}",
        json={"enabled": True},
    )
    assert enabled.status_code == 200, enabled.text
    passed = client.post(
        "/api/v1/test-results",
        json=_upload_payload(
            barcode="FM-REPORT-ENABLED",
            program_code="PROG-REPORT-OFF",
            program_version="v1",
            program_plan_name="PLAN-OFF",
        ),
    ).json()
    assert passed["success"] is True

    _set_module(client, "program.report.enabled", False)
    _set_module(client, "program.report.registered", False)
    unknown = client.post(
        "/api/v1/test-results",
        json=_upload_payload(
            barcode="FM-REPORT-UNKNOWN",
            program_code="UNKNOWN-PROGRAM",
            program_version="v9",
            program_plan_name="UNKNOWN-PLAN",
        ),
    ).json()
    assert unknown["success"] is True
    with with_read_conn() as conn:
        row = conn.execute(
            text("SELECT program_code, program_id FROM test_records WHERE barcode='FM-REPORT-UNKNOWN'")
        ).fetchone()
    assert row["program_code"] == "UNKNOWN-PROGRAM"
    assert row["program_id"] is None


def test_report_program_binding_match_module_and_flow_dependency(client, seeded_master):
    # 默认关闭：程序字段与当前绑定不一致仍可入库。
    default_ok = client.post(
        "/api/v1/test-results",
        json=_upload_payload(
            barcode="FM-BIND-DEFAULT",
            program_code="2",
            program_version="v2.0.1",
            program_plan_name="FUNC-PLAN",
        ),
    ).json()
    assert default_ok["success"] is True

    _set_module(client, "program.report.binding_match", True)
    matched = client.post(
        "/api/v1/test-results",
        json=_upload_payload(
            barcode="FM-BIND-MATCH",
            program_code="1",
            program_version="v1.2.0",
            program_plan_name="MAIN-PLAN",
        ),
    ).json()
    assert matched["success"] is True

    mismatch = client.post(
        "/api/v1/test-results",
        json=_upload_payload(
            barcode="FM-BIND-MISMATCH",
            program_code="2",
            program_version="v2.0.1",
            program_plan_name="FUNC-PLAN",
        ),
    ).json()
    assert mismatch["success"] is False
    assert mismatch["code"] == "400"
    assert "绑定" in mismatch["message"]
    with with_read_conn() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM test_records WHERE barcode='FM-BIND-MISMATCH'")).scalar_one() == 0

    _set_module(client, "flow", False)
    assert _module(client, "program.report.binding_match")["effective"] is False
    flow_off = client.post(
        "/api/v1/test-results",
        json=_upload_payload(
            barcode="FM-BIND-FLOW-OFF",
            program_code="2",
            program_version="v2.0.1",
            program_plan_name="FUNC-PLAN",
        ),
    ).json()
    assert flow_off["success"] is True
