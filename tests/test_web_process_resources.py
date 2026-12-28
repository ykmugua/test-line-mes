"""原生工艺与资源页面、离线资源与程序版本接口测试。"""

from __future__ import annotations

from tests.helpers import make_7z


def _device_station_rows(device_code: str) -> list[tuple[int, bool]]:
    from sqlalchemy import select

    from py_server import engine as eg
    from py_server.repositories.base import with_read_conn

    with with_read_conn() as conn:
        rows = conn.execute(
            select(
                eg.device_station_states.c.station_no,
                eg.device_station_states.c.enabled,
            )
            .join(eg.devices, eg.devices.c.id == eg.device_station_states.c.device_id)
            .where(eg.devices.c.device_code == device_code)
            .order_by(eg.device_station_states.c.station_no)
        ).fetchall()
    return [(int(row[0]), bool(row[1])) for row in rows]


def _fixture_testunit_rows(fixture_code: str) -> list[tuple[int, bool]]:
    from sqlalchemy import select

    from py_server import engine as eg
    from py_server.repositories.base import with_read_conn

    with with_read_conn() as conn:
        rows = conn.execute(
            select(
                eg.fixture_testunit_states.c.fixture_unit_no,
                eg.fixture_testunit_states.c.enabled,
            )
            .join(eg.fixtures, eg.fixtures.c.id == eg.fixture_testunit_states.c.fixture_id)
            .where(eg.fixtures.c.fixture_code == fixture_code)
            .order_by(eg.fixture_testunit_states.c.fixture_unit_no)
        ).fetchall()
    return [(int(row[0]), bool(row[1])) for row in rows]


