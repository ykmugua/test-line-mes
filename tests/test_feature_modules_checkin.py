"""进站业务校验模块的独立、依赖、放行与返回上下文测试。"""

from __future__ import annotations

from tests.helpers import push_result
from tests.test_workpiece_check_in import _check, _inbound, _seed_resources, _snapshot

_CHECKIN_MODULES = (
    "checkin.product_route",
    "checkin.device_station",
    "checkin.fixture",
    "checkin.tray",
    "checkin.interlock",
    "checkin.fixture_usage_limit",
    "checkin.program.registered",
    "checkin.program.enabled",
    "checkin.program.binding_match",
)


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


def _reach_fixture_usage_limit(client) -> None:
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


def test_flow_off_keeps_fixture_usage_limit_active(client, isolated):
    _seed_resources(client)
    _inbound(client)
    _reach_fixture_usage_limit(client)
    _set_module(client, "flow", False)

    # 五个流程相关校验被依赖强制关闭；使用上限独立生效。
    response = _check(client, devicecode="NO-SUCH-DEVICE", fixturecode="F1002", fixtureunit="0")
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "已达到使用次数上限" in response.json()["message"]

    _set_module(client, "checkin.fixture_usage_limit", False)
    passed = _check(client, devicecode="NO-SUCH-DEVICE", fixturecode="F1002", fixtureunit="0")
    assert passed.status_code == 200
    assert passed.json()["success"] is True
    assert passed.json()["data"] == {"processcode": "PROC-001", "stepon": "1"}


def test_fixture_limit_off_keeps_flow_checks_active(client, isolated):
    _seed_resources(client)
    _inbound(client)
    _reach_fixture_usage_limit(client)
    _set_module(client, "checkin.fixture_usage_limit", False)

    over_limit = _check(client)
    assert over_limit.json()["success"] is True

    bad_device = _check(client, devicecode="NO-SUCH-DEVICE")
    assert bad_device.json()["success"] is False
    assert "设备 NO-SUCH-DEVICE 未注册" in bad_device.json()["message"]


def test_flow_and_test_report_dependencies_force_checkin_modules_off(client, isolated):
    _seed_resources(client)
    _inbound(client)
    _reach_fixture_usage_limit(client)

    _set_module(client, "flow", False)
    flow_off_limited = _check(client, devicecode="NO-SUCH-DEVICE", fixturecode="F1002", fixtureunit="0")
    assert flow_off_limited.json()["success"] is False
    assert "已达到使用次数上限" in flow_off_limited.json()["message"]

    catalog = client.get("/api/ui/feature-modules").json()["modules"]
    by_key = {item["key"]: item for item in catalog}
    for key in (
        "checkin.product_route",
        "checkin.device_station",
        "checkin.fixture",
        "checkin.tray",
        "checkin.interlock",
    ):
        assert by_key[key]["effective"] is False
        assert "flow" in by_key[key]["blocked_by"]

    # test_report 关闭 -> fixture_usage.track 强制关闭 -> checkin.fixture_usage_limit 强制关闭；
    # 其余流程校验已被 flow 依赖关闭，最终只剩格式校验。
    _set_module(client, "test_report", False)
    before = _snapshot()
    passed = _check(
        client,
        barcode="NO-SUCH-PRODUCT",
        devicecode="NO-SUCH-DEVICE",
        fixturecode="F1002",
        fixtureunit="0",
        traycode="T02001",
    )
    after = _snapshot()
    assert passed.status_code == 200
    assert passed.json()["success"] is True
    assert passed.json()["data"] == {"processcode": "", "stepon": ""}
    assert before == after


def test_all_checkin_business_rules_off_still_rejects_format_errors(client, isolated):
    _seed_resources(client)
    _inbound(client)
    for key in _CHECKIN_MODULES:
        _set_module(client, key, False)
    before = _snapshot()

    passed = _check(client, barcode="NO-SUCH-PRODUCT", devicecode="NO-SUCH-DEVICE", fixturecode="/", fixtureunit="/")
    assert passed.json()["success"] is True
    assert passed.json()["data"] == {"processcode": "", "stepon": ""}

    # 在制工件存在时，即使全部业务校验关闭，仍返回发现到的上下文。
    active_passed = _check(client, devicecode="NO-SUCH-DEVICE", fixturecode="/", fixtureunit="/")
    assert active_passed.json()["success"] is True
    assert active_passed.json()["data"] == {"processcode": "PROC-001", "stepon": "1"}

    bad_station = _check(client, barcode="ANY", devicecode="ANY", fixturecode="/", fixtureunit="/", stationunit="bad")
    assert bad_station.json()["success"] is False
    assert "工位号 bad 不合法" in bad_station.json()["message"]

    bad_unit = _check(client, barcode="ANY", devicecode="ANY", fixturecode="/", fixtureunit="bad")
    assert bad_unit.json()["success"] is False
    assert "治具测试单元号 bad 不合法" in bad_unit.json()["message"]
    assert _snapshot() == before


def test_fixture_usage_track_off_forces_checkin_limit_off(client, isolated):
    _seed_resources(client)
    _inbound(client)
    _reach_fixture_usage_limit(client)
    _set_module(client, "fixture_usage.track", False)

    module = client.get("/api/ui/feature-modules").json()
    track = next(item for item in module["modules"] if item["key"] == "fixture_usage.track")
    limit = next(item for item in module["modules"] if item["key"] == "checkin.fixture_usage_limit")
    assert track["effective"] is False
    assert limit["effective"] is False
    assert "fixture_usage.track" in limit["blocked_by"]

    # 其他进站校验仍开启，正常在制产品可通过；使用上限随 track 关闭自动跳过。
    response = _check(client)
    assert response.status_code == 200
    assert response.json()["success"] is True
