"""设备端统一响应信封回归测试。"""

from __future__ import annotations

from py_server.services import dashboard as dashboard_services
from py_server.services import programs as program_services


def test_device_api_business_failures_use_http_200_envelope(client):
    heartbeat = client.post(
        "/api/device/heartbeat",
        json={"device_id": "NOPE", "stationunit": 0},
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json() == {
        "success": False,
        "code": "404",
        "message": "设备 NOPE 未注册",
        "data": None,
    }

    program = client.get("/api/program", params={"device_id": "   "})
    assert program.status_code == 200
    assert program.json() == {
        "success": False,
        "code": "400",
        "message": "设备标识不能为空",
        "data": None,
    }

    started = client.post(
        "/api/device/test-start",
        json={
            "device_id": "NOPE",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SN-001",
        },
    )
    assert started.status_code == 200
    assert started.json()["success"] is False
    assert started.json()["code"] == "404"
    assert started.json()["data"] is None

    missing = client.get("/api/open-variables/query", params={"path": "a.b.nope"})
    assert missing.status_code == 200
    assert missing.json()["success"] is False
    assert missing.json()["code"] == "404"
    assert missing.json()["data"] is None


def test_device_api_internal_failures_use_http_500_envelope(client, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(dashboard_services, "record_device_heartbeat", boom)
    heartbeat = client.post(
        "/api/device/heartbeat",
        json={"device_id": "TEST-01", "stationunit": 0},
    )
    assert heartbeat.status_code == 500
    body = heartbeat.json()
    assert body["success"] is False
    assert body["code"] == "500"
    assert "心跳上报失败" in body["message"]
    assert body["data"] is None

    monkeypatch.setattr(program_services, "report_program_status", boom)
    status = client.post(
        "/api/program/status",
        json={"device_id": "TEST-01", "program_version": "v1"},
    )
    assert status.status_code == 500
    body = status.json()
    assert body["success"] is False
    assert body["code"] == "500"
    assert "程序状态上报失败" in body["message"]
    assert body["data"] is None


def test_device_api_success_envelopes_have_common_shape(client, seeded_master):
    responses = [
        client.get("/api/health"),
        client.get("/api/program", params={"device_id": "TEST-01"}),
        client.post(
            "/api/program/status",
            json={"device_id": "TEST-01", "program_version": "v1"},
        ),
        client.post("/api/device/heartbeat", json={"device_id": "TEST-01"}),
        client.get("/api/open-variables/query"),
        client.patch(
            "/api/open-variables/update",
            json={"set": {"envelope.test": True}},
        ),
    ]

    for response in responses:
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {"success", "code", "message", "data"}
        assert body["success"] is True, body
        assert body["code"] == "200", body
        assert isinstance(body["message"], str) and body["message"], body