def test_program_master_save_preserves_versions_and_patch_delete(client):
    created = client.post(
        "/api/ui/programs",
        data={
            "program_code": "PROG-KEEP",
            "program_name": "保留版本",
            "enabled": "true",
            "remark": "",
        },
    )
    assert created.status_code == 200, created.text

    published = client.post(
        "/api/ui/program-versions",
        data={
            "program_code": "PROG-KEEP",
            "program_version": "v1.0.0",
            "version_description": "首版",
            "enabled": "false",
        },
        files={"file": ("fw.7z", make_7z({"payload.txt": b"payload"}), "application/x-7z-compressed")},
    )
    assert published.status_code == 200, published.text

    master = client.get("/api/ui/master").json()
    version = next(item for item in master["program_versions"] if item["program_code"] == "PROG-KEEP")
    assert len(version["manifest_hash"]) == 64
    assert version["manifest_hash"] == version["manifest_hash"].upper()
    assert version["file_count"] == 1
    assert int(version["enabled"]) == 0

    updated_programs = [dict(item) for item in master["programs"]]
    for item in updated_programs:
        if item["program_code"] == "PROG-KEEP":
            item["program_name"] = "保留版本改名"
    saved = client.post("/api/ui/master/programs", json={"rows": updated_programs})
    assert saved.status_code == 200, saved.text

    after_save = client.get("/api/ui/master").json()
    program = next(item for item in after_save["programs"] if item["program_code"] == "PROG-KEEP")
    assert program["program_name"] == "保留版本改名"
    preserved = next(item for item in after_save["program_versions"] if item["program_code"] == "PROG-KEEP")
    assert preserved["manifest_hash"] == version["manifest_hash"]
    assert preserved["file_count"] == 1
    assert preserved["program_version"] == "v1.0.0"
    assert int(preserved["enabled"]) == 0

    patched = client.patch(
        f"/api/ui/program-versions/{preserved['id']}",
        json={"version_description": "更新说明", "enabled": True},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["version_description"] == "更新说明"
    assert int(patched.json()["enabled"]) == 1

    deleted = client.delete(f"/api/ui/program-version/{preserved['id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True

    final = client.get("/api/ui/master").json()
    assert not any(item["program_code"] == "PROG-KEEP" for item in final["programs"])
    assert not any(item["id"] == preserved["id"] for item in final["program_versions"])

def test_web_process_resources_page_and_assets_are_served_offline(client):
    page = client.get("/ui/process-resources/")
    assert page.status_code == 200
    assert "工艺与资源" in page.text
    assert "/ui/process-resources/process-resources.js" in page.text
    assert "cdn.jsdelivr.net" not in page.text
    assert 'id="resource-view"' in page.text
    assert 'class="resource-nav"' in page.text
    assert 'id="stat-processes"' not in page.text
    assert 'class="resource-tab__count"' not in page.text
    assert 'class="resources-hero"' not in page.text
    assert 'data-resource-tab="processes"' in page.text
    assert 'data-resource-tab="programs"' in page.text
    assert 'href="/ui/dashboard/"' in page.text
    assert 'href="/ui/product-query/"' in page.text
    assert 'href="/ui/variables/"' in page.text

    for asset in (
        "/ui/process-resources/process-resources.css",
        "/ui/process-resources/process-resources.js",
        "/ui/process-resources/resource-store.js",
        "/ui/process-resources/shared.js",
        "/ui/process-resources/simple-views.js",
        "/ui/process-resources/processes-view.js",
        "/ui/process-resources/programs-view.js",
        "/ui/shared/theme.css",
        "/ui/shared/api.js",
        "/ui/shared/account.js",
        "/ui/shared/modal.js",
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset


    css = client.get("/ui/process-resources/process-resources.css").text
    assert "primary-soft" not in css
    assert "#e8f0ff" not in css
    assert "--resource-accent-input: #2563eb" in css
    assert "--resource-accent-list: #17212b" in css
    assert "--resource-accent-detail: #0f8b7a" in css
    assert "background: #f1f5f9" in css
    assert ".resource-tab.active { color: var(--primary); background: #fff;" in css
    assert "position: sticky" in css
    assert "top: var(--topbar-height, 68px)" in css
    assert "grid-template-columns: repeat(4, minmax(0, 1fr))" in css


def test_process_resources_master_roundtrip(client):
    assert client.post(
        "/api/ui/master/devices",
        json={"rows": [{
            "device_id": "DM-1",
            "device_name": "测试设备",
            "device_model": "DM-1",
            "station_count": 2,
            "enabled": True,
            "remark": "",
        }]},
    ).status_code == 200
    assert client.post(
        "/api/ui/master/steps",
        json={"rows": [{"step_no": "S1", "step_name": "测试工序", "enabled": True, "remark": ""}]},
    ).status_code == 200
    assert client.post(
        "/api/ui/master/components",
        json={"rows": [{"component_code": "C1", "component_name": "测试组件", "enabled": True, "remark": ""}]},
    ).status_code == 200
    assert client.post(
        "/api/ui/master/processes",
        json={"rows": [{"process_code": "P1", "process_name": "测试工艺", "enabled": True, "remark": ""}]},
    ).status_code == 200
    assert client.post(
        "/api/ui/master/process_routes",
        json={"rows": [{"process_code": "P1", "sequence_no": 1, "step_no": "S1", "remark": "首站"}]},
    ).status_code == 200

    assert client.post(
        "/api/ui/programs",
        data={"program_code": "PRG1", "program_name": "测试程序", "enabled": "true", "remark": ""},
    ).status_code == 200
    published = client.post(
        "/api/ui/program-versions",
        data={
            "program_code": "PRG1",
            "program_version": "v1.0.0",
            "version_description": "首版",
            "enabled": "true",
        },
        files={"file": ("fw.7z", make_7z({"main.py": b"print('ok')"}), "application/x-7z-compressed")},
    )
    assert published.status_code == 200, published.text
    master = client.get("/api/ui/master").json()
    version_id = next(item["id"] for item in master["program_versions"] if item["program_code"] == "PRG1")
    plan = client.post(
        f"/api/ui/program-versions/{version_id}/plans",
        json={"program_plan_name": "PLAN-A"},
    )
    assert plan.status_code == 200, plan.text
    plan_id = int(plan.json()["id"])
    component_id = int(next(item["id"] for item in master["components"] if item["component_code"] == "C1"))

    saved = client.post(
        "/api/ui/master/process_step_configuration",
        json={"rows": [{
            "process_code": "P1",
            "step_no": "S1",
            "tray_models": ["TM-1"],
            "device_models": [{
                "device_model": "DM-1",
                "station_fixtures": [
                    {"station_no": 0, "fixture_model": "NB-1"},
                    {"station_no": 1, "fixture_model": "NB-2"},
                ],
                "program_bindings": [{
                    "component_id": component_id,
                    "program_plan_id": plan_id,
                }],
            }],
        }]},
    )
    assert saved.status_code == 200, saved.text

    master = client.get("/api/ui/master").json()
    assert "process_step_resources" not in master
    process = next(item for item in master["processes"] if item["process_code"] == "P1")
    assert "component_no" not in process
    assert process["available_component_codes"] == ["C1"]
    route = next(item for item in master["process_routes"] if item["process_code"] == "P1")
    assert route["remark"] == "首站"
    assert master["process_step_tray_models"] == [{
        "id": master["process_step_tray_models"][0]["id"],
        "route_step_id": route["id"],
        "tray_model": "TM-1",
        "process_code": "P1",
        "step_no": "S1",
        "sequence_no": 1,
    }]
    model = master["process_step_device_models"][0]
    assert model["process_code"] == "P1"
    assert model["step_no"] == "S1"
    assert model["device_model"] == "DM-1"
    stations = [(row["station_no"], row["fixture_model"]) for row in master["process_step_station_fixtures"]]
    assert stations == [(0, "NB-1"), (1, "NB-2")]
    binding = master["process_step_program_bindings"][0]
    assert binding["component_id"] == component_id
    assert binding["component_code"] == "C1"
    assert binding["program_plan_id"] == plan_id
    assert binding["program_code"] == "PRG1"
    assert binding["program_version"] == "v1.0.0"
    assert binding["program_plan_name"] == "PLAN-A"

    invalid = client.post(
        "/api/ui/master/process_step_configuration",
        json={"rows": [{
            "process_code": "P1",
            "step_no": "S1",
            "tray_models": ["TM-1"],
            "device_models": [{
                "device_model": "DM-1",
                "station_fixtures": [{"station_no": 2, "fixture_model": "NB-1"}],
                "program_bindings": [],
            }],
        }]},
    )
    assert invalid.status_code == 400
    assert "超出该型号最大工位数 2" in invalid.json()["detail"]

def test_device_master_materializes_station_rows_and_persists_toggles(client):
    saved = client.post(
        "/api/ui/master/devices",
        json={"rows": [{
            "device_id": "D-STATION",
            "device_name": "工位测试设备",
            "device_model": "DM-STATION",
            "station_count": 2,
            "enabled": True,
            "remark": "",
        }]},
    )
    assert saved.status_code == 200, saved.text

    master = client.get("/api/ui/master").json()
    device = next(item for item in master["devices"] if item["device_id"] == "D-STATION")
    assert device["station_states"] == [
        {"station_no": 0, "enabled": True},
        {"station_no": 1, "enabled": True},
    ]
    assert _device_station_rows("D-STATION") == [(0, True), (1, True)]

    disabled = client.patch(
        "/api/ui/stations/D-STATION/1/enabled",
        json={"enabled": False},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["enabled"] is False
    assert disabled.json()["status"] == "禁用"

    master = client.get("/api/ui/master").json()
    device = next(item for item in master["devices"] if item["device_id"] == "D-STATION")
    assert device["enabled"] is True
    assert device["station_states"] == [
        {"station_no": 0, "enabled": True},
        {"station_no": 1, "enabled": False},
    ]
    assert _device_station_rows("D-STATION") == [(0, True), (1, False)]

    device_disabled = client.patch(
        "/api/ui/master/devices/enabled",
        json={"record_id": "D-STATION", "enabled": False},
    )
    assert device_disabled.status_code == 200, device_disabled.text
    effective = client.get("/api/ui/stations/D-STATION/0/status")
    assert effective.status_code == 200, effective.text
    assert effective.json()["enabled"] is False
    assert effective.json()["status"] == "禁用"

    master = client.get("/api/ui/master").json()
    device = next(item for item in master["devices"] if item["device_id"] == "D-STATION")
    assert device["enabled"] is False
    assert device["station_states"] == [
        {"station_no": 0, "enabled": True},
        {"station_no": 1, "enabled": False},
    ]

    resized = client.post(
        "/api/ui/master/devices",
        json={"rows": [{
            "device_id": "D-STATION",
            "device_name": "工位测试设备",
            "device_model": "DM-STATION",
            "station_count": 3,
            "enabled": True,
            "remark": "",
        }]},
    )
    assert resized.status_code == 200, resized.text
    master = client.get("/api/ui/master").json()
    device = next(item for item in master["devices"] if item["device_id"] == "D-STATION")
    assert device["station_states"] == [
        {"station_no": 0, "enabled": True},
        {"station_no": 1, "enabled": False},
        {"station_no": 2, "enabled": True},
    ]
    assert _device_station_rows("D-STATION") == [(0, True), (1, False), (2, True)]

    shrunk = client.post(
        "/api/ui/master/devices",
        json={"rows": [{
            "device_id": "D-STATION",
            "device_name": "工位测试设备",
            "device_model": "DM-STATION",
            "station_count": 1,
            "enabled": True,
            "remark": "",
        }]},
    )
    assert shrunk.status_code == 200, shrunk.text
    assert _device_station_rows("D-STATION") == [(0, True)]
    master = client.get("/api/ui/master").json()
    device = next(item for item in master["devices"] if item["device_id"] == "D-STATION")
    assert device["station_states"] == [{"station_no": 0, "enabled": True}]

    regrown = client.post(
        "/api/ui/master/devices",
        json={"rows": [{
            "device_id": "D-STATION",
            "device_name": "工位测试设备",
            "device_model": "DM-STATION",
            "station_count": 2,
            "enabled": True,
            "remark": "",
        }]},
    )
    assert regrown.status_code == 200, regrown.text
    assert _device_station_rows("D-STATION") == [(0, True), (1, True)]


def test_fixture_master_materializes_testunit_rows_and_persists_toggles(client):
    saved = client.post(
        "/api/ui/master/fixtures",
        json={"rows": [{
            "fixture_code": "F-UNIT",
            "fixture_name": "单元测试治具",
            "fixture_number": "0001",
            "fixture_model": "FM-UNIT",
            "unit_count": 2,
            "enabled": True,
            "remark": "",
        }]},
    )
    assert saved.status_code == 200, saved.text

    master = client.get("/api/ui/master").json()
    fixture = next(item for item in master["fixtures"] if item["fixture_code"] == "F-UNIT")
    assert fixture["testunit_states"] == [
        {
            "fixture_unit_no": 0,
            "enabled": True,
            "usage_count": 0,
            "max_usage_count": None,
            "usage_limit_reached": False,
        },
        {
            "fixture_unit_no": 1,
            "enabled": True,
            "usage_count": 0,
            "max_usage_count": None,
            "usage_limit_reached": False,
        },
    ]
    assert _fixture_testunit_rows("F-UNIT") == [(0, True), (1, True)]

    disabled = client.patch(
        "/api/ui/fixtures/F-UNIT/testunits/1/enabled",
        json={"enabled": False},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["enabled"] is False
    assert disabled.json()["testunit_enabled"] is False
    assert _fixture_testunit_rows("F-UNIT") == [(0, True), (1, False)]

    limited = client.patch(
        "/api/ui/fixtures/F-UNIT/testunits/1/usage-limit",
        json={"max_usage_count": 5},
    )
    assert limited.status_code == 200, limited.text
    assert limited.json()["max_usage_count"] == 5
    assert limited.json()["usage_count"] == 0
    assert limited.json()["usage_limit_reached"] is False

    from py_server.repositories import fixture_testunit_repo, master_data_repo
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        fixture_row = next(
            item for item in master_data_repo.list_fixtures(conn)
            if item["fixture_code"] == "F-UNIT"
        )
        fixture_testunit_repo.increment_usage(conn, int(fixture_row["id"]), 1, delta=3)

    master = client.get("/api/ui/master").json()
    fixture = next(item for item in master["fixtures"] if item["fixture_code"] == "F-UNIT")
    unit2 = next(item for item in fixture["testunit_states"] if item["fixture_unit_no"] == 1)
    assert unit2["usage_count"] == 3
    assert unit2["max_usage_count"] == 5
    assert unit2["usage_limit_reached"] is False

    shrunk = client.post(
        "/api/ui/master/fixtures",
        json={"rows": [{
            "fixture_code": "F-UNIT",
            "fixture_name": "单元测试治具",
            "fixture_number": "0001",
            "fixture_model": "FM-UNIT",
            "unit_count": 1,
            "enabled": True,
            "remark": "",
        }]},
    )
    assert shrunk.status_code == 200, shrunk.text
    assert _fixture_testunit_rows("F-UNIT") == [(0, True)]
    master = client.get("/api/ui/master").json()
    fixture = next(item for item in master["fixtures"] if item["fixture_code"] == "F-UNIT")
    assert fixture["testunit_states"] == [{
        "fixture_unit_no": 0,
        "enabled": True,
        "usage_count": 0,
        "max_usage_count": None,
        "usage_limit_reached": False,
    }]

    regrown = client.post(
        "/api/ui/master/fixtures",
        json={"rows": [{
            "fixture_code": "F-UNIT",
            "fixture_name": "单元测试治具",
            "fixture_number": "0001",
            "fixture_model": "FM-UNIT",
            "unit_count": 3,
            "enabled": True,
            "remark": "",
        }]},
    )
    assert regrown.status_code == 200, regrown.text
    assert _fixture_testunit_rows("F-UNIT") == [(0, True), (1, True), (2, True)]
    master = client.get("/api/ui/master").json()
    fixture = next(item for item in master["fixtures"] if item["fixture_code"] == "F-UNIT")
    unit2 = next(item for item in fixture["testunit_states"] if item["fixture_unit_no"] == 2)
    assert unit2["usage_count"] == 0
    assert unit2["max_usage_count"] is None
    assert unit2["usage_limit_reached"] is False


def test_master_enabled_patch_updates_all_resource_types(client):
    resources = {
        "steps": (
            "step_no",
            {"step_no": "S-TOGGLE", "step_name": "切换工序", "enabled": True, "remark": ""},
        ),
        "components": (
            "component_code",
            {"component_code": "C-TOGGLE", "component_name": "切换组件", "enabled": True, "remark": ""},
        ),
        "devices": (
            "device_id",
            {"device_id": "D-TOGGLE", "device_name": "切换设备", "device_model": "DM", "enabled": True, "remark": ""},
        ),
        "fixtures": (
            "fixture_code",
            {
                "fixture_code": "F-TOGGLE",
                "fixture_name": "切换治具",
                "fixture_number": "1",
                "fixture_model": "NBM",
                "unit_count": 1,
                "enabled": True,
                "remark": "",
            },
        ),
        "trays": (
            "traycode",
            {"traycode": "T-TOGGLE", "tray_name": "切换载具", "tray_model": "TM", "capacity": 1, "enabled": True, "remark": ""},
        ),
        "programs": (
            "program_code",
            {"program_code": "P-TOGGLE", "program_name": "切换程序", "enabled": True, "remark": ""},
        ),
        "processes": (
            "process_code",
            {"process_code": "PR-TOGGLE", "process_name": "切换工艺", "enabled": True, "remark": ""},
        ),
    }
    for key, (id_field, row) in resources.items():
        saved = client.post(f"/api/ui/master/{key}", json={"rows": [row]})
        assert saved.status_code == 200, (key, saved.text)
        toggled = client.patch(
            f"/api/ui/master/{key}/enabled",
            json={"record_id": row[id_field], "enabled": False},
        )
        assert toggled.status_code == 200, (key, toggled.text)
        assert toggled.json()["enabled"] is False

    master = client.get("/api/ui/master").json()
    for key, (id_field, row) in resources.items():
        item = next(item for item in master[key] if item[id_field] == row[id_field])
        assert item["enabled"] is False, key

    missing = client.patch(
        "/api/ui/master/steps/enabled",
        json={"record_id": "NO-SUCH-STEP", "enabled": False},
    )
    assert missing.status_code == 404


def test_process_resources_ui_uses_status_toggles_and_defaults_new_rows_enabled(client):
    simple_js = client.get("/ui/process-resources/simple-views.js").text
    processes_js = client.get("/ui/process-resources/processes-view.js").text
    programs_js = client.get("/ui/process-resources/programs-view.js").text
    shared_js = client.get("/ui/process-resources/shared.js").text
    store_js = client.get("/ui/process-resources/resource-store.js").text

    assert 'data-create-field="enabled"' not in simple_js
    assert 'data-process-create-field="enabled"' not in processes_js
    assert "new-program-enabled" not in programs_js
    assert "new-version-enabled" not in programs_js
    assert "renderStatusToggle" in simple_js
    assert 'label: "载具载荷"' in simple_js
    assert "renderStatusToggle" in processes_js
    assert "renderStatusToggle" in programs_js
    for key in (
        "process_step_device_models",
        "process_step_station_fixtures",
        "process_step_program_bindings",
        "process_step_tray_models",
    ):
        assert f'"{key}"' in store_js
    assert "process_step_resources" not in store_js
    assert "component_no" not in processes_js
    assert "process_step_resources" not in processes_js
    assert "station_fixtures_json" not in processes_js
    assert "tray_models_json" not in processes_js
    assert "data-binding-availability" in processes_js
    assert "data-component-binding-status" in processes_js
    assert "data-step-binding-status" in processes_js
    assert "data-device-model-card" in processes_js
    assert "data-add-device-model" in processes_js
    assert "data-add-program-binding" in processes_js
    assert "data-binding-field" in processes_js
    assert "program_plan_id" in processes_js
    assert "component_id" in processes_js
    assert "process_step_configuration" in processes_js
    assert "configuredComponentIds" in processes_js
    assert "当前工艺尚未配置组件程序绑定" in processes_js
    assert "data-select-tray-models" in processes_js
    assert "data-tray-modal-confirm" in processes_js
    assert "tray-model-options" in processes_js
    assert "openModal" in processes_js
    assert 'renderMultiSelectHtml("tray-models"' not in processes_js
    assert "允许载具型号" in processes_js
    assert "绑定载具" not in processes_js
    assert "data-status-toggle" in shared_js
    assert "data-process-select" not in processes_js
    assert "data-program-select" not in programs_js
    assert 'class="data-table resource-table process-table data-table--selectable"' in processes_js
    assert 'class="data-table resource-table program-table data-table--selectable"' in programs_js
    assert "data-detail-placeholder" in processes_js
    assert "data-detail-placeholder" in programs_js
    assert 'class="resource-table-input resource-table-input--code"' in programs_js
    assert 'readonly aria-label="程序号"' in programs_js
    version_field_order = [
        "new-version-program",
        "new-version-no",
        "new-version-bump",
        "new-version-description",
        "new-version-file",
        "create-version-submit",
    ]
    positions = [programs_js.index(f'id="{field_id}"') for field_id in version_field_order]
    assert positions == sorted(positions)
    assert 'name="new-version-bump"' not in programs_js
    assert "主版本 (MAJOR)" in programs_js
    assert "次版本 (MINOR)" in programs_js
    assert "修订版本 (PATCH)" in programs_js
    assert programs_js.count('class="file-upload-card" data-file-upload') == 1
    assert 'data-file-dropzone' in programs_js
    assert "data-file-clear" in programs_js
    assert 'card.addEventListener("drop"' in programs_js

    css = client.get("/ui/process-resources/process-resources.css").text
    assert ".resource-version-row--meta" in css
    assert ".resource-version-row--files {" in css
    assert "max-width: 420px;" in css
    assert ".file-upload-card {" in css
    assert "height: 36px;" in css
    assert ".file-upload-card [hidden] { display: none !important; }" in css
    assert ".resource-process-form { grid-template-columns" not in css
    assert ".resource-process-form__remark { grid-column: span 3; }" not in css
    assert ".step-tray-setting {" in css
    assert ".tray-model-modal {" in css
    assert ".tray-model-options {" in css
    assert "grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));" in css


def test_process_resources_ui_configures_station_fixtures_and_device_station_count(client):
    simple_js = client.get("/ui/process-resources/simple-views.js").text
    processes_js = client.get("/ui/process-resources/processes-view.js").text
    shared_js = client.get("/ui/process-resources/shared.js").text
    page = client.get("/ui/process-resources/").text
    css = client.get("/ui/process-resources/process-resources.css").text

    assert '"station_count"' in simple_js
    assert 'label: "工位数"' in simple_js
    assert 'title: "治具"' in simple_js
    assert 'label: "治具型号"' in simple_js
    assert "针床" not in page
    assert "data-add-station-fixture" in processes_js
    assert "data-station-field" in processes_js
    assert "station_fixtures" in processes_js
    assert "stationCountsByModel" in processes_js
    assert "deviceOptions[0]" not in processes_js
    assert "datalist" not in processes_js
    assert 'max="${limit}"' in processes_js
    assert "validateStepDraft(this.store, draft, stationCounts)" in processes_js
    assert "stationNo >= limit" in processes_js
    assert "超出该型号最大工位数" in processes_js
    assert 'fixture_model: ""' in processes_js
    assert "parseStationFixtures" not in shared_js
    assert "normalizeResourceRow" not in shared_js
    assert ".station-fixture-editor" in css
    assert ".station-fixture-row" in css
    assert ".device-model-card" in css
    assert ".program-binding-row" in css
    assert ".binding-step-chip" in css
    assert ".step-tray-setting {" in css
    assert ".tray-model-options {" in css
    assert ".station-fixture-row > .btn," in css
    assert ".program-binding-row > .btn {" in css
    assert "height: 36px;" in css
    normalized_css = css.replace("\r\n", "\n")
    assert ".station-fixture-row {\n  display: grid;" in normalized_css
    assert "align-items: end;\n}\n.station-fixture-row > * { min-width: 0; }" in normalized_css
    assert processes_js.index("${traySetting}") < processes_js.index('<div class="device-model-editor">')


def test_process_resources_device_list_opens_station_manager_modal(client):
    simple_js = client.get("/ui/process-resources/simple-views.js").text
    store_js = client.get("/ui/process-resources/resource-store.js").text
    css = client.get("/ui/process-resources/process-resources.css").text

    assert simple_js.index('label: "设备状态"') < simple_js.index('label: "工位数"') < simple_js.index('label: "启用工位数"') < simple_js.index('label: "工位设置"')
    assert 'type: "enabled-count"' in simple_js
    assert 'type: "stations"' in simple_js
    assert "resourceEffectiveEnabled" in simple_js
    assert "resourceEffectiveEnabledCount" in simple_js
    assert "_toggleAggregateEnabled" in simple_js
    assert "data-derived-enabled-count" in simple_js
    assert "data-station-manager" in simple_js
    assert "data-station-modal-toggle" in simple_js
    assert "data-station-modal-done" in simple_js
    assert "unit-switch" in simple_js
    assert "_openStationManager" in simple_js
    assert "_toggleStationInModal" in simple_js
    assert "renderStationToggles" not in simple_js
    assert "data-station-toggle" not in simple_js
    assert "设备当前已停用。请先在设备列表中启用设备，再设置工位。" in simple_js
    assert "setStationEnabled" in store_js
    assert "/api/ui/stations/${encodeURIComponent(deviceId)}/${encodeURIComponent(stationNo)}/enabled" in store_js
    assert ".resource-unit-manage-btn" in css
    assert ".unit-manager-modal" in css
    assert ".unit-manager-grid" in css
    assert ".unit-switch" in css
    assert ".device-table" in css
    assert ".fixture-table" in css
    assert 'key: "fixtures"' in simple_js
    assert simple_js.index('label: "治具状态"') < simple_js.index('label: "测试单元数"') < simple_js.index('label: "启用单元数"') < simple_js.index('label: "最高使用率"') < simple_js.index('label: "测试单元设置"')
    assert 'type: "testunits"' in simple_js
    assert "fixtureHighestUsageState" in simple_js
    assert "fixtureHighestUsageText" in simple_js
    assert '${state.max_usage_count === null ? "不限" : state.max_usage_count}' in simple_js
    assert "usage_count * best.max_usage_count" in simple_js
    assert "data-testunit-manager" in simple_js
    assert "data-testunit-modal-toggle" in simple_js
    assert "data-testunit-limit-input" in simple_js
    assert "data-testunit-reset" in simple_js
    assert 'label: "最高使用率"' in simple_js
    assert "resource-usage-value" in simple_js
    assert "_openFixtureTestunitManager" in simple_js
    assert "_toggleFixtureTestunit" in simple_js
    assert "_saveFixtureTestunitUsageLimit" in simple_js
    assert "_resetFixtureTestunitUsage" in simple_js
    assert "setFixtureTestunitEnabled" in store_js
    assert "setFixtureTestunitUsageLimit" in store_js
    assert "resetFixtureTestunitUsage" in store_js
    assert "/api/ui/fixtures/${encodeURIComponent(fixtureCode)}/testunits/${encodeURIComponent(fixtureUnitNo)}/enabled" in store_js
    assert "/api/ui/fixtures/${encodeURIComponent(fixtureCode)}/testunits/${encodeURIComponent(fixtureUnitNo)}/usage-limit" in store_js
    assert ".unit-manager-limit-input" in css
    assert ".resource-enabled-count" in css
    assert ".resource-usage-value" in css
    assert ".resource-usage-value.is-limit" in css


def test_process_resources_fixture_create_uses_existing_template(client):
    simple_js = client.get("/ui/process-resources/simple-views.js").text
    fixture_start = simple_js.index("  fixtures: {")
    fixture_end = simple_js.index("  trays: {", fixture_start)
    fixtures_config = simple_js[fixture_start:fixture_end]

    assert 'idField: "fixture_code"' in fixtures_config
    assert 'templateField: "fixture_code"' in fixtures_config
    assert 'templateClearFields: ["fixture_number"]' in fixtures_config
    assert "可从原有模板预填名称、型号、测试单元数和备注" in fixtures_config
    assert "从原有模板中新建" in simple_js
    assert '<option value="">空白新增</option>' in simple_js
    assert "row[templateField]" in simple_js
    assert "row[this.config.templateField]" in simple_js
    assert "_applyCreateTemplate" in simple_js
    assert 'clearFields.has(field.field) ? "" : (template[field.field] ?? "")' in simple_js
    assert 'field.default !== undefined ? field.default : ""' in simple_js


def test_process_resources_device_and_fixture_create_forms_omit_enabled_counts_and_use_desktop_single_row(client):
    simple_js = client.get("/ui/process-resources/simple-views.js").text
    css = client.get("/ui/process-resources/process-resources.css").text

    assert '["checkbox", "enabled-count", "stations", "testunits", "usage"].includes(field.type)' in simple_js
    assert 'class="resource-create-form resource-create-form--${escapeHtml(config.key)}"' in simple_js
    assert 'label: "启用工位数"' in simple_js
    assert 'label: "启用单元数"' in simple_js
    assert 'type: "enabled-count"' in simple_js
    assert "@media (min-width: 1366px)" in css
    assert ".resource-create-form--devices {" in css
    assert ".resource-create-form--fixtures {" in css


def test_process_resources_program_versions_maintain_program_plans_via_modal(client):
    programs_js = client.get("/ui/process-resources/programs-view.js").text
    store_js = client.get("/ui/process-resources/resource-store.js").text
    css = client.get("/ui/process-resources/process-resources.css").text

    assert '"program_plans"' in store_js
    assert "addProgramPlan" in store_js
    assert "updateProgramPlan" in store_js
    assert "deleteProgramPlan" in store_js
    assert "/api/ui/program-versions/${encodeURIComponent(versionId)}/plans" in store_js
    assert "/api/ui/program-versions/${encodeURIComponent(versionId)}/plans/${encodeURIComponent(planId)}" in store_js
    assert "程序计划设置（${planCount}）" in programs_js
    assert "程序计划设置 · " in programs_js
    assert "data-program-plan-manager" in programs_js
    assert "data-program-plan-input" in programs_js
    assert "data-program-plan-save" in programs_js
    assert "data-program-plan-new-input" in programs_js
    assert "data-program-plan-add" in programs_js
    assert "data-program-plan-delete" in programs_js
    assert "data-program-plan-modal-done" in programs_js
    assert "新增程序计划" in programs_js
    assert "程序计划已改名为" in programs_js
    assert "data-program-plan-error" in programs_js
    assert ".program-plan-modal" in css
    assert ".program-plan-list" in css
    assert ".program-plan-item__input" in css
    assert ".program-plan-add" in css
def test_process_resources_program_page_uses_7z_and_manifest_modal(client):
    programs_js = client.get("/ui/process-resources/programs-view.js").text
    store_js = client.get("/ui/process-resources/resource-store.js").text
    css = client.get("/ui/process-resources/process-resources.css").text

    assert 'accept=".7z"' in programs_js
    assert 'accept=".zip,.7z"' not in programs_js
    assert 'accept=".json' not in programs_js
    assert "new-version-manifest-hash" not in programs_js
    assert "new-version-manifest-file" not in programs_js
    assert 'formData.append("manifest_hash"' not in programs_js
    assert "进入程序文件夹后全选压缩" in programs_js
    assert 'formData.append("program_code", programCode)' in programs_js
    assert 'formData.append("program_version", version)' in programs_js
    assert 'formData.append("file", file)' in programs_js

    assert "<th>文件数</th>" not in programs_js
    assert "<th>版本</th><th>压缩包SHA256</th><th>源文件SHA256</th><th>状态</th><th>下载</th><th>程序计划设置</th><th>备注</th><th>删除</th>" in programs_js
    assert "version.file_count" in programs_js
    assert "查看清单" not in programs_js
    assert "SHA清单" in programs_js
    assert "data-program-manifest-view" in programs_js
    assert "program-archive-sha-input" in programs_js
    assert "shortHash(version.sha256)" in programs_js
    assert "aria-label=\"备注\"" in programs_js
    assert "保存备注" in programs_js
    assert "data-program-manifest-count" in programs_js
    assert "data-program-manifest-done" in programs_js
    assert "program-manifest-modal" in programs_js
    assert "_renderProgramManifestModal" in programs_js
    assert "manifestHash" in programs_js
    assert "sha256" in programs_js

    assert "getProgramManifest" in store_js
    assert "/api/ui/program-versions/${encodeURIComponent(versionId)}/manifest" in store_js

    assert ".program-file-count" not in css
    assert ".program-archive-sha-input" in css
    assert ".program-manifest-cell" in css
    assert ".program-manifest-modal" in css
    assert ".program-manifest-summary" in css
    assert ".program-manifest-list" in css
    assert ".program-manifest-row" in css
    assert ".program-manifest-sha" in css
    assert "white-space: nowrap;" in css
    assert "overflow-wrap: normal;" in css
    assert "word-break: break-all" not in css
    assert ".program-version-table th," in css
    assert ".program-version-table td { text-align: center; vertical-align: middle; }" in css