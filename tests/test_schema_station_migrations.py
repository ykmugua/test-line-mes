"""多工位模型相关旧库 schema 迁移测试。"""

from __future__ import annotations

import json

import pytest

from sqlalchemy import create_engine, text

from py_server import engine as eg
from py_server.repositories import schema_migration_repo
from py_server.repositories.base import Conn, with_read_conn


def _columns(raw, table: str) -> list[str]:
    return [str(row[1]) for row in raw.execute(text(f"PRAGMA table_info({table})")).fetchall()]


def _model_columns(table) -> list[str]:
    return [str(column.name) for column in table.columns]


def test_device_station_count_migration_rebuilds_missing_column():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_code TEXT NOT NULL UNIQUE,
                device_name TEXT NOT NULL
            )
        """))
        raw.execute(text("INSERT INTO devices (device_code, device_name) VALUES ('D1', '设备1')"))
        changed = schema_migration_repo.ensure_device_station_count(conn=Conn(raw))
        row = raw.execute(text("SELECT station_count FROM devices WHERE device_code='D1'")).fetchone()
        columns = _columns(raw, "devices")
    assert changed is True
    assert columns == _model_columns(eg.devices)
    assert int(row[0]) == 1


def test_device_station_count_migration_reorders_appended_column():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_code TEXT NOT NULL UNIQUE,
                device_name TEXT NOT NULL,
                device_model TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                remark TEXT NOT NULL DEFAULT '',
                deleted INTEGER NOT NULL DEFAULT 0,
                station_count INTEGER NOT NULL DEFAULT 1
            )
        """))
        raw.execute(text("""
            INSERT INTO devices (device_code, device_name, device_model, station_count)
            VALUES ('D2', '设备2', 'DM-2', 2)
        """))
        changed = schema_migration_repo.ensure_device_station_count(conn=Conn(raw))
        columns = _columns(raw, "devices")
        row = raw.execute(text(
            "SELECT station_count, device_model FROM devices WHERE device_code='D2'"
        )).fetchone()
    assert changed is True
    assert columns == _model_columns(eg.devices)
    assert int(row[0]) == 2
    assert row[1] == "DM-2"


def test_device_station_rows_migration_materializes_and_prunes_legacy_rows():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_code TEXT NOT NULL,
                station_count INTEGER NOT NULL DEFAULT 1,
                deleted INTEGER NOT NULL DEFAULT 0
            )
        """))
        raw.execute(text("""
            CREATE TABLE device_station_states (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                station_no INTEGER NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL DEFAULT '',
                UNIQUE (device_id, station_no)
            )
        """))
        raw.execute(text("""
            INSERT INTO devices (id, device_code, station_count, deleted)
            VALUES (1, 'D1', 2, 0), (2, 'D2', 1, 0), (3, 'D3', 1, 1)
        """))
        raw.execute(text("""
            INSERT INTO device_station_states (device_id, station_no, enabled, updated_at)
            VALUES (1, 0, 0, 'kept'), (1, 3, 0, 'stale')
        """))
        changed = schema_migration_repo.ensure_device_station_rows(conn=Conn(raw))
        rows = raw.execute(text(
            "SELECT device_id, station_no, enabled, updated_at "
            "FROM device_station_states ORDER BY device_id, station_no"
        )).fetchall()
        assert changed is True
        assert [(int(row[0]), int(row[1]), bool(row[2])) for row in rows] == [
            (1, 0, False),
            (1, 1, True),
            (2, 0, True),
        ]
        assert rows[0][3] == "kept"
        assert rows[1][3] != ""
        assert rows[2][3] != ""
        assert schema_migration_repo.ensure_device_station_rows(conn=Conn(raw)) is False


def test_process_step_resource_migration_maps_old_device_models_to_station_zero():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE process_step_resources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                route_step_id INTEGER NOT NULL UNIQUE,
                program_code TEXT NOT NULL DEFAULT '',
                program_version TEXT NOT NULL DEFAULT '',
                program_plan_name TEXT NOT NULL DEFAULT '',
                device_models_json TEXT,
                tray_models_json TEXT,
                needle_bed_models_json TEXT,
                remark TEXT NOT NULL DEFAULT '',
                deleted INTEGER NOT NULL DEFAULT 0
            )
        """))
        raw.execute(text("""
            INSERT INTO process_step_resources (
                route_step_id, program_code, device_models_json,
                tray_models_json, needle_bed_models_json, remark
            ) VALUES (7, 'P1', '["DM-OLD","DM-2"]', '["TM-1"]', '["NB-1","NB-2"]', 'old')
        """))
        changed = schema_migration_repo.ensure_process_step_resource_fields(conn=Conn(raw))
        columns = _columns(raw, "process_step_resources")
        row = raw.execute(text(
            "SELECT station_fixtures_json, tray_models_json, remark FROM process_step_resources WHERE route_step_id=7"
        )).fetchone()
    assert changed is True
    assert columns == [
        "id", "route_step_id", "program_code", "program_version",
        "program_plan_name", "station_fixtures_json", "tray_models_json",
        "remark", "deleted",
    ]
    assert json.loads(row[0]) == [
        {"device_model": "DM-OLD", "station_no": 0, "fixture_model": ""},
        {"device_model": "DM-2", "station_no": 0, "fixture_model": ""},
    ]
    assert row[1] == '["TM-1"]'
    assert row[2] == "old"


