"""统一 SQLite 数据库与流转锁解锁的回归测试。"""

from __future__ import annotations

from sqlalchemy import text

from py_server import services
from py_server.repositories import flow_store, master_data_repo
from py_server.repositories.base import with_conn, with_read_conn
from tests.helpers import make_7z

EXPECTED_TABLES = {
    "users",
    "dashboard_devices",
    "components", "processes", "steps", "process_routes",
    "process_step_device_models", "process_step_station_fixtures",
    "process_step_program_bindings", "process_step_tray_models",
    "devices", "trays", "fixtures", "programs", "program_versions", "program_plans",
    "upstream_devices", "variables", "dashboard_device_heartbeats",
    "device_station_states", "station_test_states", "fixture_testunit_states", "dashboard_settings",
    "flow_workpieces", "flow_active_components", "flow_product_overview",
    "flow_product_route_logs", "flow_product_lock_logs",
    "test_records", "test_record_details",
    "feature_module_settings", "feature_module_audit_logs", "user_sessions",
}


def _tables(conn) -> set[str]:
    """读取当前 SQLite 文件中的用户表名。"""
    rows = conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )).fetchall()
    return {str(row[0]) for row in rows}


def test_unified_database_has_only_new_tables(isolated):
    """新版设计只有一个 SQLite 数据库，且只包含 34 张正式表。"""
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
        record_nullability = {
            row[1]: int(row[3] or 0)
            for row in conn.execute(text("PRAGMA table_info(test_records)")).fetchall()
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
    assert record_nullability["workpiece_id"] == 0
    assert record_types["workpiece_id"] == "INTEGER"


def test_test_record_workpiece_id_nullable_migration_is_idempotent(isolated):
    """旧库迁移后 workpiece_id 可空；重复执行保持幂等。"""
    from py_server.repositories import schema_migration_repo

    assert schema_migration_repo.ensure_test_record_workpiece_nullable() is False
    assert schema_migration_repo.ensure_test_record_workpiece_nullable() is False

def test_workpiece_id_nullable_migration_preserves_old_data(isolated):
    """模拟旧库 NOT NULL 约束，迁移后保留原报告并允许写入 NULL。"""
    import re
    import sqlite3

    from sqlalchemy.dialects import sqlite
    from sqlalchemy.schema import CreateTable

    from py_server import config, engine as eg
    from py_server.repositories import schema_migration_repo

    db_path = str(config.db_path())
    ddl = str(CreateTable(eg.test_records).compile(dialect=sqlite.dialect()))
    old_ddl = re.sub(r"\bworkpiece_id INTEGER\b", "workpiece_id INTEGER NOT NULL", ddl, count=1)
    assert "workpiece_id INTEGER NOT NULL" in old_ddl

    raw = sqlite3.connect(db_path)
    try:
        raw.execute("PRAGMA foreign_keys=OFF")
        raw.execute("PRAGMA legacy_alter_table=ON")
        raw.execute("ALTER TABLE test_records RENAME TO test_records_old_migration_test")
        raw.execute(old_ddl)
        raw.execute(
            "INSERT INTO components (id, component_code, component_name, enabled) "
            "VALUES (1, 'MIG-C', 'MIG-C', 1)"
        )
        raw.execute(
            "INSERT INTO flow_workpieces (id, barcode, component_id, component_code, workpiece_status, is_locked) "
            "VALUES (1, 'MIG-WP', 1, 'MIG-C', 'PENDING', 0)"
        )
        raw.execute(
            "INSERT INTO test_records (test_no, workpiece_id, barcode, result, is_final_report, create_time) "
            "VALUES ('MIG-TEST-NO', 1, 'MIG-WP', 1, 1, '')"
        )
        raw.execute("DROP TABLE test_records_old_migration_test")
        raw.commit()
    finally:
        raw.execute("PRAGMA legacy_alter_table=OFF")
        raw.close()

    assert schema_migration_repo.ensure_test_record_workpiece_nullable() is True
    assert schema_migration_repo.ensure_test_record_workpiece_nullable() is False
    with with_read_conn() as conn:
        row = conn.execute(
            text("SELECT workpiece_id, barcode FROM test_records WHERE test_no='MIG-TEST-NO'")
        ).fetchone()
        notnull = next(
            int(info[3] or 0)
            for info in conn.execute(text("PRAGMA table_info(test_records)")).fetchall()
            if info[1] == "workpiece_id"
        )
    assert row["workpiece_id"] == 1
    assert row["barcode"] == "MIG-WP"
    assert notnull == 0

    with with_conn() as conn:
        conn.execute(text(
            "INSERT INTO test_records (test_no, workpiece_id, barcode, result, is_final_report, create_time) "
            "VALUES ('MIG-NULL', NULL, 'MIG-WP2', 1, 1, '')"
        ))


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
