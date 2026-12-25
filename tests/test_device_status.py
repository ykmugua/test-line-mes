"""工位状态、心跳、工位禁用与测试开始/结束接口测试。"""

from __future__ import annotations

from py_server import constants
from py_server.application.device_status import resolve_station_status


def test_station_status_priorities():
    disabled = resolve_station_status(
        enabled=False,
        last_seen_at=100,
        heartbeat_timeout=90,
        now_ts=110,
    )
    offline = resolve_station_status(
        enabled=True,
        last_seen_at=None,
        heartbeat_timeout=90,
        now_ts=110,
    )
    timed_out = resolve_station_status(
        enabled=True,
        last_seen_at=10,
        heartbeat_timeout=90,
        now_ts=101,
    )
    online = resolve_station_status(
        enabled=True,
        last_seen_at=20,
        heartbeat_timeout=90,
        now_ts=100,
    )
    assert disabled["status"] == constants.STATION_STATUS_DISABLED
    assert disabled["online"] is False
    assert offline["status"] == constants.STATION_STATUS_OFFLINE
    assert timed_out["status"] == constants.STATION_STATUS_OFFLINE
    assert online["status"] == constants.STATION_STATUS_ONLINE
    assert online["online"] is True


def test_heartbeat_and_station_enabled_api(client):
    from sqlalchemy import text
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        conn.execute(text(
            "INSERT INTO devices (device_code, device_name, station_count, enabled) "
            "VALUES ('D1', 'D1', 2, 1)"
        ))

    beat = client.post("/api/device/heartbeat", json={"device_id": "D1", "stationunit": 0})
    assert beat.status_code == 200, beat.text
    body = beat.json()
    assert body["success"] is True
    assert body["code"] == "200"
    data = body["data"]
    assert data["status"] == constants.STATION_STATUS_ONLINE
    assert data["enabled"] is True
    assert data["last_seen_at"]
    assert data["heartbeat_timeout_seconds"] == constants.DEVICE_HEARTBEAT_TIMEOUT_SECONDS

    disabled = client.patch(
        "/api/ui/stations/D1/0/enabled",
        json={"enabled": False},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == constants.STATION_STATUS_DISABLED
    assert disabled.json()["enabled"] is False

    beat_disabled = client.post(
        "/api/device/heartbeat",
        json={"device_id": "D1", "stationunit": 0},
    )
    assert beat_disabled.status_code == 200
    assert beat_disabled.json()["success"] is True
    assert beat_disabled.json()["data"]["status"] == constants.STATION_STATUS_DISABLED

    enabled = client.patch(
        "/api/ui/stations/D1/0/enabled",
        json={"enabled": True},
    )
    assert enabled.status_code == 200
    assert enabled.json()["status"] == constants.STATION_STATUS_ONLINE


def test_test_start_and_end_are_per_fixture_unit(client):
    from sqlalchemy import text
    from py_server.repositories import station_test_state_repo
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        conn.execute(text(
            "INSERT INTO devices (device_code, device_name, station_count, enabled) "
            "VALUES ('D2', 'D2', 1, 1)"
        ))

    started = client.post(
        "/api/device/test-start",
        json={
            "device_id": "D2",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SN-001",
        },
    )
    assert started.status_code == 200, started.text
    assert started.json()["success"] is True
    assert started.json()["data"]["status"] == constants.DEVICE_STATUS_TESTING

    station = client.get("/api/ui/stations/D2/0/status")
    assert station.status_code == 200
    assert station.json()["status"] == constants.STATION_STATUS_OFFLINE

    rejected_extra = client.post(
        "/api/device/test-end",
        json={
            "device_id": "D2",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SN-001",
            "result": 1,
            "ended_at": "2026/12/18 14:06:56.000",
            "reason": "manual",
        },
    )
    assert rejected_extra.status_code == 422

    ended = client.post(
        "/api/device/test-end",
        json={
            "device_id": "D2",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SN-001",
            "result": 1,
        },
    )
    assert ended.status_code == 200, ended.text
    assert ended.json()["success"] is True
    assert ended.json()["data"]["status"] == constants.STATUS_PASS_TEXT
    states = station_test_state_repo.list_states("D2", 0)
    assert states[0]["status"] == constants.SLOT_STATUS_PASS
    assert states[0]["barcode"] == "SN-001"
    assert states[0]["ended_at"]
    assert states[0]["reason"] == ""

    repeated = client.post(
        "/api/device/test-end",
        json={
            "device_id": "D2",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SN-001",
            "result": 1,
        },
    )
    assert repeated.status_code == 200
    assert repeated.json()["success"] is True
    assert repeated.json()["data"]["status"] == constants.STATUS_PASS_TEXT

    client.post(
        "/api/device/test-start",
        json={
            "device_id": "D2",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SN-002",
        },
    )
    cancelled = client.post(
        "/api/device/test-end",
        json={
            "device_id": "D2",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SN-002",
            "result": -1,
        },
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["success"] is True
    assert cancelled.json()["data"]["status"] == "取消"
def test_disabled_device_and_station_do_not_block_test_lifecycle(client):
    created = client.post(
        "/api/ui/master/devices",
        json={"rows": [{
            "device_id": "D-NOGATE",
            "device_name": "不拦截测试设备",
            "device_model": "DM-NOGATE",
            "station_count": 1,
            "enabled": True,
            "remark": "",
        }]},
    )
    assert created.status_code == 200, created.text
    station_disabled = client.patch(
        "/api/ui/stations/D-NOGATE/0/enabled",
        json={"enabled": False},
    )
    assert station_disabled.status_code == 200, station_disabled.text
    device_disabled = client.patch(
        "/api/ui/master/devices/enabled",
        json={"record_id": "D-NOGATE", "enabled": False},
    )
    assert device_disabled.status_code == 200, device_disabled.text

    started = client.post(
        "/api/device/test-start",
        json={
            "device_id": "D-NOGATE",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SN-NOGATE-001",
        },
    )
    assert started.status_code == 200, started.text
    ended = client.post(
        "/api/device/test-end",
        json={
            "device_id": "D-NOGATE",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SN-NOGATE-001",
            "result": 1,
        },
    )
    assert ended.status_code == 200, ended.text
