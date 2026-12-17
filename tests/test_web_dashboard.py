"""原生看板页面、实时接口与离线静态资源测试。"""

from __future__ import annotations

from py_server import seed
from tests.helpers import push_result


def test_web_dashboard_page_and_assets_are_served_offline(client, isolated):
    seed.seed(reset=True, with_demo=False)

    redirect = client.get("/", follow_redirects=False)
    assert redirect.status_code in {302, 307}
    assert redirect.headers["location"] == "/ui/dashboard/"

    page = client.get("/ui/dashboard/")
    assert page.status_code == 200
    assert "测试数据看板" in page.text
    assert "cdn.jsdelivr.net" not in page.text
    assert "/ui/dashboard/dashboard.js" in page.text
    assert "/ui/assets/echarts/echarts.min.js" in page.text
    assert 'id="dashboard-workspace"' in page.text
    assert 'href="/ui/variables/"' in page.text
    assert 'href="/ui/process-resources/"' in page.text
    assert 'id="fullscreen-toggle"' in page.text
    assert 'id="dashboard-process-select"' in page.text
    assert page.text.index('id="dashboard-process-select"') < page.text.index('id="open-device-manager"')
    assert 'id="open-device-manager"' in page.text
    assert 'id="account-button"' in page.text
    assert 'id="stats-detail"' in page.text
    assert 'data-open-detail="products"' in page.text

    for asset in (
        "/ui/dashboard/dashboard.css",
        "/ui/dashboard/dashboard.js",
        "/ui/dashboard/charts.js",
        "/ui/dashboard/device-cards.js",
        "/ui/dashboard/device-manager.js",
        "/ui/shared/data-table.js",
        "/ui/dashboard/process-steps.js",
        "/ui/dashboard/statistics.js",
        "/ui/shared/theme.css",
        "/ui/shared/api.js",
        "/ui/shared/account.js",
        "/ui/shared/modal.js",
        "/ui/shared/websocket.js",
        "/ui/assets/echarts/echarts.min.js",
        "/ui/assets/favicon.svg",
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset



def test_ui_root_redirects_and_legacy_paths_are_removed(client):
    for path in ("/", "/ui/"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code in {302, 307}
        assert response.headers["location"] == "/ui/dashboard/"

    for path in (
        "/dashboard/",
        "/workbench/",
        "/product-query/",
        "/process-resources/",
        "/variables/",
        "/web/dashboard/dashboard.js",
    ):
        assert client.get(path, follow_redirects=False).status_code == 404, path


def test_dashboard_live_api_and_websocket_initial_snapshot(client, seeded_master):
    saved = client.post(
        "/api/ui/dashboard/devices/process",
        json={"process_code": "PROC-001"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["added"] == 6
    beat = client.post("/api/device/heartbeat", json={"device_id": "TEST-01"})
    assert beat.status_code == 200, beat.text
    push_result(client, "WEB-PASS-001", "TEST-01", stationunit="1", result="PASS", is_final_report=True)
    push_result(client, "WEB-FAIL-001", "TEST-01", stationunit="1", result="FAIL", is_final_report=True)

    response = client.get("/api/ui/dashboard/live")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["processes"][0]["process_code"] == "PROC-001"
    row = next(
        item for item in body["devices"]
        if item["device_id"] == "TEST-01" and item["process_code"] == "PROC-001" and item["station_no"] == 1
    )
    assert row["status"] in {"在线", "测试中", "通过", "失败", "空闲", "离线"}
    metrics = row["metrics"]
    assert metrics["total"] == 2
    assert metrics["first_pass"] == 1
    assert metrics["fail"] == 1
    assert metrics["yield_rate"] == 50.0
    assert isinstance(body["steps"], list)
    assert all(item["process_code"] == "PROC-001" for item in body["steps"])

    with client.websocket_connect("/ws/dashboard") as websocket:
        message = websocket.receive_json()
        assert message["type"] == "dashboard.live", message
        assert any(
            item["device_id"] == "TEST-01" and item["process_code"] == "PROC-001" and item["station_no"] == 1
            for item in message["data"]["devices"]
        )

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
    first = client.post("/api/ui/dashboard/devices/process", json={"process_code": "PROC-001"})
    assert first.status_code == 200, first.text
    assert first.json()["added"] == 6
    second = client.post("/api/ui/dashboard/devices/process", json={"process_code": "PROC-002"})
    assert second.status_code == 200, second.text
    assert second.json()["added"] == 5

    assert client.get("/api/ui/dashboard/devices").status_code == 422
    proc_one = client.get("/api/ui/dashboard/devices", params={"process_code": "PROC-001"}).json()
    proc_two = client.get("/api/ui/dashboard/devices", params={"process_code": "PROC-002"}).json()
    assert {(row["device_id"], row["station_no"]) for row in proc_one} == {
        ("TEST-01", 1), ("TEST-01", 2), ("TEST-01B", 1),
        ("TEST-02", 1), ("TEST-02", 2), ("TEST-03", 1),
    }
    assert {(row["device_id"], row["station_no"]) for row in proc_two} == {
        ("TEST-01", 1), ("TEST-01", 2), ("TEST-02", 1),
        ("TEST-02", 2), ("TEST-03", 1),
    }
    assert all(row["process_code"] == "PROC-001" for row in proc_one)
    assert all(row["process_code"] == "PROC-002" for row in proc_two)

    from sqlalchemy import text
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        stored = conn.execute(text("""
            SELECT d.process_id, p.id AS expected_process_id,
                   d.device_id, dv.id AS expected_device_id,
                   d.process_code, d.device_code, d.station_no
            FROM dashboard_devices AS d
            JOIN processes AS p ON p.process_code = d.process_code
            JOIN devices AS dv ON dv.device_code = d.device_code
            WHERE d.process_code = 'PROC-001' AND d.device_code = 'TEST-01' AND d.station_no = 1
        """)).fetchone()
    assert stored is not None
    assert stored["process_id"] == stored["expected_process_id"]
    assert stored["device_id"] == stored["expected_device_id"]

    hidden = client.patch(
        "/api/ui/dashboard/devices/TEST-01/stations/1/visible",
        params={"process_code": "PROC-001"},
        json={"visible": False},
    )
    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["visible"] is False
    assert hidden.json()["process_code"] == "PROC-001"
    assert hidden.json()["station_no"] == 1
    hidden_station_one = next(
        row for row in hidden.json()["devices"]
        if row["device_id"] == "TEST-01" and row["station_no"] == 1
    )
    hidden_station_two = next(
        row for row in hidden.json()["devices"]
        if row["device_id"] == "TEST-01" and row["station_no"] == 2
    )
    assert hidden_station_one["visible"] is False
    assert hidden_station_two["visible"] is True

    proc_two_row = next(
        row for row in client.get("/api/ui/dashboard/devices", params={"process_code": "PROC-002"}).json()
        if row["device_id"] == "TEST-01" and row["station_no"] == 1
    )
    assert proc_two_row["visible"] is True

    live = client.get("/api/ui/dashboard/live").json()
    test01_rows = [
        (row["process_code"], row["station_no"], row["visible"])
        for row in live["devices"] if row["device_id"] == "TEST-01"
    ]
    assert ("PROC-001", 1, False) in test01_rows
    assert ("PROC-001", 2, True) in test01_rows
    assert ("PROC-002", 1, True) in test01_rows
    assert ("PROC-002", 2, True) in test01_rows

    master = client.get("/api/ui/master").json()
    resources = []
    for row in master["process_step_resources"]:
        resource = {**row}
        if row["process_code"] == "PROC-001" and str(row["step_no"]) == "1":
            resource["station_fixtures"] = [
                item for item in row["station_fixtures"]
                if item.get("device_model") != "DM-T01"
            ]
        resource.pop("station_fixtures_json", None)
        resources.append(resource)
    changed = client.post("/api/ui/master/process_step_resources", json={"rows": resources})
    assert changed.status_code == 200, changed.text

    detached = client.get("/api/ui/dashboard/devices", params={"process_code": "PROC-001"}).json()
    detached_rows = [row for row in detached if row["device_id"] == "TEST-01"]
    assert len(detached_rows) == 2
    assert all(row["active"] is False for row in detached_rows)
    assert {row["station_no"]: row["visible"] for row in detached_rows} == {1: False, 2: True}
    still_bound = next(
        row for row in client.get("/api/ui/dashboard/devices", params={"process_code": "PROC-002"}).json()
        if row["device_id"] == "TEST-01" and row["station_no"] == 1
    )
    assert still_bound["active"] is True

    active_stations = [
        {"device_id": row["device_id"], "station_no": row["station_no"]}
        for row in detached if row["active"]
    ][::-1]
    reordered = client.put(
        "/api/ui/dashboard/devices/order",
        json={"process_code": "PROC-001", "stations": active_stations},
    )
    assert reordered.status_code == 200, reordered.text
    assert any(
        row["device_id"] == "TEST-01" and row["station_no"] == 1 and row["active"] is False
        for row in reordered.json()["devices"]
    )

    master = client.get("/api/ui/master").json()
    resources = []
    for row in master["process_step_resources"]:
        resource = {**row}
        if row["process_code"] == "PROC-001" and str(row["step_no"]) == "1":
            resource["station_fixtures"] = list(row["station_fixtures"]) + [
                {"device_model": "DM-T01", "station_no": 1, "needle_bed_model": "NB-A"},
                {"device_model": "DM-T01", "station_no": 2, "needle_bed_model": "NB-B"},
            ]
        resource.pop("station_fixtures_json", None)
        resources.append(resource)
    changed = client.post("/api/ui/master/process_step_resources", json={"rows": resources})
    assert changed.status_code == 200, changed.text

    rebound = client.post(
        "/api/ui/dashboard/devices/process",
        json={"process_code": "PROC-001"},
    )
    assert rebound.status_code == 200, rebound.text
    assert rebound.json()["added"] == 0
    restored_one = next(
        row for row in rebound.json()["devices"]
        if row["device_id"] == "TEST-01" and row["station_no"] == 1
    )
    restored_two = next(
        row for row in rebound.json()["devices"]
        if row["device_id"] == "TEST-01" and row["station_no"] == 2
    )
    assert restored_one["active"] is True
    assert restored_one["name"] == "上电测试机"
    assert restored_one["visible"] is False
    assert restored_two["active"] is True
    assert restored_two["visible"] is True

def test_dashboard_devices_legacy_global_table_is_rebuilt_without_migrating_state(seeded_master):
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
                visible INTEGER NOT NULL DEFAULT 1,
                enable INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """))
        conn.execute(text("""
            INSERT INTO dashboard_devices
                (device_id, name, visible, enable, sort_order)
            VALUES ('TEST-01', '旧监控设备', 0, 1, 3)
        """))

    assert schema_migration_repo.ensure_dashboard_device_fields() is True
    with with_conn() as conn:
        columns = [row[1] for row in conn.execute(text("PRAGMA table_info(dashboard_devices)")).fetchall()]
        count = conn.execute(text("SELECT COUNT(*) FROM dashboard_devices")).scalar_one()
    assert columns == [
        "id", "process_id", "process_code", "device_id", "device_code",
        "station_no", "visible", "sort_order", "created_at", "updated_at",
    ]
    assert int(count) == 0


def test_dashboard_devices_process_table_migrates_by_code_to_surrogate_keys(seeded_master):
    from sqlalchemy import text

    from py_server.repositories import schema_migration_repo
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        conn.execute(text("DROP TABLE dashboard_devices"))
        conn.execute(text("""
            CREATE TABLE dashboard_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                process_code TEXT NOT NULL,
                device_id TEXT NOT NULL,
                visible INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT '',
                UNIQUE (process_code, device_id)
            )
        """))
        conn.execute(text("""
            INSERT INTO dashboard_devices
                (process_code, device_id, visible, sort_order, created_at, updated_at)
            VALUES
                ('PROC-001', 'TEST-01', 0, 7, '2026/12/17 08:00:00.000', '2026/12/17 08:01:00.000'),
                ('NO-SUCH-PROCESS', 'TEST-02', 1, 1, '', '')
        """))

    assert schema_migration_repo.ensure_dashboard_device_fields() is True
    with with_conn() as conn:
        row = conn.execute(text("""
            SELECT d.process_id, p.id AS expected_process_id,
                   d.process_code, d.device_id, dv.id AS expected_device_id,
                   d.device_code, d.station_no, d.visible, d.sort_order,
                   d.created_at, d.updated_at
            FROM dashboard_devices AS d
            JOIN processes AS p ON p.id = d.process_id
            JOIN devices AS dv ON dv.id = d.device_id
        """)).fetchone()
        count = conn.execute(text("SELECT COUNT(*) FROM dashboard_devices")).scalar_one()
    assert int(count) == 1
    assert row["process_id"] == row["expected_process_id"]
    assert row["device_id"] == row["expected_device_id"]
    assert row["process_code"] == "PROC-001"
    assert row["device_code"] == "TEST-01"
    assert int(row["station_no"]) == 1
    assert int(row["visible"]) == 0
    assert int(row["sort_order"]) == 7
    assert row["created_at"] == "2026/12/17 08:00:00.000"
    assert row["updated_at"] == "2026/12/17 08:01:00.000"

def test_dashboard_device_manager_uses_process_autosync_and_visibility(client, seeded_master):
    manager_js = client.get("/ui/dashboard/device-manager.js").text
    dashboard_js = client.get("/ui/dashboard/dashboard.js").text
    device_cards_js = client.get("/ui/dashboard/device-cards.js").text
    index_html = client.get("/ui/dashboard/").text
    css = client.get("/ui/dashboard/dashboard.css").text

    assert 'id="dashboard-process-select"' in index_html
    assert index_html.index('id="dashboard-process-select"') < index_html.index('id="open-device-manager"')
    assert 'data-role="process-select"' in manager_js
    assert "全部工艺" not in manager_js
    assert "/api/ui/dashboard/devices/process" in manager_js
    assert 'data-role="visible-toggle"' in manager_js
    assert "/stations/" in manager_js
    assert "/visible?process_code=" in manager_js
    assert "save-names" not in manager_js
    assert "name-input" not in manager_js
    assert "所属工序" in manager_js
    assert "治具型号" in manager_js
    assert "工位" in manager_js
    assert "可见性" not in manager_js

    assert "selectedDeviceRows" in dashboard_js
    assert "station_no" in dashboard_js
    assert "stations:" in dashboard_js
    assert "process_code" in dashboard_js
    assert "/api/ui/dashboard/devices/order" in dashboard_js
    assert "globalUniqueStations" in dashboard_js
    assert "handleToggleDevice" not in dashboard_js
    assert "/enabled" not in dashboard_js
    assert 'VIEWS = ["监控", "统计", "失败详情", "设备控制"]' in device_cards_js
    assert "暂无设备控制项" in device_cards_js
    assert "function stationKey" in device_cards_js
    assert "/${stationNo}/fail-details" in device_cards_js
    assert "设备开启" not in device_cards_js
    assert ".dashboard-process-filter" in css
    assert ".view-toolbar__actions" in css
    assert ".manager-visible-toggle.is-visible" in css
