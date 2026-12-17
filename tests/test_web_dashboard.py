"""原生看板页面、实时接口与离线静态资源测试。"""

from __future__ import annotations

from py_server import seed
from tests.helpers import push_result


def test_web_dashboard_page_and_assets_are_served_offline(client, isolated):
    seed.seed(reset=True, with_demo=False)

    redirect = client.get("/", follow_redirects=False)
    assert redirect.status_code in {302, 307}
    assert redirect.headers["location"] == "/dashboard/"

    page = client.get("/dashboard/")
    assert page.status_code == 200
    assert "测试数据看板" in page.text
    assert "cdn.jsdelivr.net" not in page.text
    assert "/web/dashboard/dashboard.js" in page.text
    assert "/web/assets/echarts/echarts.min.js" in page.text
    assert 'id="dashboard-workspace"' in page.text
    assert 'href="/variables/"' in page.text
    assert 'href="/process-resources/"' in page.text
    assert 'id="fullscreen-toggle"' in page.text
    assert 'id="open-device-manager"' in page.text
    assert 'id="account-button"' in page.text
    assert 'id="stats-detail"' in page.text
    assert 'data-open-detail="products"' in page.text

    for asset in (
        "/web/dashboard/dashboard.css",
        "/web/dashboard/dashboard.js",
        "/web/dashboard/charts.js",
        "/web/dashboard/device-cards.js",
        "/web/dashboard/device-manager.js",
        "/web/shared/data-table.js",
        "/web/dashboard/process-steps.js",
        "/web/dashboard/statistics.js",
        "/web/shared/theme.css",
        "/web/shared/api.js",
        "/web/shared/account.js",
        "/web/shared/modal.js",
        "/web/shared/websocket.js",
        "/web/assets/echarts/echarts.min.js",
        "/web/assets/favicon.svg",
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset


def test_dashboard_live_api_and_websocket_initial_snapshot(client, seeded_master):
    saved = client.put(
        "/api/ui/dashboard/devices",
        json={
            "devices": [
                {
                    "device_id": "TEST-01",
                    "name": "自动测试一站",
                    "step_no": "1",
                    "step_name": "S1",
                    "enable": True,
                }
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    beat = client.post("/api/device/heartbeat", json={"device_id": "TEST-01"})
    assert beat.status_code == 200, beat.text
    push_result(client, "WEB-PASS-001", "TEST-01", result="PASS", is_final_report=True)
    push_result(client, "WEB-FAIL-001", "TEST-01", result="FAIL", is_final_report=True)

    response = client.get("/api/ui/dashboard/live")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["devices"][0]["device_id"] == "TEST-01"
    assert body["devices"][0]["status"] in {"在线", "测试中", "通过", "失败", "空闲", "离线", "禁用"}
    metrics = body["devices"][0]["metrics"]
    assert metrics["total"] == 2
    assert metrics["first_pass"] == 1
    assert metrics["fail"] == 1
    assert metrics["yield_rate"] == 50.0
    assert isinstance(body["steps"], list)

    with client.websocket_connect("/ws/dashboard") as websocket:
        message = websocket.receive_json()
        assert message["type"] == "dashboard.live", message
        assert message["data"]["devices"][0]["device_id"] == "TEST-01"


def test_web_account_login_and_admin_management(client, seeded_master):
    """原生账号界面使用的登录与管理员账号接口保持可用。"""
    login = client.post(
        "/api/ui/users/login",
        json={"username": "admin", "password": "admin"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["role"] == "admin"

    created = client.post(
        "/api/ui/users",
        json={
            "username": "web-user",
            "password": "secret-1",
            "role": "engineer",
            "display_name": "Web 用户",
        },
    )
    assert created.status_code == 201, created.text
    users = client.get("/api/ui/users").json()
    assert any(user["username"] == "web-user" for user in users)

    role = client.patch("/api/ui/users/web-user/role", json={"role": "operator"})
    assert role.status_code == 200, role.text
    password = client.patch(
        "/api/ui/users/web-user/password",
        json={"password": "secret-2"},
    )
    assert password.status_code == 200, password.text
    deleted = client.delete("/api/ui/users/web-user")
    assert deleted.status_code == 200, deleted.text
    assert not any(user["username"] == "web-user" for user in client.get("/api/ui/users").json())

def test_dashboard_process_sync_visibility_and_rebind(client, seeded_master):
    synced = client.post(
        "/api/ui/dashboard/devices/process",
        json={"process_code": "PROC-001"},
    )
    assert synced.status_code == 200, synced.text
    body = synced.json()
    assert body["added"] == 4
    configured = {row["device_id"]: row for row in body["devices"]}
    assert set(configured) == {"TEST-01", "TEST-01B", "TEST-02", "TEST-03"}
    assert all(row["active"] and row["visible"] for row in configured.values())

    hidden = client.patch(
        "/api/ui/dashboard/devices/TEST-01/visible",
        json={"visible": False},
    )
    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["visible"] is False
    assert hidden.json()["devices"][0]["enable"] is True

    raw = client.get("/api/ui/dashboard/devices").json()
    saved = client.put(
        "/api/ui/dashboard/devices",
        json={
            "devices": [
                {
                    "device_id": row["device_id"],
                    "name": "自定义上电测试机" if row["device_id"] == "TEST-01" else row["name"],
                    "visible": row["visible"],
                    "enable": row["enable"],
                }
                for row in raw
            ]
        },
    )
    assert saved.status_code == 200, saved.text

    live = client.get("/api/ui/dashboard/live").json()
    hidden_live = next(row for row in live["devices"] if row["device_id"] == "TEST-01")
    assert hidden_live["visible"] is False
    assert hidden_live["enable"] is True

    master = client.get("/api/ui/master").json()
    resources = []
    for row in master["process_step_resources"]:
        models = [model for model in row["device_models"].split(",") if model and model != "DM-T01"]
        resource = {**row, "device_models": models}
        resource.pop("device_models_json", None)
        resources.append(resource)
    changed = client.post("/api/ui/master/process_step_resources", json={"rows": resources})
    assert changed.status_code == 200, changed.text

    detached = client.get("/api/ui/dashboard/devices").json()
    detached_row = next(row for row in detached if row["device_id"] == "TEST-01")
    assert detached_row["active"] is False
    assert detached_row["process_codes"] == []
    assert client.get("/api/ui/dashboard/live").json()["devices"]
    assert not any(
        row["device_id"] == "TEST-01"
        for row in client.get("/api/ui/dashboard/live").json()["devices"]
    )

    active_ids = [row["device_id"] for row in detached if row["active"]][::-1]
    reordered = client.put(
        "/api/ui/dashboard/devices/order",
        json={"device_ids": active_ids},
    )
    assert reordered.status_code == 200, reordered.text
    assert any(row["device_id"] == "TEST-01" for row in reordered.json()["devices"])

    master = client.get("/api/ui/master").json()
    resources = []
    for row in master["process_step_resources"]:
        models = [model for model in row["device_models"].split(",") if model]
        if row["process_code"] == "PROC-001" and row["step_no"] == "1" and "DM-T01" not in models:
            models.append("DM-T01")
        resource = {**row, "device_models": models}
        resource.pop("device_models_json", None)
        resources.append(resource)
    changed = client.post("/api/ui/master/process_step_resources", json={"rows": resources})
    assert changed.status_code == 200, changed.text

    rebound = client.post(
        "/api/ui/dashboard/devices/process",
        json={"process_code": "PROC-001"},
    )
    assert rebound.status_code == 200, rebound.text
    assert rebound.json()["added"] == 0
    restored = next(row for row in rebound.json()["devices"] if row["device_id"] == "TEST-01")
    assert restored["active"] is True
    assert restored["name"] == "自定义上电测试机"
    assert restored["visible"] is False


def test_dashboard_devices_legacy_table_migrates_to_visible_schema(isolated):
    from sqlalchemy import text

    from py_server.repositories import schema_migration_repo
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        conn.execute(text("DROP TABLE dashboard_devices"))
        conn.execute(text("""
            CREATE TABLE dashboard_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                step_no TEXT,
                step_name TEXT,
                enable INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """))
        conn.execute(text("""
            INSERT INTO dashboard_devices
                (device_id, name, step_no, step_name, enable, sort_order)
            VALUES ('LEGACY-01', '旧监控设备', '1', '旧工序', 1, 3)
        """))

    assert schema_migration_repo.ensure_dashboard_device_fields() is True
    with with_conn() as conn:
        columns = [row[1] for row in conn.execute(text("PRAGMA table_info(dashboard_devices)")).fetchall()]
        row = conn.execute(text("SELECT device_id, name, visible, enable FROM dashboard_devices")).fetchone()
    assert columns == [
        "id", "device_id", "name", "visible", "enable", "sort_order",
        "created_at", "updated_at",
    ]
    assert row.as_dict() == {
        "device_id": "LEGACY-01", "name": "旧监控设备", "visible": 1, "enable": 1,
    }


def test_dashboard_device_manager_uses_process_autosync_and_visibility(client, seeded_master):
    manager_js = client.get("/web/dashboard/device-manager.js").text
    dashboard_js = client.get("/web/dashboard/dashboard.js").text
    css = client.get("/web/dashboard/dashboard.css").text

    assert 'data-role="process-select"' in manager_js
    assert "全部工艺" in manager_js
    assert "/api/ui/dashboard/devices/process" in manager_js
    assert 'data-role="visible-toggle"' in manager_js
    assert "/visible" in manager_js
    for legacy_control in (
        'data-role="step-select"',
        'data-role="device-select"',
        'data-role="add-device"',
        'data-role="delete-device"',
        "移除监控设备",
    ):
        assert legacy_control not in manager_js
    assert "state.devices.filter((device) => device.visible !== false)" in dashboard_js
    assert "/api/ui/dashboard/devices/order" in dashboard_js
    assert "step_no: device.step_no" not in dashboard_js
    assert ".manager-process-filter" in css
    assert ".manager-visible-toggle.is-visible" in css
