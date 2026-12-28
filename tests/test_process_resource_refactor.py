"""工艺资源重构：工艺 -> 工序 -> 设备型号 -> 组件程序绑定 回归测试。"""

from __future__ import annotations

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from py_server import db, engine as eg
from py_server.repositories import (
    master_data_repo,
    process_resource_repo,
)
from py_server.repositories.base import with_conn, with_read_conn


@pytest.fixture()
def process_resource_data(client):
    """准备可运行的精简主数据：两工序、一组件、两程序计划、两设备型号。"""
    with with_conn() as conn:
        master_data_repo.replace_devices(conn, [
            {"device_id": "DEV-A", "device_name": "设备A", "device_model": "DM-A", "station_count": 2, "enabled": True, "remark": ""},
            {"device_id": "DEV-B", "device_name": "设备B", "device_model": "DM-B", "station_count": 1, "enabled": True, "remark": ""},
            {"device_id": "DEV-C", "device_name": "设备C", "device_model": "DM-C", "station_count": 1, "enabled": True, "remark": ""},
        ])
        master_data_repo.replace_steps(conn, [
            {"step_no": "S1", "step_name": "第一工序", "enabled": True, "remark": ""},
            {"step_no": "S2", "step_name": "第二工序", "enabled": True, "remark": ""},
        ])
        master_data_repo.replace_fixtures(conn, [
            {"fixture_code": "FIX-A", "fixture_name": "治具A", "fixture_number": "1", "fixture_model": "NB-A", "unit_count": 2, "enabled": True, "remark": ""},
            {"fixture_code": "FIX-B", "fixture_name": "治具B", "fixture_number": "2", "fixture_model": "NB-B", "unit_count": 1, "enabled": True, "remark": ""},
        ])
        master_data_repo.replace_trays(conn, [
            {"traycode": "T1", "tray_name": "载具1", "tray_model": "TM-A", "capacity": 4, "enabled": True, "remark": ""},
        ])
        master_data_repo.replace_products(conn, [
            {"component_code": "C1", "component_name": "组件一", "enabled": True, "remark": ""},
            {"component_code": "C2", "component_name": "组件二", "enabled": True, "remark": ""},
        ])
        master_data_repo.replace_programs(conn, [
            {
                "program_code": "PRG1",
                "program_name": "测试程序",
                "program_version": "v1.0.0",
                "version_enabled": True,
                "enabled": True,
                "remark": "",
            },
        ])
        version = next(
            item for item in master_data_repo.list_program_versions(conn)
            if item["program_code"] == "PRG1" and item["program_version"] == "v1.0.0"
        )
        plan_a = master_data_repo.add_program_plan(conn, int(version["id"]), "PLAN-A")
        plan_b = master_data_repo.add_program_plan(conn, int(version["id"]), "PLAN-B")
        master_data_repo.replace_processes(conn, [
            {"process_code": "P1", "process_name": "测试工艺", "enabled": True, "remark": ""},
        ])
        master_data_repo.replace_process_routes(conn, [
            {"process_code": "P1", "sequence_no": 1, "step_no": "S1", "remark": "首站备注"},
            {"process_code": "P1", "sequence_no": 2, "step_no": "S2", "remark": "次站备注"},
        ])
        components = {row["component_code"]: int(row["id"]) for row in master_data_repo.list_products(conn)}
        process_resource_repo.save_process_step_configurations(conn, [
            {
                "process_code": "P1",
                "step_no": "S1",
                "tray_models": ["TM-A"],
                "device_models": [
                    {
                        "device_model": "DM-A",
                        "station_fixtures": [
                            {"station_no": 0, "fixture_model": "NB-A"},
                            {"station_no": 1, "fixture_model": "NB-B"},
                        ],
                        "program_bindings": [
                            {"component_id": components["C1"], "program_plan_id": int(plan_a["id"])},
                        ],
                    },
                    {
                        "device_model": "DM-B",
                        "station_fixtures": [{"station_no": 0, "fixture_model": "NB-B"}],
                        "program_bindings": [],
                    },
                ],
            },
            {
                "process_code": "P1",
                "step_no": "S2",
                "tray_models": ["TM-A"],
                "device_models": [
                    {
                        "device_model": "DM-B",
                        "station_fixtures": [{"station_no": 0, "fixture_model": "NB-B"}],
                        "program_bindings": [
                            {"component_id": components["C1"], "program_plan_id": int(plan_b["id"])},
                        ],
                    },
                ],
            },
        ])
    return {
        "components": {"C1": components["C1"], "C2": components["C2"]},
        "version_id": int(version["id"]),
        "plan_a": int(plan_a["id"]),
        "plan_b": int(plan_b["id"]),
    }