def test_dashboard_devices_id_scoped_migration_adds_station_zero():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("CREATE TABLE processes (id INTEGER PRIMARY KEY, process_code TEXT NOT NULL)"))
        raw.execute(text("CREATE TABLE devices (id INTEGER PRIMARY KEY, device_code TEXT NOT NULL)"))
        raw.execute(text("INSERT INTO processes (id, process_code) VALUES (3, 'PROC-3')"))
        raw.execute(text("INSERT INTO devices (id, device_code) VALUES (5, 'DEV-5')"))
        raw.execute(text("""
            CREATE TABLE dashboard_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                process_id INTEGER NOT NULL,
                process_code TEXT NOT NULL,
                device_id INTEGER NOT NULL,
                device_code TEXT NOT NULL,
                visible INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT '',
                UNIQUE (process_id, device_id)
            )
        """))
        raw.execute(text("""
            INSERT INTO dashboard_devices (
                process_id, process_code, device_id, device_code,
                visible, sort_order, created_at, updated_at
            ) VALUES (3, 'PROC-3', 5, 'DEV-5', 0, 9, 'c', 'u')
        """))
        changed = schema_migration_repo.ensure_dashboard_device_fields(conn=Conn(raw))
        columns = _columns(raw, "dashboard_devices")
        row = raw.execute(text("""
            SELECT station_no, visible, sort_order, created_at, updated_at
            FROM dashboard_devices
        """)).fetchone()
    assert changed is True
    assert columns == [
        "id", "process_id", "process_code", "device_id", "device_code",
        "station_no", "visible", "sort_order", "created_at", "updated_at",
    ]
    assert int(row[0]) == 0
    assert int(row[1]) == 0
    assert int(row[2]) == 9
    assert row[3] == "c"
    assert row[4] == "u"


def _old_test_records_sql(*, include_appended_station: bool) -> str:
    station_column = ",\n                station_no INTEGER" if include_appended_station else ""
    return f"""
        CREATE TABLE test_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            test_no TEXT NOT NULL,
            workpiece_id INTEGER NOT NULL,
            barcode TEXT NOT NULL,
            unit_no INTEGER,
            result TEXT NOT NULL{station_column}
        )
    """


