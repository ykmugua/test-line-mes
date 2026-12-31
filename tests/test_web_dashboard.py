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
    assert 'data-open-detail="production" data-detail-tab="units"' in page.text
    assert 'data-open-detail="production" data-detail-tab="products"' not in page.text
    assert 'id="chart-product-pie"' not in page.text
    assert "data-composition-mode" not in page.text
    assert 'data-open-detail="products"' not in page.text
    assert 'data-open-detail="devices"' not in page.text
    assert 'data-open-detail="failures"' not in page.text
    assert 'id="kpi-devices"' not in page.text
    assert 'id="kpi-online"' not in page.text
    assert 'id="kpi-total"' not in page.text
    assert 'id="kpi-pass"' not in page.text
    assert 'id="kpi-yield"' not in page.text
    assert 'id="kpi-fail"' not in page.text
    assert 'class="kpi-grid"' not in page.text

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
    push_result(client, "WEB-PASS-001", "TEST-01", stationunit="0", result="PASS", is_final_report=True)
    push_result(client, "WEB-FAIL-001", "TEST-01", stationunit="0", result="FAIL", is_final_report=True)

    response = client.get("/api/ui/dashboard/live")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["processes"][0]["process_code"] == "PROC-001"
    row = next(
        item for item in body["devices"]
        if item["device_id"] == "TEST-01" and item["process_code"] == "PROC-001" and item["station_no"] == 0
    )
    assert row["status"] == "在线"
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
            item["device_id"] == "TEST-01" and item["process_code"] == "PROC-001" and item["station_no"] == 0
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
        ("TEST-01", 0), ("TEST-01", 1), ("TEST-01B", 0),
        ("TEST-02", 0), ("TEST-02", 1), ("TEST-03", 0),
    }
    assert {(row["device_id"], row["station_no"]) for row in proc_two} == {
        ("TEST-01", 0), ("TEST-01", 1), ("TEST-02", 0),
        ("TEST-02", 1), ("TEST-03", 0),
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
            WHERE d.process_code = 'PROC-001' AND d.device_code = 'TEST-01' AND d.station_no = 0
        """)).fetchone()
    assert stored is not None
    assert stored["process_id"] == stored["expected_process_id"]
    assert stored["device_id"] == stored["expected_device_id"]

    hidden = client.patch(
        "/api/ui/dashboard/devices/TEST-01/stations/0/visible",
        params={"process_code": "PROC-001"},
        json={"visible": False},
    )
    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["visible"] is False
    assert hidden.json()["process_code"] == "PROC-001"
    assert hidden.json()["station_no"] == 0
    hidden_station_one = next(
        row for row in hidden.json()["devices"]
        if row["device_id"] == "TEST-01" and row["station_no"] == 0
    )
    hidden_station_two = next(
        row for row in hidden.json()["devices"]
        if row["device_id"] == "TEST-01" and row["station_no"] == 1
    )
    assert hidden_station_one["visible"] is False
    assert hidden_station_two["visible"] is True

    proc_two_row = next(
        row for row in client.get("/api/ui/dashboard/devices", params={"process_code": "PROC-002"}).json()
        if row["device_id"] == "TEST-01" and row["station_no"] == 0
    )
    assert proc_two_row["visible"] is True

    live = client.get("/api/ui/dashboard/live").json()
    test01_rows = [
        (row["process_code"], row["station_no"], row["visible"])
        for row in live["devices"] if row["device_id"] == "TEST-01"
    ]
    assert ("PROC-001", 0, False) in test01_rows
    assert ("PROC-001", 1, True) in test01_rows
    assert ("PROC-002", 0, True) in test01_rows
    assert ("PROC-002", 1, True) in test01_rows

    master = client.get("/api/ui/master").json()
    station_fixtures = [
        row for row in master["process_step_station_fixtures"]
        if not (
            row["process_code"] == "PROC-001"
            and str(row["step_no"]) == "1"
            and row["device_model"] == "DM-T01"
        )
    ]
    changed = client.post(
        "/api/ui/master/process_step_station_fixtures",
        json={"rows": station_fixtures},
    )
    assert changed.status_code == 200, changed.text

    detached = client.get("/api/ui/dashboard/devices", params={"process_code": "PROC-001"}).json()
    detached_rows = [row for row in detached if row["device_id"] == "TEST-01"]
    assert len(detached_rows) == 2
    assert all(row["active"] is False for row in detached_rows)
    assert {row["station_no"]: row["visible"] for row in detached_rows} == {0: False, 1: True}
    still_bound = next(
        row for row in client.get("/api/ui/dashboard/devices", params={"process_code": "PROC-002"}).json()
        if row["device_id"] == "TEST-01" and row["station_no"] == 0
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
        row["device_id"] == "TEST-01" and row["station_no"] == 0 and row["active"] is False
        for row in reordered.json()["devices"]
    )

    master = client.get("/api/ui/master").json()
    station_fixtures = list(master["process_step_station_fixtures"]) + [
        {
            "process_code": "PROC-001",
            "step_no": "1",
            "device_model": "DM-T01",
            "station_no": 0,
            "fixture_model": "NB-A",
        },
        {
            "process_code": "PROC-001",
            "step_no": "1",
            "device_model": "DM-T01",
            "station_no": 1,
            "fixture_model": "NB-B",
        },
    ]
    changed = client.post(
        "/api/ui/master/process_step_station_fixtures",
        json={"rows": station_fixtures},
    )
    assert changed.status_code == 200, changed.text

    rebound = client.post(
        "/api/ui/dashboard/devices/process",
        json={"process_code": "PROC-001"},
    )
    assert rebound.status_code == 200, rebound.text
    assert rebound.json()["added"] == 0
    restored_one = next(
        row for row in rebound.json()["devices"]
        if row["device_id"] == "TEST-01" and row["station_no"] == 0
    )
    restored_two = next(
        row for row in rebound.json()["devices"]
        if row["device_id"] == "TEST-01" and row["station_no"] == 1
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
    assert int(row["station_no"]) == 0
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
    assert "function sortMonitorRows" in manager_js
    assert "function activeProcessRows" in manager_js
    assert "numeric: true" in manager_js
    assert "Number(left?.station_no ?? 0) - Number(right?.station_no ?? 0)" in manager_js
    assert "rows = activeProcessRows(nextRows, processCode)" in manager_js

    assert 'id="open-monitor-settings"' in index_html
    assert '#open-monitor-settings' in dashboard_js
    assert "/api/ui/dashboard/settings" in dashboard_js
    assert "monitor-settings-form" in dashboard_js
    assert "onToggleStation" in dashboard_js
    assert "/api/ui/stations/" in dashboard_js
    assert "/enabled" in dashboard_js
    assert "selectedDeviceRows" in dashboard_js
    assert "station_no" in dashboard_js
    assert "stations:" in dashboard_js
    assert "process_code" in dashboard_js
    assert "/api/ui/dashboard/devices/order" in dashboard_js
    assert "handleToggleDevice" not in dashboard_js
    assert 'VIEWS = ["监控", "统计", "失败详情", "设备控制"]' in device_cards_js
    assert "暂无设备控制项" in device_cards_js
    assert "function stationKey" in device_cards_js
    assert "/${stationNo}/fail-details" in device_cards_js
    assert "设备开启" not in device_cards_js
    assert "station-toggle" in device_cards_js
    assert "在线" in device_cards_js and "离线" in device_cards_js and "禁用" in device_cards_js
    assert "工位已禁用" not in device_cards_js
    assert "device-card__statusline" not in device_cards_js
    assert "device-card__statusline" not in css
    assert ".dashboard-process-filter" in css
    assert ".view-toolbar__actions" in css
    assert ".manager-visible-toggle.is-visible" in css
    assert ".station-toggle" in css
    assert ".status-online" in css
    assert ".status-cancel" in css
    assert "#0f766e" in css  # 工位在线
    assert "#1d4ed8" in css  # 测试中
    assert "#15803d" in css  # 通过
    assert "#b91c1c" in css  # 失败
    assert "#b45309" in css  # 取消
    assert "#334155" in css  # 工位禁用
    assert '.barcode-slot[data-test-status="pass"]' in css
    assert ".monitor-settings-form" in css

def test_station_monitor_slots_follow_fixture_units_and_show_test_status(client, seeded_master):
    synced = client.post(
        "/api/ui/dashboard/devices/process",
        json={"process_code": "PROC-001"},
    )
    assert synced.status_code == 200, synced.text
    beat = client.post(
        "/api/device/heartbeat",
        json={"device_id": "TEST-01", "stationunit": 0},
    )
    assert beat.status_code == 200, beat.text
    assert beat.json()["success"] is True
    assert beat.json()["data"]["status"] == "在线"

    for unit_no, barcode in ((0, "SLOT-001"), (1, "SLOT-002")):
        started = client.post(
            "/api/device/test-start",
            json={
                "device_id": "TEST-01",
                "stationunit": 0,
                "fixtureunit": unit_no,
                "barcode": barcode,
            },
        )
        assert started.status_code == 200, started.text

    live = client.get("/api/ui/dashboard/live").json()
    assert isinstance(live["generated_at_ms"], int)
    row = next(
        item for item in live["devices"]
        if item["process_code"] == "PROC-001"
        and item["device_id"] == "TEST-01"
        and item["station_no"] == 0
    )
    assert row["status"] == "在线"
    assert row["fixture_unit_count"] == 2
    slots = row["barcode_slots"]
    assert [slot["unit_no"] for slot in slots] == [0, 1]
    assert [slot["barcode"] for slot in slots] == ["SLOT-001", "SLOT-002"]
    assert [slot["test_status"] for slot in slots] == ["testing", "testing"]
    assert all(slot["test_time"] for slot in slots)
    assert all(slot["started_at"] and isinstance(slot["started_at_ms"], int) for slot in slots)
    assert all(slot["ended_at_ms"] is None for slot in slots)

    ended = client.post(
        "/api/device/test-end",
        json={
            "device_id": "TEST-01",
            "stationunit": 0,
            "fixtureunit": 0,
            "barcode": "SLOT-001",
            "result": 1,
        },
    )
    assert ended.status_code == 200, ended.text
    cancelled = client.post(
        "/api/device/test-end",
        json={
            "device_id": "TEST-01",
            "stationunit": 0,
            "fixtureunit": 1,
            "barcode": "SLOT-002",
            "result": -1,
        },
    )
    assert cancelled.status_code == 200, cancelled.text

    # /api/v1/test-results 只写报告/统计，不改变监控槽位状态。
    push_result(client, "SLOT-001", "TEST-01", result="FAIL", stationunit="0")
    live_after = client.get("/api/ui/dashboard/live").json()
    row_after = next(
        item for item in live_after["devices"]
        if item["process_code"] == "PROC-001"
        and item["device_id"] == "TEST-01"
        and item["station_no"] == 0
    )
    assert [slot["test_status"] for slot in row_after["barcode_slots"]] == ["pass", "cancel"]
    assert [slot["barcode"] for slot in row_after["barcode_slots"]] == ["SLOT-001", "SLOT-002"]
    assert all(slot["started_at"] and slot["ended_at"] for slot in row_after["barcode_slots"])
    assert all(
        isinstance(slot["started_at_ms"], int)
        and isinstance(slot["ended_at_ms"], int)
        and slot["ended_at_ms"] >= slot["started_at_ms"]
        for slot in row_after["barcode_slots"]
    )


def test_dashboard_monitor_slot_assets_and_status_labels(client, isolated):
    card_js = client.get("/ui/dashboard/device-cards.js").text
    dashboard_js = client.get("/ui/dashboard/dashboard.js").text
    css = client.get("/ui/dashboard/dashboard.css").text

    assert "fixture_unit_count" in dashboard_js
    assert "barcode_slots" in dashboard_js
    assert "enabled" in dashboard_js
    assert "last_seen_at" in dashboard_js
    assert "barcode-slot-list" in card_js
    assert "barcode-slot__status" in card_js
    assert "barcode-slot__time" in card_js
    assert "data-role=\"slot-duration\"" in card_js
    assert "测试时间" in card_js
    assert "formatDuration" in card_js
    assert "started_at_ms" in card_js and "last_ended_at_ms" in card_js
    assert "slotDurationSeconds" in card_js
    assert "setServerClock" in card_js
    assert "resetIdleBaseline" in dashboard_js
    assert "空闲" in card_js and "通过" in card_js and "失败" in card_js and "测试中" in card_js and "取消" in card_js
    assert "在线" in card_js and "离线" in card_js and "禁用" in card_js
    assert "station-toggle" in card_js
    assert ".device-card__body { flex: 0 0 auto; height: 264px; min-height: 264px; overflow: hidden; }" in css
    assert ".barcode-slot-list" in css
    assert "height: 100%" in css
    assert "gap: 4px" in css
    assert "overflow-y: auto" in css
    assert "height: 63px" in css
    assert ".barcode-monitor__empty" not in css
    assert ".status-online" in css
    assert ".status-cancel" in css

def test_station_barcode_slots_follow_fixture_unit_count():
    from py_server import db
    from py_server.services.dashboard import _build_station_barcode_slots

    now_text = "2026/12/18 12:00:00.000"
    now_ts = int(db.parse_ts(now_text).timestamp())
    states = {
        0: {"barcode": "BC-01", "status": "pass", "started_at": "2026/12/18 11:58:00.000", "ended_at": "2026/12/18 11:59:00.000"},
        1: {"barcode": "BC-02", "status": "testing", "started_at": "2026/12/18 11:59:30.000", "ended_at": ""},
        2: {"barcode": "BC-03", "status": "cancel", "started_at": "", "ended_at": "2026/12/18 10:00:00.000"},
    }
    slots = _build_station_barcode_slots(
        states,
        4,
        idle_threshold_seconds=300,
        now_ts=now_ts,
    )
    assert len(slots) == 4
    assert [slot["unit_no"] for slot in slots] == [0, 1, 2, 3]
    assert [slot["barcode"] for slot in slots] == ["BC-01", "BC-02", "", ""]
    assert [slot["test_status"] for slot in slots] == ["pass", "testing", "idle", "idle"]
    assert slots[0]["test_time"] == "2026/12/18 11:59:00.000"
    assert slots[0]["started_at_ms"] < slots[0]["ended_at_ms"]
    assert slots[1]["test_time"] == "2026/12/18 11:59:30.000"
    assert slots[1]["ended_at_ms"] is None
    assert slots[2]["test_status"] == "idle"
    assert slots[2]["last_ended_at"] == "2026/12/18 10:00:00.000"
    assert isinstance(slots[2]["last_ended_at_ms"], int)
    assert slots[3]["test_status"] == "idle"
    assert slots[3]["last_ended_at_ms"] is None


def test_dashboard_threshold_settings_api(client, isolated):
    defaults = client.get("/api/ui/dashboard/settings")
    assert defaults.status_code == 200, defaults.text
    assert defaults.json() == {
        "heartbeat_timeout_seconds": 90,
        "idle_threshold_seconds": 300,
    }
    updated = client.put(
        "/api/ui/dashboard/settings",
        json={"heartbeat_timeout_seconds": 30, "idle_threshold_seconds": 60},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json() == {
        "heartbeat_timeout_seconds": 30,
        "idle_threshold_seconds": 60,
    }
    assert client.get("/api/ui/dashboard/settings").json() == updated.json()


def test_dashboard_card_views_assets(client, isolated):
    card_js = client.get("/ui/dashboard/device-cards.js").text
    charts_js = client.get("/ui/dashboard/charts.js").text
    css = client.get("/ui/dashboard/dashboard.css").text

    assert "今日测试" in card_js and "一次通过" in card_js
    assert "复测通过" in card_js and "今日失败" in card_js
    assert "条码" in card_js and "失败步骤" in card_js
    assert "failure-table__barcode" in card_js
    assert "failure-table__step" in card_js
    assert "今日暂无失败记录" in card_js
    assert 'type: "pie"' in charts_js
    assert "今日暂无测试数据" in charts_js
    assert ".metric-mini-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; }" in css
    assert ".failure-table__scroll" in css
    assert "position: sticky" in css
    assert "top: var(--topbar-height, 68px)" in css
    assert "limit: 7" in card_js
    assert "slice(0, 7)" in card_js


def test_dashboard_card_stats_and_failure_details_are_process_today_scoped(client, seeded_master):
    """设备卡片统计与失败详情按选中工艺的今日数据聚合。"""
    from sqlalchemy import text

    from py_server.repositories.base import with_conn

    for code in ("PROC-001", "PROC-002"):
        synced = client.post("/api/ui/dashboard/devices/process", json={"process_code": code})
        assert synced.status_code == 200, synced.text

    push_result(client, "SCOPE-P1-FAIL", "TEST-01", product="P-1001", result="FAIL", is_final_report=True, test_item="电压")
    push_result(client, "SCOPE-P1-PASS", "TEST-01", product="P-1001", result="PASS", is_final_report=True, test_item="温度")
    push_result(client, "SCOPE-P2-PASS", "TEST-01", product="P-1002", result="PASS", is_final_report=True, test_item="温度")

    live = client.get("/api/ui/dashboard/live").json()
    metrics = {
        row["process_code"]: row["metrics"]
        for row in live["devices"]
        if row["device_id"] == "TEST-01" and row["station_no"] == 0
    }
    assert metrics["PROC-001"]["total"] == 2
    assert metrics["PROC-001"]["first_pass"] == 1
    assert metrics["PROC-001"]["retest_pass"] == 0
    assert metrics["PROC-001"]["fail"] == 1
    assert metrics["PROC-002"]["total"] == 1
    assert metrics["PROC-002"]["first_pass"] == 1
    assert metrics["PROC-002"]["fail"] == 0

    p1 = client.get(
        "/api/ui/stations/TEST-01/0/fail-details",
        params={"process_code": "PROC-001"},
    ).json()
    assert [(row["barcode"], row["failed_step"]) for row in p1] == [("SCOPE-P1-FAIL", "电压")]
    p2 = client.get(
        "/api/ui/stations/TEST-01/0/fail-details",
        params={"process_code": "PROC-002"},
    ).json()
    assert p2 == []

    with with_conn() as conn:
        conn.execute(
            text("UPDATE test_records SET create_time = '2020/01/01 08:00:00.000' WHERE barcode = 'SCOPE-P1-FAIL'")
        )
    assert client.get(
        "/api/ui/stations/TEST-01/0/fail-details",
        params={"process_code": "PROC-001"},
    ).json() == []


def test_statistics_detail_tables_limit_visible_rows_with_internal_scroll(client):
    """统计页全部明细表最多显示 10 行，超出在表体内部滚动。"""
    data_table_js = client.get("/ui/shared/data-table.js").text
    statistics_js = client.get("/ui/dashboard/statistics.js").text
    css = client.get("/ui/shared/theme.css").text

    assert "maxVisibleRows = 0" in data_table_js
    assert "rowCount > visibleRowLimit" in data_table_js
    assert "table-scroll--limited" in data_table_js
    assert "--table-visible-rows" in data_table_js
    assert "DETAIL_TABLE_MAX_VISIBLE_ROWS = 10" in statistics_js
    assert statistics_js.count("maxVisibleRows: DETAIL_TABLE_MAX_VISIBLE_ROWS") == 1
    assert "_renderTable(container, options)" in statistics_js
    assert ".table-scroll--limited" in css
    assert "max-height: calc(" in css
    assert "overflow-y: auto" in css
    assert "position: sticky" in css


def test_statistics_page_uses_minute_range_and_hourly_trend_controls(client):
    """统计页使用分钟级 datetime-local 输入并按后端粒度切换趋势副标题。"""
    html = client.get("/ui/dashboard/").text
    statistics_js = client.get("/ui/dashboard/statistics.js").text
    charts_js = client.get("/ui/dashboard/charts.js").text

    assert 'id="stats-start-date" type="datetime-local" step="60"' in html
    assert 'id="stats-end-date" type="datetime-local" step="60"' in html
    assert 'id="stats-trend-hint"' in html
    assert "T00:00" in statistics_js
    assert "T23:59" in statistics_js
    assert "start: filters.start" in statistics_js
    assert "end: filters.end" in statistics_js
    assert "daily_start_date" not in statistics_js
    assert "hourly_date" not in statistics_js
    assert "每小时总生产、合格与不良数量" in statistics_js
    assert 'stats.trend_granularity === "hour"' in charts_js
    assert "每小时生产数量趋势" in statistics_js
    assert "按小时汇总最终报告" in statistics_js
    assert "每小时合格数量趋势" in statistics_js
    assert "按小时汇总合格最终报告" in statistics_js
    assert "每小时不良数量趋势" in statistics_js
    assert "按小时汇总失败最终报告" in statistics_js
    assert "各设备每小时产量趋势" in statistics_js
    assert "按设备对比每小时产量" in statistics_js
    assert "暂无设备每小时产量数据" in statistics_js
    assert 'const isHourly = stats.trend_granularity === "hour"' in statistics_js
    assert "const trendRows = isHourly ? (stats.hourly || []) : (stats.daily || [])" in statistics_js
    assert "device.hourly" in statistics_js
    assert "device.daily" in statistics_js


def test_statistics_kpi_cards_detail_pies_and_unit_switch(client):
    """统计页 KPI 比率行、0 值过滤、三列总览卡与头部统计维度切换静态断言。"""
    html = client.get("/ui/dashboard/").text
    statistics_js = client.get("/ui/dashboard/statistics.js").text
    charts_js = client.get("/ui/dashboard/charts.js").text
    css = client.get("/ui/dashboard/dashboard.css").text

    # 总览：去掉第 4 张合格率卡，合格/不良率独立成行，hint 只保留说明，零产量显示 --。
    assert "target_yield" not in statistics_js
    assert "目标 ${formatPercent(target)}" not in statistics_js
    assert "function yieldRateText(metrics)" in statistics_js
    assert "function failRateText(metrics)" in statistics_js
    assert 'if (!Number(metrics?.production || 0)) return "--";' in statistics_js
    assert "合格率 ${escapeHtml(yieldRateText(metrics))} ·" not in statistics_js
    assert "不合格率 ${escapeHtml(failRateText(metrics))} ·" not in statistics_js
    assert 'class="kpi-card__rate"' in statistics_js
    assert 'class="kpi-card__rate-label">合格率</span>' in statistics_js
    assert 'class="kpi-card__rate-label">不合格率</span>' in statistics_js
    assert '<strong class="text-success">${escapeHtml(yieldRateText(metrics))}</strong>' in statistics_js
    assert '<strong class="text-danger">${escapeHtml(failRateText(metrics))}</strong>' in statistics_js
    assert '<span class="kpi-card__hint">通过最终报告 · 查看详情</span>' in statistics_js
    assert '<span class="kpi-card__hint">失败最终报告 · 查看详情</span>' in statistics_js
    assert ".kpi-card__rate" in css
    assert ".kpi-card__rate strong" in css

    # 饼图与横向柱状图过滤 0 值项；时间趋势图不套用该过滤。
    assert "function positiveChartItems(labels, values)" in charts_js
    assert "value: Number(values[index] || 0)" in charts_js
    assert ".filter((item) => item.value > 0)" in charts_js
    assert charts_js.count("const items = positiveChartItems(labels, values);") == 2
    assert "function renderLineChart" in charts_js and "positiveChartItems" in charts_js.split("function renderLineChart")[0]

    # 总览 KPI 三列，详情页仍沿用 .stats-kpi-grid 的四列布局。
    assert 'id="stats-kpis" class="stats-kpi-grid stats-kpi-grid--3"' in html
    assert ".stats-kpi-grid--3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }" in css
    assert css.index(".stats-kpi-grid--3") < css.index("@media (max-width: 1100px)")

    # 详情子页统一采用两列图表布局，旧的平级详情不再存在。
    assert "DETAIL_TITLES" not in statistics_js
    assert "detail-chart-grid detail-chart-grid--3" not in statistics_js
    assert ".detail-chart-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; min-width: 0; }" in css
    for chart_id in (
        "#detail-chart-production-pie",
        "#detail-chart-pass-pie",
    ):
        assert chart_id in statistics_js
    for text in (
        "暂无工位产量数据",
        "暂无工位合格数据",
    ):
        assert text in statistics_js, text

    # 统计页头部统计维度切换控件（设备/工位短标签）。
    assert 'id="stats-unit-switch"' in html
    assert "统计维度" in html
    assert 'data-stats-unit="device"' in html
    assert 'data-stats-unit="station"' in html
    assert "设备级" not in html and "工位级" not in html
    assert 'data-stats-unit="device" aria-pressed="true">设备</button>' in html
    assert 'data-stats-unit="station" aria-pressed="false">工位</button>' in html
    head_html = html[html.index('<div class="statistics-head">'):html.index('<div class="stats-toolbar surface">')]
    toolbar_html = html[html.index('<div class="stats-toolbar surface">'):html.index('<div id="stats-overview">')]
    assert 'class="statistics-head__actions"' in head_html
    assert 'id="stats-unit-switch"' in head_html
    assert "统计维度" in head_html
    assert head_html.index("统计维度") < head_html.index('id="stats-unit-switch"')
    assert 'id="stats-unit-switch"' not in toolbar_html
    assert 'id="stats-device-select-label"' in html
    assert 'id="stats-device-ranking-title"' in html
    assert 'id="stats-device-ranking-subtitle"' in html
    assert ".unit-switch" in css
    assert ".statistics-head__actions" in css
    assert ".unit-switch__btn.active" in css
    assert "data-stats-unit" in statistics_js
    assert "options.stations" in statistics_js
    assert "value: `${item.device_code}|${item.station_no}`" in statistics_js
    assert "unit: filters.unit" in statistics_js
    assert "station_no: filters.station_no" in statistics_js
    assert "_stationMode" in statistics_js
    assert "station_label" in statistics_js

    # 工位级文案与数据源切换，同时保留设备级文案兼容。
    for text in (
        "工位产量排行",
        "各工位每小时产量趋势",
        "按工位对比每小时产量",
        "暂无工位每小时产量数据",
        "涉及工位",
        "各设备每小时产量趋势",
        "按设备对比每小时产量",
        "暂无设备每小时产量数据",
    ):
        assert text in statistics_js, text

    assert "stats.stations" in statistics_js
    assert "stats.failure_by_station" in statistics_js
    assert "stats.station_production_rows" in statistics_js
    assert "stats.stations" in charts_js
    assert "暂无工位产量数据" in charts_js
    assert "station_label" in charts_js
    assert "暂无设备产量数据" in charts_js

    # 不良原因页签只保留全局原因排行、占比和统计表；旧设备/工位交叉图已清理。
    assert "renderStackedBarChart" in statistics_js
    assert "export function renderStackedBarChart" in charts_js
    assert 'stack: "total"' in charts_js
    assert "percent: true" in statistics_js
    for removed in (
        "detail-chart-failures-device",
        "detail-chart-failures-reason-share",
        "detail-chart-failures-reason-distribution",
        "detail-chart-fail-unit-reason-share",
        "detail-chart-fail-unit-reason-distribution",
        "failure_reason_by_device",
        "failure_reason_by_station",
    ):
        assert removed not in statistics_js, removed
    for text in (
        "不同设备的各不良原因占比",
        "不同工位的各不良原因占比",
        "各不良原因在各设备上的分布",
        "各不良原因在各工位上的分布",
    ):
        assert text not in statistics_js, text


def test_statistics_information_architecture_parent_details_and_tabs(client):
    """总览构成分组、三个父详情页、子页签与统一入口映射。"""
    html = client.get("/ui/dashboard/").text
    statistics_js = client.get("/ui/dashboard/statistics.js").text.replace("\r\n", "\n").replace("\r", "\n")
    charts_js = client.get("/ui/dashboard/charts.js").text.replace("\r\n", "\n").replace("\r", "\n")
    css = client.get("/ui/dashboard/dashboard.css").text

    # 总览只有 3 张 KPI 和 2 个构成分组；生产构成只保留设备/工位产量排行柱图。
    assert 'id="stats-kpis" class="stats-kpi-grid stats-kpi-grid--3"' in html
    assert "生产构成 · 总生产数" in html
    assert "不良构成 · 失败步骤" in html
    assert html.count('class="surface chart-panel stats-composition-card"') == 2
    assert 'class="stats-composition-grid"' in html
    assert "composition-switch" not in html
    assert "data-composition-mode" not in html
    assert "data-composition-panel" not in html
    assert "chart-product-pie" not in html
    assert "产品型号产量占比" not in html
    assert html.count('id="chart-device-bar"') == 1
    assert html.count('data-open-detail="production" data-detail-tab="units"') == 1
    assert 'data-open-detail="production" data-detail-tab="products"' not in html
    assert '<h4 id="stats-device-ranking-title">设备产量排行</h4>' in html
    assert '<p id="stats-device-ranking-subtitle">按设备最终报告产量统计</p>' in html
    assert "按失败步骤计数" in html
    assert "单条不良报告可能有多个失败步骤" in html
    assert 'id="chart-failure-bar"' in html
    assert 'data-open-detail="fail" data-detail-tab="reasons"' in html
    assert 'class="stats-chart-grid"' not in html
    assert 'data-open-detail="products"' not in html
    assert 'data-open-detail="devices"' not in html
    assert 'data-open-detail="failures"' not in html
    assert ".stats-composition-grid" in css
    assert ".stats-composition-card" in css
    assert ".composition-switch" not in css
    assert ".composition-view" not in css
    assert ".composition-panel" not in css
    assert ".stats-composition-grid { grid-template-columns: 1fr; }" in css
    assert ".detail-chart-grid { grid-template-columns: minmax(0, 1fr); }" in css

    # 统一路由状态与总览入口映射；总览只渲染排行、不良原因和趋势。
    assert "this.route = { parent: null, tab: null }" in statistics_js
    assert '_showDetail(parent, tab = "overview")' in statistics_js
    assert "this.route = { parent, tab: nextTab }" in statistics_js
    assert "const tabs = DETAIL_CONFIGS[this.route.parent]?.tabs || [];" in statistics_js
    assert "this._showDetail(this.route.parent, tab)" in statistics_js
    assert "this._openDetailTrigger(trigger)" in statistics_js
    assert "event.target.closest('[role=\"button\"][data-open-detail]')" in statistics_js
    assert statistics_js.count('this.root.addEventListener("click"') == 1
    assert statistics_js.count('this.root.addEventListener("keydown"') == 1
    assert 'data-open-detail="production" data-detail-tab="overview"' in statistics_js
    assert 'data-open-detail="pass" data-detail-tab="overview"' in statistics_js
    assert 'data-open-detail="fail" data-detail-tab="overview"' in statistics_js
    assert "deviceBar: this.elements.charts.deviceBar" in statistics_js
    assert "failureBar: this.elements.charts.failureBar" in statistics_js
    assert "trend: this.elements.charts.trend" in statistics_js
    for removed in (
        "compositionMode",
        "_setCompositionMode",
        "_syncCompositionUI",
        "compositionModeButtons",
        "compositionPanels",
        "data-composition-mode",
        "chart-product-pie",
        "productPie",
    ):
        assert removed not in statistics_js, removed
    assert "productPie" not in charts_js
    assert "renderPieChart(elements.productPie" not in charts_js
    assert "stationMode ? \"工位产量排行\" : \"设备产量排行\"" in statistics_js
    assert '? "按工位最终报告产量统计"' in statistics_js
    assert ': "按设备最终报告产量统计"' in statistics_js

    # 三个父详情页及各自子页签。
    assert '''production: {
    title: "总生产数详情",
    tabs: ["overview", "products", "units", "records"],
  },''' in statistics_js
    assert '''pass: {
    title: "合格数量详情",
    tabs: ["overview", "products", "units", "records"],
  },''' in statistics_js
    assert '''fail: {
    title: "不良数量详情",
    tabs: ["overview", "reasons", "multidim", "records"],
  },''' in statistics_js
    for text in (
        "返回生产总览",
        "detail-tabs",
        "role=\"tab\"",
        "aria-selected",
        "总览",
        "按产品型号",
        "按设备",
        "按工位",
        "按不良原因",
        "多维分析",
        "生产明细",
        "合格明细",
        "不良记录",
    ):
        assert text in statistics_js, text
    assert 'role="tablist"' in statistics_js
    assert 'role="tab"' in statistics_js
    assert ".detail-tabs" in css
    assert "flex-wrap: wrap" in css

    # 总生产数详情的产品型号、设备/工位两套图表、趋势和聚合表全部保留。
    assert '"production:products": () => this._renderProductionProducts(stats)' in statistics_js
    assert '"production:units": () => this._renderProductionUnits(stats)' in statistics_js
    for chart_id in (
        "detail-chart-production-product",
        "detail-chart-production-product-pie",
        "detail-chart-production-device",
        "detail-chart-production-pie",
        "detail-chart-devices-trend",
    ):
        assert chart_id in statistics_js
    assert "renderPieChart" in charts_js
    assert "stats.production_rows" in statistics_js
    assert "stats.station_production_rows" in statistics_js

    # 生产与合格明细使用设备/工位 × 产品型号聚合表，不展示条码级列表。
    assert '"production:records": () => this._renderProductionRecords(stats)' in statistics_js
    assert '"pass:records": () => this._renderPassRecords(stats)' in statistics_js
    assert 'this._renderAggregateRows(container, stats, stationMode, "production", "总生产数明细")' in statistics_js
    assert 'this._renderAggregateRows(container, stats, stationMode, "pass", "合格明细")' in statistics_js
    assert "生产明细" in statistics_js
    assert "合格明细" in statistics_js

    # 不良详情总览口径不变；旧按设备/工位、按产品型号两个页签及死代码已移除。
    assert 'label: "不良总数"' in statistics_js
    assert 'label: "失败步骤次数"' in statistics_js
    assert "stats.failures || []" in statistics_js
    assert "_failureStepsTotal(stats)" in statistics_js
    assert "按失败步骤计数，单条不良报告可能有多个失败步骤" in statistics_js
    assert "detail-note" in statistics_js
    assert ".detail-note" in css
    for removed in (
        '"fail:units"',
        '"fail:products"',
        "_renderFailUnits",
        "_renderFailProducts",
        "detail-chart-fail-device",
        "detail-chart-fail-pie",
        "detail-chart-fail-product",
        "detail-chart-fail-product-pie",
    ):
        assert removed not in statistics_js, removed
    assert "detail-chart-pass-product-pie" in statistics_js

    # 多维分析页：六维选择、维度值过滤、四个图表、全量组合表和 CSV。
    for dimension in (
        '"component"',
        '"device"',
        '"station"',
        '"fixture"',
        '"fixture_unit"',
        '"program"',
    ):
        assert dimension in statistics_js
    for text in (
        "组件/产品型号",
        "治具测试单元",
        "分析维度",
        "选择维度是分组；选择值是限制该维度参与组合的值，不会改变顶部全局筛选",
        "同一维度多值为 OR，跨维度为 AND",
    ):
        assert text in statistics_js, text
    assert 'this._stationMode(this.stats) ? "station" : "device"' in statistics_js
    assert "data-multidim-dimension" in statistics_js
    assert "data-multidim-value" in statistics_js
    assert "data-multidim-all" in statistics_js
    assert "api.post(\"/api/ui/dashboard/statistics/multidim\"" in statistics_js
    assert "requestId !== state.requestId" in statistics_js
    for chart_id in (
        "detail-chart-multidim-bar",
        "detail-chart-multidim-pie",
        "detail-chart-multidim-reason-share",
        "detail-chart-multidim-reason-distribution",
    ):
        assert chart_id in statistics_js
    assert "各组合不良数量排行" in statistics_js
    assert "各组合不良数量占不良总数比率" in statistics_js
    assert "各组合的各不良原因占比" in statistics_js
    assert "各不良原因在各组合上的分布" in statistics_js
    assert "_failureMultidimChartGroups(data)" in statistics_js
    assert "groups.slice(0, 10)" in statistics_js
    assert 'label: "其他"' in statistics_js
    assert "const rows = (data.groups || []).map((group) => ({" in statistics_js
    assert 'label: "组合标签"' in statistics_js
    assert 'label: "失败报告数"' in statistics_js
    assert 'label: "失败步骤次数"' in statistics_js
    assert 'filename: "不良多维分析"' in statistics_js
    assert "downloadCsv" in client.get("/ui/shared/data-table.js").text
    assert "max-height: 156px" in css
    assert ".multidim-controls-panel" in css
    assert ".multidim-state--error" in css