def _columns(conn, table):
    return {str(row[1]) for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()}


def _unique_sets(conn, table):
    result = []
    for index in conn.execute(text(f"PRAGMA index_list({table})")).fetchall():
        if int(index[2]) == 1:
            info = conn.execute(text(f"PRAGMA index_info('{index[1]}')")).fetchall()
            result.append(tuple(str(col[2]) for col in info))
    return result


def _foreign_keys(conn, table):
    return [
        (str(row[2]), str(row[3]), str(row[4]), str(row[6]))
        for row in conn.execute(text(f"PRAGMA foreign_key_list({table})")).fetchall()
    ]


def test_new_process_resource_tables_constraints_and_soft_delete(process_resource_data):
    with with_read_conn() as conn:
        assert _columns(conn, "process_step_device_models") == {
            "id", "route_step_id", "device_model", "deleted",
        }
        assert _columns(conn, "process_step_station_fixtures") == {
            "id", "step_device_model_id", "station_no", "fixture_model", "deleted",
        }
        assert _columns(conn, "process_step_program_bindings") == {
            "id", "step_device_model_id", "component_id", "program_plan_id", "deleted",
        }
        assert _columns(conn, "process_step_tray_models") == {
            "id", "route_step_id", "tray_model", "deleted",
        }
        assert "remark" in _columns(conn, "process_routes")
        assert "component_no" in _columns(conn, "processes")
        assert ("route_step_id", "device_model") in _unique_sets(conn, "process_step_device_models")
        assert ("step_device_model_id", "station_no") in _unique_sets(conn, "process_step_station_fixtures")
        assert ("step_device_model_id", "component_id") in _unique_sets(conn, "process_step_program_bindings")
        assert ("route_step_id", "tray_model") in _unique_sets(conn, "process_step_tray_models")
        assert ("process_routes", "route_step_id", "id", "RESTRICT") in _foreign_keys(conn, "process_step_device_models")
        assert ("process_step_device_models", "step_device_model_id", "id", "RESTRICT") in _foreign_keys(conn, "process_step_station_fixtures")
        binding_fks = _foreign_keys(conn, "process_step_program_bindings")
        assert ("components", "component_id", "id", "RESTRICT") in binding_fks
        assert ("program_plans", "program_plan_id", "id", "RESTRICT") in binding_fks
        assert ("process_routes", "route_step_id", "id", "RESTRICT") in _foreign_keys(conn, "process_step_tray_models")
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []

    with with_conn() as conn:
        rows = process_resource_repo.list_process_step_program_bindings(conn)
        target = next(
            row for row in rows
            if row["process_code"] == "P1" and row["step_no"] == "S1" and row["component_code"] == "C1"
        )
        process_resource_repo.replace_process_step_program_bindings(conn, [row for row in rows if row["id"] != target["id"]])
        stored = conn.execute(
            select(eg.process_step_program_bindings).where(eg.process_step_program_bindings.c.id == target["id"])
        ).fetchone()
        assert int(stored["deleted"]) == 1

    with with_conn() as conn:
        restored = process_resource_repo.list_process_step_program_bindings(conn)
        missing = [
            row for row in rows
            if row["id"] == target["id"]
        ]
        process_resource_repo.replace_process_step_program_bindings(conn, restored + missing)
        stored = conn.execute(
            select(eg.process_step_program_bindings).where(eg.process_step_program_bindings.c.id == target["id"])
        ).fetchone()
        assert stored is not None and int(stored["deleted"]) == 0

    with with_read_conn() as conn:
        row = process_resource_repo.list_process_step_program_bindings(conn)[0]
    with pytest.raises(IntegrityError):
        with with_conn() as write_conn:
            write_conn.execute(eg.process_step_program_bindings.insert().values(
                step_device_model_id=int(row["step_device_model_id"]),
                component_id=int(row["component_id"]),
                program_plan_id=int(process_resource_data["plan_b"]),
                deleted=0,
            ))