def test_test_record_migration_rebuilds_unit_no_and_station_order():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text(_old_test_records_sql(include_appended_station=True)))
        raw.execute(text("""
            INSERT INTO test_records (test_no, workpiece_id, barcode, unit_no, result, station_no)
            VALUES ('T1', 1, 'W1', 2, 'PASS', 3)
        """))
        changed = schema_migration_repo.ensure_test_record_station_fields(conn=Conn(raw))
        columns = _columns(raw, "test_records")
        row = raw.execute(text("""
            SELECT station_no, fixture_unit_no, result FROM test_records WHERE test_no='T1'
        """)).fetchone()
    assert changed is True
    assert columns == _model_columns(eg.test_records)
    assert int(row[0]) == 3
    assert int(row[1]) == 2
    assert row[2] == 1


def test_test_record_migration_adds_missing_station_as_null():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text(_old_test_records_sql(include_appended_station=False)))
        raw.execute(text("""
            INSERT INTO test_records (test_no, workpiece_id, barcode, unit_no, result)
            VALUES ('T2', 1, 'W2', 4, 'PASS')
        """))
        changed = schema_migration_repo.ensure_test_record_station_fields(conn=Conn(raw))
        row = raw.execute(text("""
            SELECT station_no, fixture_unit_no FROM test_records WHERE test_no='T2'
        """)).fetchone()
    assert changed is True
    assert row[0] is None
    assert int(row[1]) == 4


def test_test_record_rebuild_preserves_child_foreign_keys(isolated):
    pool = eg.get_engine().raw_connection()
    raw = pool.driver_connection
    try:
        raw.execute("PRAGMA foreign_keys=OFF")
        raw.executescript(f"""
            DROP TABLE test_records;
            {_old_test_records_sql(include_appended_station=False)};
            INSERT INTO components (component_code, component_name, remark, enabled, created_at, updated_at, deleted)
            VALUES ('C1', 'C1', '', 1, '', '', 0);
            INSERT INTO flow_workpieces (
                barcode, component_id, component_code, workpiece_status,
                is_locked, created_at, updated_at
            ) VALUES (
                'W-FK',
                (SELECT id FROM components WHERE component_code='C1'),
                'C1', 'PENDING', 0, '', ''
            );
            INSERT INTO test_records (test_no, workpiece_id, barcode, unit_no, result)
            VALUES (
                'T-FK',
                (SELECT id FROM flow_workpieces WHERE barcode='W-FK'),
                'W-FK', 2, 'PASS'
            );
        """)
        raw.commit()
        raw.execute("PRAGMA foreign_keys=ON")
    finally:
        pool.close()

    changed = schema_migration_repo.ensure_test_record_station_fields()
    assert changed is True
    with with_read_conn() as conn:
        columns = [
            str(row[1])
            for row in conn.execute(text("PRAGMA table_info(test_records)")).fetchall()
        ]
        row = conn.execute(text(
            "SELECT station_no, fixture_unit_no FROM test_records WHERE test_no='T-FK'"
        )).fetchone()
        child_sql = {
            str(child[0]): str(child[1])
            for child in conn.execute(text(
                "SELECT name, sql FROM sqlite_master "
                "WHERE type='table' AND name IN ('test_record_details', 'flow_product_route_logs')"
            )).fetchall()
        }
        violations = conn.execute(text("PRAGMA foreign_key_check")).fetchall()
    assert columns == _model_columns(eg.test_records)
    assert row[0] is None
    assert int(row[1]) == 2
    assert "REFERENCES test_records" in child_sql["test_record_details"]
    assert "REFERENCES test_records" in child_sql["flow_product_route_logs"]
    assert violations == []


