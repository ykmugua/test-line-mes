"""进站校验拆分、执行顺序、程序字段与旧配置迁移测试。"""

from __future__ import annotations

from sqlalchemy import text

from py_server.domain.feature_modules import resolve_modules
from py_server.repositories.base import with_conn
from py_server.repositories.schema_migration_repo import migrate_checkin_flow_route_settings
from tests.helpers import push_result
from tests.test_workpiece_check_in import _check, _inbound, _snapshot


def _admin_headers(client) -> dict[str, str]:
    login = client.post(
        "/api/ui/users/login",
        json={"username": "admin", "password": "admin"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['token']}"}


def _set_module(
    client,
    key: str,
    enabled: bool,
    *,
    scope_type: str = "global",
    scope_id: str = "",
) -> None:
    response = client.put(
        f"/api/ui/feature-modules/{key}",
        json={"scope_type": scope_type, "scope_id": scope_id, "enabled": enabled},
        headers=_admin_headers(client),
    )
    assert response.status_code == 200, response.text


def _prepare(client) -> None:
    _inbound(client)


def test_normal_check_in_returns_discovered_context(client, checkin_seeded):
    _prepare(client)

    response = _check(client)

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["data"] == {"processcode": "PROC-001", "stepon": "1"}


def test_product_route_off_skips_only_product_and_route_checks(client, checkin_seeded):
    _prepare(client)
    _set_module(client, "checkin.product_route", False)

    missing = _check(client, barcode="NO-SUCH-PRODUCT")
    assert missing.json()["success"] is True
    assert missing.json()["data"] == {"processcode": "", "stepon": ""}

    blocked = _check(client, barcode="NO-SUCH-PRODUCT", devicecode="NO-SUCH-DEVICE")
    assert blocked.json()["success"] is False
    assert "设备 NO-SUCH-DEVICE 未注册" in blocked.json()["message"]


def test_device_station_off_skips_only_device_and_station_checks(client, checkin_seeded):
    _prepare(client)
    _set_module(client, "checkin.device_station", False)

    missing_device = _check(client, devicecode="NO-SUCH-DEVICE")
    assert missing_device.json()["success"] is True

    blocked = _check(client, barcode="NO-SUCH-PRODUCT", devicecode="NO-SUCH-DEVICE")
    assert blocked.json()["success"] is False
    assert "产品不存在" in blocked.json()["message"]


def test_fixture_off_skips_only_fixture_checks(client, checkin_seeded):
    _prepare(client)
    disabled = client.patch(
        "/api/ui/master/fixtures/enabled",
        json={"record_id": "F1002", "enabled": False},
    )
    assert disabled.status_code == 200, disabled.text
    _set_module(client, "checkin.fixture", False)

    missing_device = _check(client)
    assert missing_device.json()["success"] is True

    blocked = _check(client, devicecode="NO-SUCH-DEVICE")
    assert blocked.json()["success"] is False
    assert "设备 NO-SUCH-DEVICE 未注册" in blocked.json()["message"]


def test_tray_off_skips_only_tray_checks(client, checkin_seeded):
    _prepare(client)
    _set_module(client, "checkin.tray", False)

    wrong_tray = _check(client, traycode="T02002")
    assert wrong_tray.json()["success"] is True

    blocked = _check(client, devicecode="NO-SUCH-DEVICE", traycode="T02002")
    assert blocked.json()["success"] is False
    assert "设备 NO-SUCH-DEVICE 未注册" in blocked.json()["message"]


def test_interlock_off_skips_only_interlock_checks(client, checkin_seeded):
    _prepare(client)
    with with_conn() as conn:
        conn.execute(
            text(
                "UPDATE flow_workpieces SET lock_reason='test fail', "
                "workpiece_status='FAIL', is_locked=1 WHERE barcode='CHECK-001'"
            )
        )
    _set_module(client, "checkin.interlock", False)

    locked = _check(client)
    assert locked.json()["success"] is True

    blocked = _check(client, devicecode="NO-SUCH-DEVICE")
    assert blocked.json()["success"] is False
    assert "设备 NO-SUCH-DEVICE 未注册" in blocked.json()["message"]


def test_product_route_precedes_interlock_fail_fast(client, checkin_seeded):
    _prepare(client)
    with with_conn() as conn:
        conn.execute(
            text(
                "UPDATE flow_product_overview SET process_code='NO-SUCH-PROCESS' "
                "WHERE workpiece_id=(SELECT id FROM flow_workpieces WHERE barcode='CHECK-001')"
            )
        )
        conn.execute(
            text(
                "UPDATE flow_workpieces SET lock_reason='test fail', "
                "workpiece_status='FAIL', is_locked=1 WHERE barcode='CHECK-001'"
            )
        )

    product_error = _check(client)
    assert product_error.json()["success"] is False
    assert "不可用或未启用" in product_error.json()["message"]

    _set_module(client, "checkin.product_route", False)
    interlock_error = _check(client)
    assert interlock_error.json()["success"] is False
    assert "锁定状态" in interlock_error.json()["message"]


def test_fixture_usage_limit_does_not_depend_on_flow(client, checkin_seeded):
    _prepare(client)
    limited = client.patch(
        "/api/ui/fixtures/F1002/testunits/0/usage-limit",
        json={"max_usage_count": 1},
    )
    assert limited.status_code == 200, limited.text
    push_result(
        client,
        "CHECK-001",
        "TEST-01",
        product="P-1001",
        result="PASS",
        tested_at="2026/12/29 10:00:00.000",
        fixturecode="F1002",
        fixtureunit="0",
        stationunit="0",
    )
    push_result(
        client,
        "CHECK-001",
        "TEST-01",
        product="P-1001",
        result="PASS",
        tested_at="2026/12/29 10:00:01.000",
        fixturecode="F1002",
        fixtureunit="0",
        stationunit="0",
    )
    _set_module(client, "flow", False)

    response = _check(client, devicecode="NO-SUCH-DEVICE", fixturecode="F1002", fixtureunit="0")
    assert response.json()["success"] is False
    assert "已达到使用次数上限" in response.json()["message"]


def test_checkin_program_module_defaults_and_unregistered_failure(client, checkin_seeded):
    _prepare(client)
    defaults = resolve_modules({})
    assert defaults["checkin.program.registered"].effective is True
    assert defaults["checkin.program.enabled"].effective is False
    assert defaults["checkin.program.binding_match"].effective is False

    unregistered = _check(
        client,
        programcode="NO-SUCH-PROGRAM",
        programversion="v1",
        programplanname="/",
    )
    assert unregistered.json()["success"] is False
    assert "programcode 未注册" in unregistered.json()["message"]

    _set_module(client, "checkin.program.registered", False)
    bypassed = _check(
        client,
        programcode="NO-SUCH-PROGRAM",
        programversion="v1",
        programplanname="/",
    )
    assert bypassed.json()["success"] is True


def test_checkin_program_enabled_rejects_disabled_program_and_version(client, checkin_seeded):
    _prepare(client)
    # 程序停用会使绑定不再构成“可用工艺”，因此关闭产品路线校验以隔离本模块。
    _set_module(client, "checkin.product_route", False)
    _set_module(client, "checkin.program.enabled", True)
    fields = {
        "programcode": "1",
        "programversion": "v1.2.0",
        "programplanname": "MAIN-PLAN",
    }

    with with_conn() as conn:
        conn.execute(text("UPDATE programs SET enabled=0 WHERE program_code='1'"))
    disabled_program = _check(client, **fields)
    assert disabled_program.json()["success"] is False
    assert "programcode 未启用" in disabled_program.json()["message"]

    with with_conn() as conn:
        conn.execute(text("UPDATE programs SET enabled=1 WHERE program_code='1'"))
        conn.execute(
            text(
                "UPDATE program_versions SET enabled=0 "
                "WHERE program_version='v1.2.0' AND program_id=(SELECT id FROM programs WHERE program_code='1')"
            )
        )
    disabled_version = _check(client, **fields)
    assert disabled_version.json()["success"] is False
    assert "programversion 未启用" in disabled_version.json()["message"]

    with with_conn() as conn:
        conn.execute(
            text(
                "UPDATE program_versions SET enabled=1 "
                "WHERE program_version='v1.2.0' AND program_id=(SELECT id FROM programs WHERE program_code='1')"
            )
        )
        conn.execute(
            text(
                "UPDATE program_plans SET deleted=1 WHERE program_plan_name='MAIN-PLAN' "
                "AND program_version_id=("
                "SELECT pv.id FROM program_versions pv JOIN programs p ON p.id=pv.program_id "
                "WHERE p.program_code='1' AND pv.program_version='v1.2.0')"
            )
        )
    _set_module(client, "checkin.program.registered", False)
    deleted_plan = _check(client, **fields)
    assert deleted_plan.json()["success"] is False
    assert "programplanname 已删除" in deleted_plan.json()["message"]


def test_checkin_program_binding_match_mismatch_missing_and_success(client, checkin_seeded):
    _prepare(client)
    _set_module(client, "checkin.program.binding_match", True)

    matched = _check(
        client,
        programcode="1",
        programversion="v1.2.0",
        programplanname="MAIN-PLAN",
    )
    assert matched.json()["success"] is True

    mismatch = _check(
        client,
        programcode="2",
        programversion="v2.0.1",
        programplanname="FUNC-PLAN",
    )
    assert mismatch.json()["success"] is False
    assert "绑定不匹配" in mismatch.json()["message"]

    with with_conn() as conn:
        conn.execute(
            text(
                "UPDATE process_step_program_bindings SET deleted=1 "
                "WHERE component_id=(SELECT id FROM components WHERE component_code='P-1001')"
            )
        )
    _set_module(client, "checkin.product_route", False)
    missing_binding = _check(
        client,
        programcode="1",
        programversion="v1.2.0",
        programplanname="MAIN-PLAN",
    )
    assert missing_binding.json()["success"] is False
    assert "未找到组件" in missing_binding.json()["message"]


def test_checkin_program_slash_skips_registered_enabled_but_not_binding_match(client, checkin_seeded):
    _prepare(client)
    _set_module(client, "checkin.program.registered", False)
    _set_module(client, "checkin.program.enabled", True)
    _set_module(client, "checkin.program.binding_match", True)

    response = _check(client, programcode="/", programversion="/", programplanname="/")
    assert response.json()["success"] is False
    assert "绑定不匹配" in response.json()["message"]

    # 未传、空串与 null 均按 / 处理，不触发注册/启用校验。
    _set_module(client, "checkin.program.binding_match", False)
    for fields in (
        {},
        {"programcode": "", "programversion": "", "programplanname": ""},
        {"programcode": None, "programversion": None, "programplanname": None},
    ):
        passed = _check(client, **fields)
        assert passed.json()["success"] is True

    wrong_type = _check(client, programcode=123)
    assert wrong_type.status_code == 422


def test_legacy_checkin_flow_route_settings_migrate_idempotently(client, isolated):
    with with_conn() as conn:
        conn.execute(
            text(
                "INSERT INTO feature_module_settings "
                "(module_key, scope_type, scope_id, enabled, updated_at, updated_by) VALUES "
                "('checkin.flow_route', 'global', '', 0, '2026/12/29 01:02:03.004', 'legacy-admin')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO feature_module_settings "
                "(module_key, scope_type, scope_id, enabled, updated_at, updated_by) VALUES "
                "('checkin.flow_route', 'process', 'PROC-001', 1, '2026/12/29 02:03:04.005', 'legacy-proc')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO feature_module_settings "
                "(module_key, scope_type, scope_id, enabled, updated_at, updated_by) VALUES "
                "('checkin.fixture', 'global', '', 1, '2026/12/29 03:04:05.006', 'kept-admin')"
            )
        )

    inserted = migrate_checkin_flow_route_settings()
    assert inserted == 9

    second = migrate_checkin_flow_route_settings()
    assert second == 0

    with with_conn() as conn:
        rows = conn.execute(
            text(
                "SELECT module_key, scope_type, scope_id, enabled, updated_at, updated_by "
                "FROM feature_module_settings WHERE module_key LIKE 'checkin.%' "
                "AND module_key != 'checkin.flow_route'"
            )
        ).fetchall()
    by_key = {
        (str(row["module_key"]), str(row["scope_type"]), str(row["scope_id"])): row
        for row in rows
    }
    targets = (
        "checkin.product_route",
        "checkin.device_station",
        "checkin.fixture",
        "checkin.tray",
        "checkin.interlock",
    )
    for key in targets:
        global_row = by_key[(key, "global", "")]
        process_row = by_key[(key, "process", "PROC-001")]
        assert int(process_row["enabled"]) == 1
        assert process_row["updated_at"] == "2026/12/29 02:03:04.005"
        assert process_row["updated_by"] == "legacy-proc"
        if key == "checkin.fixture":
            assert int(global_row["enabled"]) == 1
            assert global_row["updated_at"] == "2026/12/29 03:04:05.006"
            assert global_row["updated_by"] == "kept-admin"
        else:
            assert int(global_row["enabled"]) == 0
            assert global_row["updated_at"] == "2026/12/29 01:02:03.004"
            assert global_row["updated_by"] == "legacy-admin"