def test_binding_limits_and_cross_step_model_allowance(process_resource_data):
    with with_conn() as conn:
        row = process_resource_repo.list_process_step_program_bindings(conn)[0]
        with pytest.raises(ValueError, match="只能绑定一个程序计划"):
            process_resource_repo.save_process_step_configurations(conn, [{
                "process_code": "P1",
                "step_no": "S1",
                "device_models": [{
                    "device_model": "DM-A",
                    "station_fixtures": [],
                    "program_bindings": [
                        {"component_id": row["component_id"], "program_plan_id": process_resource_data["plan_a"]},
                        {"component_id": row["component_id"], "program_plan_id": process_resource_data["plan_b"]},
                    ],
                }],
            }])

        process_resource_repo.save_process_step_configurations(conn, [
            {
                "process_code": "P1",
                "step_no": "S1",
                "device_models": [
                    {
                        "device_model": "DM-A",
                        "program_bindings": [{"component_id": row["component_id"], "program_plan_id": process_resource_data["plan_a"]}],
                    },
                    {
                        "device_model": "DM-B",
                        "program_bindings": [{"component_id": row["component_id"], "program_plan_id": process_resource_data["plan_b"]}],
                    },
                ],
            },
            {
                "process_code": "P1",
                "step_no": "S2",
                "device_models": [{
                    "device_model": "DM-B",
                    "program_bindings": [{"component_id": row["component_id"], "program_plan_id": process_resource_data["plan_a"]}],
                }],
            },
        ])
        bindings = [
            item for item in process_resource_repo.list_process_step_program_bindings(conn)
            if item["component_code"] == "C1"
        ]
        assert len(bindings) == 3
        assert len({(item["step_no"], item["device_model"], item["program_plan_id"]) for item in bindings}) == 3


def test_component_available_only_when_every_step_is_bound(client, process_resource_data):
    master = client.get("/api/ui/master").json()
    process = next(item for item in master["processes"] if item["process_code"] == "P1")
    assert "component_no" not in process
    assert process["available_component_codes"] == ["C1"]

    available = client.get("/api/ui/workbench/processes", params={"product": "C1"})
    assert available.status_code == 200
    assert [item["process_code"] for item in available.json()] == ["P1"]
    unavailable = client.get("/api/ui/workbench/processes", params={"product": "C2"})
    assert unavailable.status_code == 200
    assert unavailable.json() == []

    with with_conn() as conn:
        process_resource_repo.save_process_step_configurations(conn, [{
            "process_code": "P1",
            "step_no": "S2",
            "tray_models": ["TM-A"],
            "device_models": [{
                "device_model": "DM-B",
                "station_fixtures": [{"station_no": 0, "fixture_model": "NB-B"}],
                "program_bindings": [],
            }],
        }])

    assert client.get("/api/ui/workbench/processes", params={"product": "C1"}).json() == []
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "C1",
            "process_code": "P1",
            "step_no": "S1",
            "traycode": "T1",
            "barcodes": ["NO-BIND-1"],
            "operator": "op",
        },
    )
    assert inbound.status_code == 400
    assert "没有满足全部工序组件程序绑定" in inbound.json()["detail"]