def test_device_heartbeat_migration_replicates_to_all_stations():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_code TEXT NOT NULL UNIQUE,
                station_count INTEGER NOT NULL DEFAULT 1
            )
        """))
        raw.execute(text("INSERT INTO devices (device_code, station_count) VALUES ('D-MULTI', 2)"))
        raw.execute(text("""
            CREATE TABLE device_heartbeats (
                device_id INTEGER PRIMARY KEY,
                last_seen_at TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """))
        raw.execute(text("""
            INSERT INTO device_heartbeats (device_id, last_seen_at, created_at, updated_at)
            VALUES (1, '2026/12/18 10:00:00.000', '2026/12/18 09:00:00.000', '2026/12/18 10:00:00.000')
        """))
        changed = schema_migration_repo.ensure_device_heartbeat_station_fields(conn=Conn(raw))
        columns = _columns(raw, "dashboard_device_heartbeats")
        rows = raw.execute(text(
            "SELECT station_no, last_seen_at FROM dashboard_device_heartbeats ORDER BY station_no"
        )).fetchall()
        legacy_table = raw.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='device_heartbeats'"
        )).fetchone()
    assert changed is True
    assert columns == ["device_id", "station_no", "last_seen_at", "created_at", "updated_at"]
    assert legacy_table is None
    assert [(int(row[0]), row[1]) for row in rows] == [
        (0, "2026/12/18 10:00:00.000"),
        (1, "2026/12/18 10:00:00.000"),
    ]

def test_fixture_schema_migration_renames_table_columns_and_json():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE needle_beds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                needle_bed_code TEXT NOT NULL UNIQUE,
                needle_bed_name TEXT NOT NULL,
                needle_bed_number TEXT,
                needle_bed_model TEXT,
                unit_count INTEGER NOT NULL DEFAULT 1,
                enabled INTEGER NOT NULL DEFAULT 1,
                remark TEXT NOT NULL DEFAULT '',
                deleted INTEGER NOT NULL DEFAULT 0
            )
        """))
        raw.execute(text("""
            INSERT INTO needle_beds
                (id, needle_bed_code, needle_bed_name, needle_bed_number, needle_bed_model, unit_count, enabled, remark, deleted)
            VALUES
                (7, 'F100-1', 'ICT治具', '0001', 'F100', 2, 1, 'ok', 0)
        """))
        raw.execute(text("""
            CREATE TABLE test_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                test_no TEXT NOT NULL,
                workpiece_id INTEGER NOT NULL,
                barcode TEXT NOT NULL,
                needle_bed_id INTEGER,
                fixture_code TEXT,
                result TEXT NOT NULL
            )
        """))
        raw.execute(text("""
            INSERT INTO test_records
                (id, test_no, workpiece_id, barcode, needle_bed_id, fixture_code, result)
            VALUES (3, 'T-1', 10, 'W-1', 7, 'F100-1', 'PASS')
        """))
        raw.execute(text("""
            CREATE TABLE process_step_resources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                station_fixtures_json TEXT
            )
        """))
        raw.execute(
            text("INSERT INTO process_step_resources (id, station_fixtures_json) VALUES (5, :payload)"),
            {"payload": '[{"device_model":"DM-1","station_no":1,"needle_bed_model":"F100"}]'},
        )
        changed = schema_migration_repo.ensure_fixture_schema(conn=Conn(raw))
        fixture_columns = _columns(raw, "fixtures")
        fixture_row = raw.execute(text(
            "SELECT id, fixture_code, fixture_name, fixture_model, unit_count, enabled, remark FROM fixtures"
        )).fetchone()
        record_columns = _columns(raw, "test_records")
        record_row = raw.execute(text(
            "SELECT fixture_id, fixture_code FROM test_records WHERE id=3"
        )).fetchone()
        fk_rows = raw.execute(text("PRAGMA foreign_key_list(test_records)")).fetchall()
        resource_json = raw.execute(text(
            "SELECT station_fixtures_json FROM process_step_resources WHERE id=5"
        )).fetchone()[0]
        legacy_fixture_table = raw.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='needle_beds'"
        )).fetchone()
        second_changed = schema_migration_repo.ensure_fixture_schema(conn=Conn(raw))
    assert changed is True
    assert fixture_columns == _model_columns(eg.fixtures)
    assert fixture_row[:6] == (7, "F100-1", "ICT治具", "F100", 2, 1)
    assert record_columns == _model_columns(eg.test_records)
    assert int(record_row[0]) == 7
    assert record_row[1] == "F100-1"
    assert any(row[2] == "fixtures" and row[3] == "fixture_id" for row in fk_rows)
    assert json.loads(resource_json) == [
        {"device_model": "DM-1", "station_no": 1, "fixture_model": "F100"}
    ]
    assert legacy_fixture_table is None
    assert second_changed is False


