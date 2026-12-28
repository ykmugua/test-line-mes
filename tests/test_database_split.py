"""统一 SQLite 数据库与流转锁解锁的回归测试。"""

from __future__ import annotations

from sqlalchemy import text

from py_server import services
from py_server.repositories import flow_store, master_data_repo
from py_server.repositories.base import with_conn
from tests.helpers import make_7z

EXPECTED_TABLES = {
    "users",
    "dashboard_devices",
    "components", "processes", "steps", "process_routes", "process_step_resources",
    "process_step_device_models", "process_step_station_fixtures",
    "process_step_program_bindings", "process_step_tray_models",
    "devices", "trays", "fixtures", "programs", "program_versions", "program_plans",
    "upstream_devices", "variables", "dashboard_device_heartbeats",
    "device_station_states", "station_test_states", "fixture_testunit_states", "dashboard_settings",
    "flow_workpieces", "flow_active_components", "flow_product_overview",
    "flow_product_route_logs", "flow_product_lock_logs",
    "test_records", "test_record_details",
}


def _tables(conn) -> set[str]:
    """读取当前 SQLite 文件中的用户表名。"""
    rows = conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )).fetchall()
    return {str(row[0]) for row in rows}


def test_unified_database_has_only_new_tables(isolated):
    """新版设计只有一个 SQLite 数据库，且只包含 31 张正式表。"""
    with with_conn() as conn:
        tables = _tables(conn)
        route_columns = {row[1] for row in conn.execute(
            text("PRAGMA table_info(flow_product_route_logs)")
        ).fetchall()}
        lock_columns = {row[1] for row in conn.execute(
            text("PRAGMA table_info(flow_product_lock_logs)")
        ).fetchall()}
        record_columns = {row[1] for row in conn.execute(
            text("PRAGMA table_info(test_records)")
        ).fetchall()}
        detail_columns = {row[1] for row in conn.execute(
            text("PRAGMA table_info(test_record_details)")
        ).fetchall()}
        record_types = {
            row[1]: str(row[2] or "").upper()
            for row in conn.execute(text("PRAGMA table_info(test_records)")).fetchall()
        }
        detail_types = {
            row[1]: str(row[2] or "").upper()
            for row in conn.execute(text("PRAGMA table_info(test_record_details)")).fetchall()
        }
        overview_types = {
            row[1]: str(row[2] or "").upper()
            for row in conn.execute(text("PRAGMA table_info(flow_product_overview)")).fetchall()
        }
    assert tables == EXPECTED_TABLES
    assert "flow_table" not in route_columns
    assert "flow_table" not in lock_columns
    assert "step_id" in record_columns
    assert "component_id" in record_columns
    assert "process_id" in record_columns
    assert "measure_unit" in detail_columns
    assert record_types["result"] == "INTEGER"
    assert record_types["is_final_report"] == "INTEGER"
    assert detail_types["test_result"] == "INTEGER"
    assert overview_types["last_test_result"] == "INTEGER"


def test_program_version_uses_surrogate_foreign_key_with_business_snapshot(client, bench):
    services.create_program("PROG-FK-TEST", "FK_PROG")
    services.publish_program_file(
        "PROG-FK-TEST", "v1", "fw.7z", make_7z({"fk.txt": b"fk"})
    )
    with with_conn() as conn:
        row = conn.execute(text(
            "SELECT program_id FROM program_versions WHERE program_version='v1'"
        )).fetchone()
        program_row = conn.execute(text(
            "SELECT id FROM programs WHERE program_code='PROG-FK-TEST'"
        )).fetchone()
    assert int(row[0]) == int(program_row[0])
    with with_conn() as conn:
        listed = master_data_repo.list_program_versions(conn)
    assert any(
        int(item.get("program_id", 0)) == int(program_row[0])
        and item.get("program_code") == "PROG-FK-TEST"
        for item in listed
    )

def test_flow_only_lock_is_listed_and_can_be_unlocked(client, isolated):
    """只有流转快照为 lock 时也应进入解锁列表并可留痕解锁。"""
    with with_conn() as conn:
        conn.execute(text("INSERT OR IGNORE INTO components (component_code, component_name, enabled) VALUES ('P1', 'P1', 1)"))
        conn.execute(text("INSERT OR IGNORE INTO processes (process_code, process_name, enabled) VALUES ('PROC-001', 'PROC-001', 1)"))
        conn.execute(text("INSERT OR IGNORE INTO steps (step_no, step_name, enabled) VALUES ('1', '1', 1)"))
        conn.execute(text("INSERT INTO flow_workpieces (barcode, component_id, component_code, workpiece_status, is_locked, lock_reason) VALUES ('FLOW-LOCK-001', 1, 'P1', 'FAIL', 1, 'test fail')"))
        conn.execute(text("INSERT INTO flow_product_overview (workpiece_id, process_id, process_code, flow_status, current_step_id, current_step) VALUES ((SELECT id FROM flow_workpieces WHERE barcode='FLOW-LOCK-001'), 1, 'PROC-001', 'IN_PROCESS', 1, '1')"))

    locked = services.list_locked_workpieces()
    assert any(row["barcode"] == "FLOW-LOCK-001" for row in locked)

    result = services.unlock_workpiece(
        "FLOW-LOCK-001",
        "测试员",
        "返修确认",
        True,
        target_step=None,
    )
    assert result["locked"] is False
    overview = flow_store.get_overview_by_barcode("FLOW-LOCK-001")
    assert overview and overview["flow_status"] == "IN_PROCESS"
    assert services.list_unlock_logs(1)[0]["workpiece"] == "FLOW-LOCK-001"