def test_workbench_and_device_check_in_use_new_bindings_not_component_no(client, process_resource_data):
    with with_conn() as conn:
        conn.execute(text("UPDATE processes SET component_no = :component_id WHERE process_code = 'P1'"), {
            "component_id": process_resource_data["components"]["C2"],
        })

    assert [item["process_code"] for item in client.get("/api/ui/workbench/processes", params={"product": "C1"}).json()] == ["P1"]
    assert client.get("/api/ui/workbench/processes", params={"product": "C2"}).json() == []

    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "C1",
            "step_no": "S1",
            "traycode": "T1",
            "barcodes": ["REFACTOR-WP-1"],
            "tray_slots": ["0"],
            "operator": "op",
        },
    )
    assert inbound.status_code == 200, inbound.text
    assert inbound.json()["process_code"] == "P1"

    checkin_payload = {
        "barcode": "REFACTOR-WP-1",
        "devicecode": "DEV-A",
        "stationunit": "0",
        "fixturecode": "FIX-A",
        "fixtureunit": "0",
        "traycode": "T1",
    }
    checked = client.post("/api/workpiece/check-in", json=checkin_payload)
    assert checked.status_code == 200, checked.text
    assert checked.json()["success"] is True

    with with_conn() as conn:
        process_resource_repo.save_process_step_configurations(conn, [{
            "process_code": "P1",
            "step_no": "S2",
            "tray_models": ["TM-A"],
            "device_models": [{
                "device_model": "DM-B",
                "station_fixtures": [{"station_no": 0, "fixture_model": "NB-B"}],
                "program_bindings": [],
            }],
        }])
    blocked = client.post("/api/workpiece/check-in", json=checkin_payload)
    assert blocked.status_code == 200
    assert blocked.json()["success"] is False
    assert "不可用" in blocked.json()["message"]