def test_fixture_testunit_rows_migration_materializes_and_prunes():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE fixtures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fixture_code TEXT,
                fixture_name TEXT,
                unit_count INTEGER NOT NULL DEFAULT 1,
                deleted INTEGER NOT NULL DEFAULT 0
            )
        """))
        raw.execute(text("""
            CREATE TABLE fixture_testunit_states (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fixture_id INTEGER NOT NULL,
                fixture_unit_no INTEGER NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL DEFAULT '',
                UNIQUE(fixture_id, fixture_unit_no)
            )
        """))
        raw.execute(text("""
            INSERT INTO fixtures (id, fixture_code, fixture_name, unit_count, deleted)
            VALUES (1, 'F1', 'F1', 2, 0), (2, 'F2', 'F2', 1, 0), (3, 'F3', 'F3', 1, 1)
        """))
        raw.execute(text("""
            INSERT INTO fixture_testunit_states
                (fixture_id, fixture_unit_no, enabled, updated_at)
            VALUES (1, 0, 0, 'kept'), (1, 3, 0, 'stale')
        """))
        usage_changed = schema_migration_repo.ensure_fixture_testunit_usage_fields(conn=Conn(raw))
        changed = schema_migration_repo.ensure_fixture_testunit_rows(conn=Conn(raw))
        rows = raw.execute(text(
            "SELECT fixture_id, fixture_unit_no, enabled, usage_count, max_usage_count, updated_at "
            "FROM fixture_testunit_states ORDER BY fixture_id, fixture_unit_no"
        )).fetchall()
        columns = _columns(raw, "fixture_testunit_states")
    assert usage_changed is True
    assert changed is True
    assert columns == _model_columns(eg.fixture_testunit_states)
    assert [(int(row[0]), int(row[1]), bool(row[2])) for row in rows] == [
        (1, 0, False),
        (1, 1, True),
        (2, 0, True),
    ]
    assert all(int(row[3]) == 0 and row[4] is None for row in rows)
    assert rows[0][5] == "kept"
    assert rows[1][5] != ""
    assert rows[2][5] != ""



def test_zero_based_numbering_migration_shifts_legacy_ordinals_once(isolated):
    """旧 1 基库只平移一次；数量字段不变，部分唯一索引与外键保持有效。"""
    from sqlalchemy import insert

    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        conn.execute(insert(eg.components).values(
            id=1, component_code="C-ZERO", component_name="组件", enabled=1
        ))
        conn.execute(insert(eg.processes).values(
            id=1, process_code="P-ZERO", process_name="工艺", enabled=1
        ))
        conn.execute(insert(eg.devices).values(
            id=1, device_code="D-ZERO", device_name="设备", station_count=2, enabled=1
        ))
        conn.execute(insert(eg.fixtures).values(
            id=1, fixture_code="F-ZERO", fixture_name="治具", unit_count=2, enabled=1
        ))
        conn.execute(insert(eg.trays).values(
            id=1, traycode="T-ZERO", tray_name="载具", capacity=2, enabled=1
        ))
        conn.execute(insert(eg.flow_workpieces).values(
            id=1, barcode="W-ZERO", component_id=1, component_code="C-ZERO"
        ))
        conn.execute(insert(eg.dashboard_devices).values(
            process_id=1, process_code="P-ZERO", device_id=1, device_code="D-ZERO", station_no=1
        ))
        conn.execute(insert(eg.dashboard_device_heartbeats).values(
            device_id=1, station_no=1, last_seen_at="2026/12/24 10:00:00.000"
        ))
        conn.execute(insert(eg.device_station_states).values(
            device_id=1, station_no=1, enabled=0
        ))
        conn.execute(insert(eg.fixture_testunit_states).values(
            fixture_id=1, fixture_unit_no=1, enabled=0, usage_count=4
        ))
        conn.execute(insert(eg.station_test_states).values(
            device_id=1, station_no=1, fixture_unit_no=2, status="pass", barcode="W-ZERO"
        ))
        conn.execute(insert(eg.flow_active_components).values(
            workpiece_id=1, current_device_id=1, tray_id=1, traycode="T-ZERO", tray_slot=1
        ))
        conn.execute(insert(eg.test_records).values(
            test_no="TR-ZERO", workpiece_id=1, barcode="W-ZERO", result=1,
            station_no=1, fixture_unit_no=2
        ))
        conn.execute(insert(eg.flow_product_route_logs).values(
            workpiece_id=1, event_type="inbound", tray_id=1, traycode="T-ZERO", tray_slot=1
        ))
        conn.execute(insert(eg.steps).values(id=1, step_no="S1", step_name="工序1", enabled=1))
        conn.execute(insert(eg.process_routes).values(
            id=1, process_id=1, process_code="P-ZERO", sequence_no=1, step_id=1, step_no="S1"
        ))
        conn.execute(insert(eg.process_step_resources).values(
            route_step_id=1, program_code="", station_fixtures_json=json.dumps([
            {"device_model": "DM-1", "station_no": 1, "fixture_model": "NB-1"},
            {"device_model": "DM-1", "station_no": 2, "fixture_model": "NB-2"},
        ])))
        conn.execute(text("PRAGMA user_version = 0"))

    assert schema_migration_repo.ensure_zero_based_numbering() is True
    assert schema_migration_repo.ensure_zero_based_numbering() is False

    with with_read_conn() as conn:
        assert int(conn.execute(text("PRAGMA user_version")).fetchone()[0]) == 1
        assert [r[0] for r in conn.execute(text("SELECT station_no FROM dashboard_devices")).fetchall()] == [0]
        assert [r[0] for r in conn.execute(text("SELECT station_no FROM dashboard_device_heartbeats")).fetchall()] == [0]
        assert [r[0] for r in conn.execute(text("SELECT station_no FROM device_station_states")).fetchall()] == [0]
        assert [r[0] for r in conn.execute(text("SELECT fixture_unit_no FROM fixture_testunit_states")).fetchall()] == [0]
        row = conn.execute(text(
            "SELECT station_no, fixture_unit_no FROM station_test_states"
        )).fetchone()
        assert (row[0], row[1]) == (0, 1)
        row = conn.execute(text(
            "SELECT station_no, fixture_unit_no FROM test_records"
        )).fetchone()
        assert (row[0], row[1]) == (0, 1)
        assert conn.execute(text(
            "SELECT tray_slot FROM flow_active_components"
        )).fetchone()[0] == 0
        assert conn.execute(text(
            "SELECT tray_slot FROM flow_product_route_logs"
        )).fetchone()[0] == 0
        # 数量字段不被平移
        assert conn.execute(text("SELECT station_count FROM devices WHERE id=1")).fetchone()[0] == 2
        assert conn.execute(text("SELECT unit_count FROM fixtures WHERE id=1")).fetchone()[0] == 2
        assert conn.execute(text("SELECT capacity FROM trays WHERE id=1")).fetchone()[0] == 2
        resource_json = conn.execute(text(
            "SELECT station_fixtures_json FROM process_step_resources WHERE route_step_id=1"
        )).fetchone()[0]
        assert [item["station_no"] for item in json.loads(resource_json)] == [0, 1]
        indexes = conn.execute(text("PRAGMA index_list(flow_active_components)")).fetchall()
        assert any(str(row[1]) == "uq_active_tray_slot" for row in indexes)
        assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []


def test_test_result_columns_migrate_text_to_integer():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE test_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                test_no TEXT NOT NULL,
                workpiece_id INTEGER NOT NULL,
                barcode TEXT NOT NULL,
                result TEXT NOT NULL,
                is_final_report TEXT NOT NULL DEFAULT 'false',
                create_time TEXT NOT NULL DEFAULT ''
            )
        """))
        raw.execute(text("""
            CREATE TABLE test_record_details (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id INTEGER NOT NULL,
                test_result TEXT NOT NULL
            )
        """))
        raw.execute(text("""
            CREATE TABLE flow_product_overview (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workpiece_id INTEGER NOT NULL,
                process_id INTEGER NOT NULL,
                process_code TEXT NOT NULL,
                flow_status TEXT NOT NULL DEFAULT 'NOT_ENTERED',
                last_test_result TEXT,
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """))
        raw.execute(text("""
            INSERT INTO test_records (test_no, workpiece_id, barcode, result, is_final_report)
            VALUES ('T-PASS', 1, 'W1', 'PASS', 'true'),
                   ('T-FAIL', 2, 'W2', 'FAIL', 'false')
        """))
        raw.execute(text("""
            INSERT INTO test_record_details (record_id, test_result)
            VALUES (1, 'true'), (2, 'false')
        """))
        raw.execute(text("""
            INSERT INTO flow_product_overview (workpiece_id, process_id, process_code, last_test_result)
            VALUES (1, 1, 'P1', 'PASS'), (2, 1, 'P1', NULL)
        """))
        changed = schema_migration_repo.ensure_test_result_integer_fields(conn=Conn(raw))
        records = raw.execute(text(
            "SELECT result, is_final_report FROM test_records ORDER BY id"
        )).fetchall()
        details = raw.execute(text(
            "SELECT test_result FROM test_record_details ORDER BY id"
        )).fetchall()
        overviews = raw.execute(text(
            "SELECT last_test_result FROM flow_product_overview ORDER BY id"
        )).fetchall()
        record_types = {
            row[1]: str(row[2] or "").upper()
            for row in raw.execute(text("PRAGMA table_info(test_records)")).fetchall()
        }
        detail_types = {
            row[1]: str(row[2] or "").upper()
            for row in raw.execute(text("PRAGMA table_info(test_record_details)")).fetchall()
        }
        overview_types = {
            row[1]: str(row[2] or "").upper()
            for row in raw.execute(text("PRAGMA table_info(flow_product_overview)")).fetchall()
        }
    assert changed is True
    assert [(row[0], row[1]) for row in records] == [(1, 1), (0, 0)]
    assert [row[0] for row in details] == [1, 0]
    assert [row[0] for row in overviews] == [1, None]
    assert record_types["result"] == "INTEGER"
    assert record_types["is_final_report"] == "INTEGER"
    assert detail_types["test_result"] == "INTEGER"
    assert overview_types["last_test_result"] == "INTEGER"


def test_test_result_integer_migration_rejects_unknown_legacy_values():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE test_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                test_no TEXT NOT NULL,
                workpiece_id INTEGER NOT NULL,
                barcode TEXT NOT NULL,
                result TEXT NOT NULL,
                is_final_report TEXT NOT NULL DEFAULT 'false',
                create_time TEXT NOT NULL DEFAULT ''
            )
        """))
        raw.execute(text("""
            INSERT INTO test_records (test_no, workpiece_id, barcode, result)
            VALUES ('T-BAD', 1, 'W-BAD', 'UNKNOWN')
        """))
        with pytest.raises(Exception):
            schema_migration_repo.ensure_test_result_integer_fields(conn=Conn(raw))
