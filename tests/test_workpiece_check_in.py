"""产品进站校验接口验收测试。"""

from __future__ import annotations

from sqlalchemy import text

from py_server import db, engine as eg, seed
from py_server.repositories import active_product_repo, product_flow_store
from py_server.repositories.base import with_conn, with_conn
from tests.helpers import push_result


def _seed_resources(client):
    """写入进站校验所需主数据。"""
    seed.seed(reset=True, with_demo=False)
    with with_conn() as conn:
        from py_server.repositories import master_data_repo, process_resource_repo

        devices = master_data_repo.list_devices(conn)
        for device in devices:
            if device["device_id"] == "TEST-01":
                device["device_model"] = "DM-T01"
        master_data_repo.replace_devices(conn, devices)
        fixtures = [
            {
                "fixture_code": "F1002",
                "fixture_name": "治具 F1002",
                "fixture_number": "N1002",
                "fixture_model": "NB-T01",
                "unit_count": 2,
                "enabled": 1,
                "remark": "",
            },
            {
                "fixture_code": "F9999",
                "fixture_name": "治具 F9999",
                "fixture_number": "N9999",
                "fixture_model": "NB-OTHER",
                "unit_count": 1,
                "enabled": 1,
                "remark": "",
            },
        ]
        master_data_repo.replace_fixtures(conn, fixtures)
        fixtures_rows = process_resource_repo.list_process_step_station_fixtures(conn)
        kept = [
            row for row in fixtures_rows
            if not (
                row["process_code"] == "PROC-001"
                and str(row["step_no"]) == "1"
                and row["device_model"] == "DM-T01"
            )
        ]
        kept.extend([
            {
                "process_code": "PROC-001",
                "step_no": "1",
                "device_model": "DM-T01",
                "station_no": 0,
                "fixture_model": "NB-T01",
            },
            {
                "process_code": "PROC-001",
                "step_no": "1",
                "device_model": "DM-T01",
                "station_no": 1,
                "fixture_model": "NB-OTHER",
            },
        ])
        process_resource_repo.replace_process_step_station_fixtures(conn, kept)


def _inbound(client, barcode="CHECK-001", traycode="T02001"):
    """创建一条在制产品作为校验对象。"""
    response = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "process_code": "PROC-001",
            "step_no": "1",
            "traycode": traycode,
            "barcodes": [barcode],
            "tray_slots": ["0"],
            "operator": "op",
        },
    )
    assert response.status_code == 200, response.text


def _check(client, **overrides):
    """调用进站校验接口。"""
    payload = {
        "barcode": "CHECK-001",
        "devicecode": "TEST-01",
        "stationunit": "0",
        "fixturecode": "F1002",
        "fixtureunit": "0",
        "traycode": "T02001",
    }
    payload.update(overrides)
    return client.post("/api/workpiece/check-in", json=payload)


def _snapshot():
    """读取在制产品和流转历史快照，验证只读性。"""
    active = active_product_repo.list_active()
    flow = product_flow_store.list_overview()
    return active, flow


def test_check_in_success_and_readonly(client, isolated):
    _seed_resources(client)
    _inbound(client)
    before = _snapshot()
    response = _check(client)
    after = _snapshot()
    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "产品允许进站",
        "data": {"processcode": "PROC-001", "stepon": "1"},
    }
    assert before == after


def test_check_in_rejects_missing_product(client, isolated):
    _seed_resources(client)
    response = _check(client, barcode="NO-SUCH-WP")
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "产品不存在" in response.json()["message"]


def test_check_in_rejects_locked_product(client, isolated):
    _seed_resources(client)
    _inbound(client)
    with with_conn() as conn:
        conn.execute(
            text("UPDATE flow_workpieces SET lock_reason='test fail', workpiece_status='FAIL', is_locked=1 WHERE barcode='CHECK-001'")
        )
    response = _check(client)
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "锁定状态" in response.json()["message"]


