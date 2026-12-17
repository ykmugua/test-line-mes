"""多工位模型相关旧库 schema 迁移测试。"""

from __future__ import annotations

import json

from sqlalchemy import create_engine, text

from py_server.repositories import schema_migration_repo
from py_server.repositories.base import Conn


def _columns(raw, table: str) -> list[str]:
    return [str(row[1]) for row in raw.execute(text(f"PRAGMA table_info({table})")).fetchall()]


def test_device_station_count_migration_defaults_to_one():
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
    assert "station_count" in columns
    assert int(row[0]) == 1


def test_process_step_resource_migration_maps_old_device_models_to_station_one():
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
        {"device_model": "DM-OLD", "station_no": 1, "needle_bed_model": ""},
        {"device_model": "DM-2", "station_no": 1, "needle_bed_model": ""},
    ]
    assert row[1] == '["TM-1"]'
    assert row[2] == "old"


def test_dashboard_devices_id_scoped_migration_adds_station_one():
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
    assert int(row[0]) == 1
    assert int(row[1]) == 0
    assert int(row[2]) == 9
    assert row[3] == "c"
    assert row[4] == "u"


def test_test_record_migration_adds_station_and_renames_fixture_unit():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text("""
            CREATE TABLE test_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                unit_no INTEGER
            )
        """))
        raw.execute(text("INSERT INTO test_records (unit_no) VALUES (2)"))
        changed = schema_migration_repo.ensure_test_record_station_fields(conn=Conn(raw))
        columns = _columns(raw, "test_records")
        row = raw.execute(text("SELECT fixture_unit_no, station_no FROM test_records")).fetchone()
    assert changed is True
    assert "unit_no" not in columns
    assert "fixture_unit_no" in columns
    assert "station_no" in columns
    assert int(row[0]) == 2
    assert row[1] is None