def test_program_plan_delete_blocked_until_effective_binding_removed(client, process_resource_data):
    version_id = process_resource_data["version_id"]
    plan_a = process_resource_data["plan_a"]
    blocked = client.delete(f"/api/ui/program-versions/{version_id}/plans/{plan_a}")
    assert blocked.status_code == 400
    detail = blocked.json()["detail"]
    assert "P1" in detail and "S1" in detail and "DM-A" in detail and "C1" in detail
    assert "引用" in detail
    version_blocked = client.delete(f"/api/ui/program-version/{version_id}")
    assert version_blocked.status_code == 400
    assert "引用" in version_blocked.json()["detail"]

    with with_conn() as conn:
        process_resource_repo.save_process_step_configurations(conn, [{
            "process_code": "P1",
            "step_no": "S1",
            "tray_models": ["TM-A"],
            "device_models": [
                {
                    "device_model": "DM-A",
                    "station_fixtures": [
                        {"station_no": 0, "fixture_model": "NB-A"},
                        {"station_no": 1, "fixture_model": "NB-B"},
                    ],
                    "program_bindings": [],
                },
                {
                    "device_model": "DM-B",
                    "station_fixtures": [{"station_no": 0, "fixture_model": "NB-B"}],
                    "program_bindings": [],
                },
            ],
        }])

    deleted = client.delete(f"/api/ui/program-versions/{version_id}/plans/{plan_a}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == 1


def test_dashboard_device_matching_uses_device_model_and_station_fixture_tables(client, process_resource_data):
    ensured = client.post("/api/ui/dashboard/devices/process", json={"process_code": "P1"})
    assert ensured.status_code == 200, ensured.text
    assert ensured.json()["added"] == 3
    devices = client.get("/api/ui/dashboard/devices", params={"process_code": "P1"}).json()
    dev_a = next(row for row in devices if row["device_id"] == "DEV-A" and row["station_no"] == 0)
    dev_b = next(row for row in devices if row["device_id"] == "DEV-B" and row["station_no"] == 0)
    assert [step["step_no"] for step in dev_a["steps"]] == ["S1"]
    assert [step["step_no"] for step in dev_b["steps"]] == ["S1", "S2"]
    assert dev_b["steps"][1]["fixture_model"] == "NB-B"

    with with_conn() as conn:
        rows = process_resource_repo.list_process_step_station_fixtures(conn)
        kept = [
            row for row in rows
            if not (
                row["process_code"] == "P1"
                and row["step_no"] == "S1"
                and row["device_model"] == "DM-A"
                and int(row["station_no"]) == 0
            )
        ]
        process_resource_repo.replace_process_step_station_fixtures(conn, kept)

    devices = client.get("/api/ui/dashboard/devices", params={"process_code": "P1"}).json()
    dev_a_0 = next(row for row in devices if row["device_id"] == "DEV-A" and row["station_no"] == 0)
    dev_a_1 = next(row for row in devices if row["device_id"] == "DEV-A" and row["station_no"] == 1)
    assert dev_a_0["active"] is False
    assert dev_a_1["active"] is True


def test_legacy_process_step_resources_and_component_no_are_not_used_or_backfilled(client, process_resource_data):
    with with_conn() as conn:
        component_id = process_resource_data["components"]["C1"]
        conn.execute(eg.processes.insert().values(
            process_code="P-LEGACY",
            process_name="旧工艺",
            component_no=component_id,
            enabled=1,
            remark="",
            deleted=0,
        ))
        process_id = int(conn.execute(
            select(eg.processes.c.id).where(eg.processes.c.process_code == "P-LEGACY")
        ).fetchone()["id"])
        step_id = int(conn.execute(
            select(eg.steps.c.id).where(eg.steps.c.step_no == "S1")
        ).fetchone()["id"])
        conn.execute(eg.process_routes.insert().values(
            process_id=process_id,
            process_code="P-LEGACY",
            sequence_no=1,
            step_id=step_id,
            step_no="S1",
            remark="",
            deleted=0,
        ))
        route_id = int(conn.execute(
            select(eg.process_routes.c.id).where(eg.process_routes.c.process_code == "P-LEGACY")
        ).fetchone()["id"])
        conn.execute(eg.process_step_resources.insert().values(
            route_step_id=route_id,
            program_code="PRG1",
            program_version="v1.0.0",
            program_plan_name="PLAN-A",
            station_fixtures_json='[{"device_model":"DM-C","station_no":0,"fixture_model":"NB-A"}]',
            tray_models_json='["TM-A"]',
            remark="",
            deleted=0,
        ))

    master = client.get("/api/ui/master").json()
    assert "process_step_resources" not in master
    legacy_process = next(item for item in master["processes"] if item["process_code"] == "P-LEGACY")
    assert legacy_process["available_component_codes"] == []
    assert all(row["process_code"] != "P-LEGACY" for row in master["process_step_device_models"])
    assert all(row["process_code"] != "P-LEGACY" for row in master["process_step_program_bindings"])
    assert "P-LEGACY" not in [
        item["process_code"] for item in client.get("/api/ui/workbench/processes", params={"product": "C1"}).json()
    ]
    devices = client.get("/api/ui/dashboard/devices", params={"process_code": "P-LEGACY"}).json()
    assert devices == []


def test_init_db_recreates_new_process_resource_tables(client):
    with with_conn() as conn:
        conn.execute(text("DROP TABLE process_step_tray_models"))
    db.init_db()
    with with_read_conn() as conn:
        table = conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='process_step_tray_models'"
        )).fetchone()
        assert table is not None