def test_check_in_rejects_failed_result(client, isolated):
    _seed_resources(client)
    _inbound(client)
    with with_conn() as conn:
        conn.execute(text("UPDATE flow_workpieces SET workpiece_status='FAIL' WHERE barcode='CHECK-001'"))
    response = _check(client)
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "FAIL" in response.json()["message"]


def test_check_in_rejects_wrong_step(client, isolated):
    _seed_resources(client)
    _inbound(client)
    response = _check(client, devicecode="NO-SUCH-STATION")
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "未注册" in response.json()["message"]


def test_check_in_rejects_wrong_fixture_model(client, isolated):
    _seed_resources(client)
    _inbound(client)
    response = _check(client, fixturecode="F9999")
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "治具" in response.json()["message"]


def test_check_in_validates_station_unit_and_fixture_assignment(client, isolated):
    _seed_resources(client)
    _inbound(client)
    second_ok = _check(client, stationunit="1", fixturecode="F9999")
    assert second_ok.status_code == 200
    assert second_ok.json()["success"] is True
    wrong_station_fixture = _check(client, stationunit="1", fixturecode="F1002")
    assert wrong_station_fixture.status_code == 200
    assert wrong_station_fixture.json()["success"] is False
    assert "设备工位要求" in wrong_station_fixture.json()["message"]
    out_of_range = _check(client, stationunit="2", fixturecode="F1002")
    assert out_of_range.status_code == 200
    assert out_of_range.json()["success"] is False
    assert "工位数" in out_of_range.json()["message"]


def test_check_in_rejects_wrong_tray_model(client, isolated):
    _seed_resources(client)
    _inbound(client)
    response = _check(client, traycode="T02003")
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "载具" in response.json()["message"]


def test_check_in_rejects_tray_not_bound_to_barcode(client, isolated):
    _seed_resources(client)
    _inbound(client, barcode="CHECK-BOUND", traycode="T02001")
    response = _check(client, barcode="CHECK-BOUND", traycode="T02002")
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "当前绑定载具" in response.json()["message"]


def test_check_in_rejects_missing_resource(client, isolated):
    _seed_resources(client)
    _inbound(client)
    with with_conn() as conn:
        conn.execute(text("DELETE FROM process_step_program_bindings"))
    response = _check(client)
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "工序配置不存在" in response.json()["message"] or "不可用" in response.json()["message"]


def test_check_in_rejects_missing_required_field(client, isolated):
    _seed_resources(client)
    response = client.post(
        "/api/workpiece/check-in",
        json={
            "barcode": "",
            "devicecode": "TEST-01",
            "stationunit": "0",
            "fixturecode": "F1002",
            "fixtureunit": "0",
            "traycode": "T02001",
        },
    )
    assert response.status_code == 422
def test_check_in_requires_valid_fixtureunit(client, isolated):
    _seed_resources(client)
    _inbound(client)

    missing_unit = client.post(
        "/api/workpiece/check-in",
        json={
            "barcode": "CHECK-001",
            "devicecode": "TEST-01",
            "stationunit": "0",
            "fixturecode": "F1002",
            "traycode": "T02001",
        },
    )
    assert missing_unit.status_code == 422

    empty_unit = _check(client, fixtureunit="/")
    assert empty_unit.status_code == 200
    assert empty_unit.json()["success"] is False
    assert "fixtureunit 不能为 /" in empty_unit.json()["message"]

    invalid_unit = _check(client, fixtureunit="bad")
    assert invalid_unit.status_code == 200
    assert invalid_unit.json()["success"] is False
    assert "不合法" in invalid_unit.json()["message"]

    out_of_range = _check(client, fixtureunit="2")
    assert out_of_range.status_code == 200
    assert out_of_range.json()["success"] is False
    assert "超出当前治具 F1002 的单元数 2" in out_of_range.json()["message"]


