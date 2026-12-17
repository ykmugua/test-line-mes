"""原生工艺与资源页面、离线资源与程序版本接口测试。"""

from __future__ import annotations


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
            "manifest_hash": "ABC123",
            "version_description": "首版",
            "enabled": "false",
        },
        files={"file": ("fw.zip", b"payload", "application/zip")},
    )
    assert published.status_code == 200, published.text

    master = client.get("/api/ui/master").json()
    version = next(item for item in master["program_versions"] if item["program_code"] == "PROG-KEEP")
    assert version["manifest_hash"] == "ABC123"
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
    assert preserved["manifest_hash"] == "ABC123"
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
        json={"rows": [{"process_code": "P1", "process_name": "测试工艺", "component_no": "C1", "enabled": True, "remark": ""}]},
    ).status_code == 200
    assert client.post(
        "/api/ui/master/process_routes",
        json={"rows": [{"process_code": "P1", "sequence_no": 1, "step_no": "S1"}]},
    ).status_code == 200
    assert client.post(
        "/api/ui/master/process_step_resources",
        json={"rows": [{
            "process_code": "P1",
            "step_no": "S1",
            "program_code": "",
            "program_version": "",
            "program_plan_name": "方案A",
            "station_fixtures": [
                {"device_model": "DM-1", "station_no": 1, "needle_bed_model": "NB-1"},
                {"device_model": "DM-1", "station_no": 2, "needle_bed_model": "NB-2"},
            ],
            "tray_models": ["TM-1"],
            "remark": "",
        }]},
    ).status_code == 200

    master = client.get("/api/ui/master").json()
    assert any(item["step_no"] == "S1" for item in master["steps"])
    assert any(item["component_code"] == "C1" for item in master["components"])
    assert any(item["process_code"] == "P1" for item in master["processes"])
    assert any(item["process_code"] == "P1" and item["step_no"] == "S1" for item in master["process_routes"])
    resource = next(item for item in master["process_step_resources"] if item["process_code"] == "P1")
    assert resource["program_plan_name"] == "方案A"
    assert resource["station_fixtures"] == [
        {"device_model": "DM-1", "station_no": 1, "needle_bed_model": "NB-1"},
        {"device_model": "DM-1", "station_no": 2, "needle_bed_model": "NB-2"},
    ]
    assert "device_models" not in resource
    assert "needle_bed_models" not in resource
    assert resource["tray_models"] == "TM-1"

    invalid = client.post(
        "/api/ui/master/process_step_resources",
        json={"rows": [{
            "process_code": "P1",
            "step_no": "S1",
            "station_fixtures": [
                {"device_model": "DM-1", "station_no": 3, "needle_bed_model": "NB-1"},
            ],
            "tray_models": ["TM-1"],
            "remark": "",
        }]},
    )
    assert invalid.status_code == 400
    assert "超出该型号最大工位数 2" in invalid.json()["detail"]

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
        "needle_beds": (
            "needle_bed_code",
            {
                "needle_bed_code": "NB-TOGGLE",
                "needle_bed_name": "切换针床",
                "needle_bed_number": "1",
                "needle_bed_model": "NBM",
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
            {"process_code": "PR-TOGGLE", "process_name": "切换工艺", "component_no": "C-TOGGLE", "enabled": True, "remark": ""},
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

    assert 'data-create-field="enabled"' not in simple_js
    assert 'data-process-create-field="enabled"' not in processes_js
    assert "new-program-enabled" not in programs_js
    assert "new-version-enabled" not in programs_js
    assert "renderStatusToggle" in simple_js
    assert 'label: "载具载荷"' in simple_js
    assert "renderStatusToggle" in processes_js
    assert "renderStatusToggle" in programs_js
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
        "new-version-manifest-hash",
        "new-version-manifest-file",
        "new-version-file",
        "create-version-submit",
    ]
    positions = [programs_js.index(f'id="{field_id}"') for field_id in version_field_order]
    assert positions == sorted(positions)
    assert 'name="new-version-bump"' not in programs_js
    assert "主版本 (MAJOR)" in programs_js
    assert "次版本 (MINOR)" in programs_js
    assert "修订版本 (PATCH)" in programs_js
    assert programs_js.count('class="file-upload-card" data-file-upload') == 2
    assert 'data-file-dropzone' in programs_js
    assert "data-file-clear" in programs_js
    assert 'card.addEventListener("drop"' in programs_js

    css = client.get("/ui/process-resources/process-resources.css").text
    assert ".resource-version-row--meta" in css
    assert ".resource-version-row--files {" in css
    assert "max-width: 360px;" in css
    assert ".file-upload-card {" in css
    assert "height: 36px;" in css
    assert ".file-upload-card [hidden] { display: none !important; }" in css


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
    assert 'needle_bed_model: ""' in processes_js
    assert "validateStationFixtures" in processes_js
    assert "parseStationFixtures" in shared_js
    assert ".station-fixture-editor" in css
    assert ".station-fixture-row" in css