def test_init_db_adds_remark_to_legacy_process_routes(tmp_path, monkeypatch):
    import sqlite3

    db_file = tmp_path / "legacy.db"
    raw = sqlite3.connect(db_file)
    raw.execute("""
        CREATE TABLE process_routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            process_id INTEGER NOT NULL,
            process_code TEXT NOT NULL,
            sequence_no INTEGER NOT NULL,
            step_id INTEGER NOT NULL,
            step_no TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT '',
            deleted INTEGER NOT NULL DEFAULT 0,
            UNIQUE(process_id, sequence_no),
            UNIQUE(process_id, step_id)
        )
    """)
    raw.commit()
    raw.close()
    monkeypatch.setenv("MES_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MES_DB_PATH", str(db_file))
    monkeypatch.setenv("MES_PROGRAM_DIR", str(tmp_path / "programs"))
    db.reset_for_tests()
    db.init_db()
    try:
        with with_read_conn() as conn:
            columns = {str(row[1]) for row in conn.execute(text("PRAGMA table_info(process_routes)")).fetchall()}
            assert "remark" in columns
            for table in (
                "process_step_device_models",
                "process_step_station_fixtures",
                "process_step_program_bindings",
                "process_step_tray_models",
            ):
                assert conn.execute(text(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=:name"
                ), {"name": table}).fetchone() is not None
    finally:
        db.reset_for_tests()


def test_process_resource_frontend_uses_new_relation_keys(client):
    store_js = client.get("/ui/process-resources/resource-store.js").text
    processes_js = client.get("/ui/process-resources/processes-view.js").text
    inbound_js = client.get("/ui/workbench/inbound.js").text
    for key in (
        "process_step_device_models",
        "process_step_station_fixtures",
        "process_step_program_bindings",
        "process_step_tray_models",
    ):
        assert f'"{key}"' in store_js
    assert "process_step_resources" not in store_js
    assert "process_step_resources" not in processes_js
    assert "component_no" not in processes_js
    assert "component_no" not in inbound_js
    assert "available_component_codes" in inbound_js
    assert "program_plan_id" in processes_js
    assert "component_id" in processes_js
    assert "data-binding-availability" in processes_js
    assert "data-component-binding-status" in processes_js
    assert "process_step_configuration" in processes_js


def test_process_and_component_code_rename_preserves_bindings(client, process_resource_data):
    master = client.get("/api/ui/master").json()
    processes = [
        {**{key: value for key, value in row.items() if key != "id"}, "process_code": "P1X" if row["process_code"] == "P1" else row["process_code"]}
        for row in master["processes"]
    ]
    renamed_process = client.post("/api/ui/master/processes", json={"rows": processes})
    assert renamed_process.status_code == 200, renamed_process.text
    master = client.get("/api/ui/master").json()
    available = client.get("/api/ui/workbench/processes", params={"product": "C1"}).json()
    assert [item["process_code"] for item in available] == ["P1X"]
    route = next(item for item in master["process_routes"] if item["step_no"] == "S1")
    assert route["process_code"] == "P1X"

    components = [
        dict(row, component_code="C1X" if row["component_code"] == "C1" else row["component_code"])
        for row in master["components"]
    ]
    renamed_component = client.post("/api/ui/master/components", json={"rows": components})
    assert renamed_component.status_code == 200, renamed_component.text
    master = client.get("/api/ui/master").json()
    bindings = master["process_step_program_bindings"]
    assert bindings
    assert all(row["component_code"] == "C1X" for row in bindings)
    assert [item["process_code"] for item in client.get("/api/ui/workbench/processes", params={"product": "C1X"}).json()] == ["P1X"]
    assert client.get("/api/ui/workbench/processes", params={"product": "C1"}).status_code == 404

def test_program_plan_rename_preserves_binding_and_referenced_delete_is_blocked(
    client, process_resource_data
):
    version_id = process_resource_data["version_id"]
    plan_id = process_resource_data["plan_a"]
    renamed = client.patch(
        f"/api/ui/program-versions/{version_id}/plans/{plan_id}",
        json={"program_plan_name": "PLAN-A2"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["program_plan_name"] == "PLAN-A2"

    master = client.get("/api/ui/master").json()
    binding = next(
        row for row in master["process_step_program_bindings"]
        if int(row["program_plan_id"]) == int(plan_id)
    )
    assert binding["program_plan_name"] == "PLAN-A2"

    blocked = client.delete(f"/api/ui/program-versions/{version_id}/plans/{plan_id}")
    assert blocked.status_code == 400
    assert "不能删除" in blocked.json()["detail"]