def test_check_in_rejects_disabled_device_and_station(client, isolated):
    _seed_resources(client)
    _inbound(client)

    disabled_device = client.patch(
        "/api/ui/master/devices/enabled",
        json={"record_id": "TEST-01", "enabled": False},
    )
    assert disabled_device.status_code == 200, disabled_device.text
    response = _check(client)
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "设备 TEST-01 已禁用" in response.json()["message"]

    enabled_device = client.patch(
        "/api/ui/master/devices/enabled",
        json={"record_id": "TEST-01", "enabled": True},
    )
    assert enabled_device.status_code == 200, enabled_device.text

    disabled_station = client.patch(
        "/api/ui/stations/TEST-01/0/enabled",
        json={"enabled": False},
    )
    assert disabled_station.status_code == 200, disabled_station.text
    response = _check(client)
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "工位 1 已禁用" in response.json()["message"]

    enabled_station = client.patch(
        "/api/ui/stations/TEST-01/0/enabled",
        json={"enabled": True},
    )
    assert enabled_station.status_code == 200, enabled_station.text
    assert _check(client).json()["success"] is True


def test_check_in_rejects_disabled_fixture_and_testunit(client, isolated):
    _seed_resources(client)
    _inbound(client)

    disabled_fixture = client.patch(
        "/api/ui/master/fixtures/enabled",
        json={"record_id": "F1002", "enabled": False},
    )
    assert disabled_fixture.status_code == 200, disabled_fixture.text
    response = _check(client)
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "治具 F1002 已禁用" in response.json()["message"]

    enabled_fixture = client.patch(
        "/api/ui/master/fixtures/enabled",
        json={"record_id": "F1002", "enabled": True},
    )
    assert enabled_fixture.status_code == 200, enabled_fixture.text

    disabled_unit = client.patch(
        "/api/ui/fixtures/F1002/testunits/1/enabled",
        json={"enabled": False},
    )
    assert disabled_unit.status_code == 200, disabled_unit.text
    response = _check(client, fixtureunit="1")
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "测试单元 2 已禁用" in response.json()["message"]
    assert _check(client, fixtureunit="0").json()["success"] is True

    enabled_unit = client.patch(
        "/api/ui/fixtures/F1002/testunits/1/enabled",
        json={"enabled": True},
    )
    assert enabled_unit.status_code == 200, enabled_unit.text
    assert _check(client, fixtureunit="1").json()["success"] is True

def test_check_in_blocks_over_usage_limit_and_reset_unblocks(client, isolated):
    _seed_resources(client)
    _inbound(client)
    limited = client.patch(
        "/api/ui/fixtures/F1002/testunits/0/usage-limit",
        json={"max_usage_count": 1},
    )
    assert limited.status_code == 200, limited.text
    assert limited.json()["max_usage_count"] == 1

    push_result(
        client,
        "CHECK-001",
        "TEST-01",
        product="P-1001",
        result="PASS",
        tested_at="2025/4/22 13:55:35.123",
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
        tested_at="2025/4/22 13:55:36.123",
        fixturecode="F1002",
        fixtureunit="0",
        stationunit="0",
    )

    master = client.get("/api/ui/master").json()
    fixture = next(item for item in master["fixtures"] if item["fixture_code"] == "F1002")
    unit = next(item for item in fixture["testunit_states"] if item["fixture_unit_no"] == 0)
    assert unit["usage_count"] == 2
    assert unit["max_usage_count"] == 1
    assert unit["usage_limit_reached"] is True
    assert unit["enabled"] is True

    response = _check(client)
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "已达到使用次数上限（2/1）" in response.json()["message"]

    started = client.post(
        "/api/device/test-start",
        json={
            "device_id": "TEST-01",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "CHECK-001",
        },
    )
    assert started.status_code == 200, started.text
    ended = client.post(
        "/api/device/test-end",
        json={
            "device_id": "TEST-01",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "CHECK-001",
            "result": 1,
        },
    )
    assert ended.status_code == 200, ended.text

    reset = client.post("/api/ui/fixtures/F1002/testunits/0/usage/reset")
    assert reset.status_code == 200, reset.text
    assert reset.json()["usage_count"] == 0
    assert reset.json()["usage_limit_reached"] is False
    assert _check(client).json()["success"] is True
