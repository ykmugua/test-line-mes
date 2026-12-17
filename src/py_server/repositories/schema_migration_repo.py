"""轻量 schema 迁移：为旧库补丁软删除字段。"""

from __future__ import annotations

import json

from sqlalchemy import text

from .. import engine as eg
from .base import Conn, with_conn

SOFT_DELETE_TABLES = (
    "components", "processes", "steps", "process_routes",
    "devices", "trays", "needle_beds", "programs", "program_versions",
    "process_step_resources", "upstream_devices",
)


def ensure_deleted_columns(*, conn: Conn | None = None) -> int:
    """为旧库补齐 deleted 字段；返回新增列数量。"""
    def _run(active: Conn) -> int:
        added = 0
        for table in SOFT_DELETE_TABLES:
            exists = active.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": table},
            ).fetchone()
            if exists is None:
                continue
            columns = {
                str(row[1])
                for row in active.execute(text(f"PRAGMA table_info({table})")).fetchall()
            }
            if "deleted" not in columns:
                active.execute(text(f"ALTER TABLE {table} ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0"))
                added += 1
        return added

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)


def ensure_program_fields(*, conn: Conn | None = None) -> bool:
    """把程序主表业务编号改为 program_code，并补齐版本表 manifest_hash/列顺序。"""
    def _run(active: Conn) -> bool:
        exists = active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='program_versions'")
        ).fetchone()
        if exists is None:
            return False
        rows = active.execute(text("PRAGMA table_info(program_versions)")).fetchall()
        cols = [str(row[1]) for row in rows]
        db_cols = list(cols)
        program_rows = active.execute(text("PRAGMA table_info(programs)")).fetchall()
        program_cols = [str(row[1]) for row in program_rows]
        if "program_id" in program_cols and "program_code" not in program_cols:
            active.execute(text("ALTER TABLE programs RENAME COLUMN program_id TO program_code"))
        active.execute(text("PRAGMA foreign_keys=OFF"))
        try:
            active.execute(text(
                "UPDATE program_versions SET program_id = (SELECT programs.id FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT)) "
                "WHERE EXISTS (SELECT 1 FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT))"
            ))
        finally:
            active.execute(text("PRAGMA foreign_keys=ON"))
        added = False
        if "manifest_hash" not in cols:
            active.execute(text("ALTER TABLE program_versions ADD COLUMN manifest_hash TEXT"))
            cols.append("manifest_hash")
            added = True
        if "program_code" in cols:
            cols.remove("program_code")
        desired = [
            "id", "program_id", "program_version", "manifest_hash",
            "version_description", "download_url", "sha256", "enabled",
            "created_at", "deleted",
        ]
        types = {str(row[1]): str(row[2]).upper() for row in rows}
        if db_cols == desired and types.get("program_id") == "INTEGER":
            return added
        values_changed = active.execute(text("SELECT 1 FROM program_versions WHERE CAST(program_id AS TEXT) != CAST((SELECT programs.id FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT)) AS TEXT) LIMIT 1")).fetchone()
        if values_changed is not None:
            active.execute(text("UPDATE program_versions SET program_id = (SELECT programs.id FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT))"))
        ordered = list(desired)
        active.execute(text("PRAGMA foreign_keys=OFF"))
        try:
            active.execute(text("ALTER TABLE program_versions RENAME TO program_versions_old_order"))
            col_sql = []
            for col in ordered:
                if col == "program_id":
                    col_sql.append("program_id INTEGER NOT NULL")
                elif col == "id":
                    col_sql.append("id INTEGER PRIMARY KEY AUTOINCREMENT")
                elif col == "program_version":
                    col_sql.append("program_version TEXT NOT NULL")
                elif col == "enabled":
                    col_sql.append("enabled INTEGER NOT NULL DEFAULT 1")
                elif col == "created_at":
                    col_sql.append("created_at TEXT NOT NULL DEFAULT ''")
                elif col == "deleted":
                    col_sql.append("deleted INTEGER NOT NULL DEFAULT 0")
                else:
                    col_sql.append(f"{col} TEXT")
            col_sql.append("UNIQUE(program_id, program_version)")
            col_sql.append("FOREIGN KEY(program_id) REFERENCES programs(id)")
            active.execute(text(f"CREATE TABLE program_versions ({', '.join(col_sql)})"))
            active.execute(text(
                f"INSERT INTO program_versions ({', '.join(ordered)}) "
                f"SELECT {', '.join(ordered)} FROM program_versions_old_order"
            ))
            active.execute(text("DROP TABLE program_versions_old_order"))
        except Exception:
            raise
        finally:
            active.execute(text("PRAGMA foreign_keys=ON"))
        return True

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)

def ensure_device_station_count(*, conn: Conn | None = None) -> bool:
    """为旧 devices 表补充工位数量，默认每个设备 1 个工位。"""
    def _run(active: Conn) -> bool:
        exists = active.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='devices'")).fetchone()
        if exists is None:
            return False
        columns = {str(row[1]) for row in active.execute(text("PRAGMA table_info(devices)")).fetchall()}
        if "station_count" in columns:
            return False
        active.execute(text("ALTER TABLE devices ADD COLUMN station_count INTEGER NOT NULL DEFAULT 1 CHECK (station_count > 0)"))
        return True

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)


def ensure_process_step_resource_fields(*, conn: Conn | None = None) -> bool:
    """重建工序资源：设备型号+工位对应唯一治具型号，旧型号列表不自动配对。"""
    desired = [
        "id", "route_step_id", "program_code", "program_version",
        "program_plan_name", "station_fixtures_json", "tray_models_json",
        "remark", "deleted",
    ]

    def _run(active: Conn) -> bool:
        exists = active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='process_step_resources'")
        ).fetchone()
        if exists is None:
            return False
        cols = [str(row[1]) for row in active.execute(text("PRAGMA table_info(process_step_resources)")).fetchall()]
        if cols == desired:
            return False
        old_rows = [dict(row) for row in active.execute(text("SELECT * FROM process_step_resources")).fetchall()]
        active.execute(text("PRAGMA foreign_keys=OFF"))
        try:
            active.execute(text("ALTER TABLE process_step_resources RENAME TO process_step_resources_old"))
            active.execute(text("""
                CREATE TABLE process_step_resources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    route_step_id INTEGER NOT NULL UNIQUE,
                    program_code TEXT NOT NULL DEFAULT '',
                    program_version TEXT NOT NULL DEFAULT '',
                    program_plan_name TEXT NOT NULL DEFAULT '',
                    station_fixtures_json TEXT,
                    tray_models_json TEXT,
                    remark TEXT NOT NULL DEFAULT '',
                    deleted INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY(route_step_id) REFERENCES process_routes(id)
                )
            """))
            for row in old_rows:
                mappings = []
                if "station_fixtures_json" in row:
                    raw = row.get("station_fixtures_json")
                    try:
                        parsed = json.loads(raw) if raw else []
                    except (TypeError, ValueError):
                        parsed = []
                    if isinstance(parsed, list):
                        mappings = parsed
                elif "device_models_json" in row:
                    raw = row.get("device_models_json")
                    try:
                        models = json.loads(raw) if raw else []
                    except (TypeError, ValueError):
                        models = []
                    if isinstance(models, list):
                        mappings = [
                            {
                                "device_model": str(model or "").strip(),
                                "station_no": 1,
                                "needle_bed_model": "",
                            }
                            for model in models
                            if str(model or "").strip()
                        ]
                active.execute(text("""
                    INSERT INTO process_step_resources (
                        id, route_step_id, program_code, program_version, program_plan_name,
                        station_fixtures_json, tray_models_json, remark, deleted
                    ) VALUES (
                        :id, :route_step_id, :program_code, :program_version, :program_plan_name,
                        :station_fixtures_json, :tray_models_json, :remark, :deleted
                    )
                """), {
                    "id": row.get("id"),
                    "route_step_id": row.get("route_step_id"),
                    "program_code": row.get("program_code") or "",
                    "program_version": row.get("program_version") or "",
                    "program_plan_name": row.get("program_plan_name") or "",
                    "station_fixtures_json": json.dumps(mappings, ensure_ascii=False),
                    "tray_models_json": row.get("tray_models_json"),
                    "remark": row.get("remark") or "",
                    "deleted": int(row.get("deleted") or 0),
                })
            active.execute(text("DROP TABLE process_step_resources_old"))
        finally:
            active.execute(text("PRAGMA foreign_keys=ON"))
        return True

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)

def ensure_test_record_detail_measure_unit(*, conn: Conn | None = None) -> bool:
    """为旧库增量补充测试明细测量单位字段。"""
    def _run(active: Conn) -> bool:
        exists = active.execute(
            text(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name='test_record_details'"
            )
        ).fetchone()
        if exists is None:
            return False
        columns = [
            str(row[1])
            for row in active.execute(
                text("PRAGMA table_info(test_record_details)")
            ).fetchall()
        ]
        desired = [
            "id", "record_id", "test_item", "test_step", "standard_value",
            "upper_value", "lower_value", "measure_value", "measure_unit",
            "test_result", "test_begin_time", "test_end_time",
        ]
        if columns == desired:
            return False
        unit_select = "measure_unit" if "measure_unit" in columns else "''"
        active.execute(text("PRAGMA foreign_keys=OFF"))
        try:
            active.execute(text(
                "ALTER TABLE test_record_details RENAME TO test_record_details_old"
            ))
            active.execute(text("""
                CREATE TABLE test_record_details (
                    id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                    record_id INTEGER NOT NULL,
                    test_item TEXT,
                    test_step TEXT,
                    standard_value TEXT,
                    upper_value TEXT,
                    lower_value TEXT,
                    measure_value TEXT,
                    measure_unit TEXT,
                    test_result TEXT NOT NULL,
                    test_begin_time TEXT,
                    test_end_time TEXT,
                    CHECK (test_result IN ('true','false')),
                    FOREIGN KEY(record_id) REFERENCES test_records(id)
                        ON DELETE RESTRICT
                )
            """))
            active.execute(text(f"""
                INSERT INTO test_record_details (
                    id, record_id, test_item, test_step, standard_value,
                    upper_value, lower_value, measure_value, measure_unit,
                    test_result, test_begin_time, test_end_time
                )
                SELECT id, record_id, test_item, test_step, standard_value,
                       upper_value, lower_value, measure_value, {unit_select},
                       test_result, test_begin_time, test_end_time
                FROM test_record_details_old
            """))
            active.execute(text("DROP TABLE test_record_details_old"))
        finally:
            active.execute(text("PRAGMA foreign_keys=ON"))
        return True

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)

def ensure_dashboard_device_fields(*, conn: Conn | None = None) -> bool:
    """重建 dashboard_devices 为代理键关联与 code 快照；仅迁移当前工艺级配置。"""
    desired = [
        "id", "process_id", "process_code", "device_id", "device_code",
        "station_no", "visible", "sort_order", "created_at", "updated_at",
    ]

    def _run(active: Conn) -> bool:
        exists = active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='dashboard_devices'")
        ).fetchone()
        if exists is None:
            return False
        columns = [
            str(row[1])
            for row in active.execute(text("PRAGMA table_info(dashboard_devices)")).fetchall()
        ]
        if columns == desired:
            return False
        process_scoped = (
            "process_code" in columns
            and "device_id" in columns
            and "process_id" not in columns
            and "device_code" not in columns
        )
        id_scoped = "process_id" in columns and "device_code" in columns
        station_expr = "COALESCE(old.station_no, 1)" if "station_no" in columns else "1"
        visible_expr = "COALESCE(old.visible, 1)" if "visible" in columns else "1"
        order_expr = "COALESCE(old.sort_order, 0)" if "sort_order" in columns else "0"
        created_expr = "COALESCE(old.created_at, '')" if "created_at" in columns else "''"
        updated_expr = "COALESCE(old.updated_at, '')" if "updated_at" in columns else "''"
        active.execute(text("PRAGMA foreign_keys=OFF"))
        try:
            active.execute(text("ALTER TABLE dashboard_devices RENAME TO dashboard_devices_old"))
            active.execute(text("""
                CREATE TABLE dashboard_devices (
                    id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                    process_id INTEGER NOT NULL,
                    process_code TEXT NOT NULL,
                    device_id INTEGER NOT NULL,
                    device_code TEXT NOT NULL,
                    station_no INTEGER NOT NULL DEFAULT 1,
                    visible INTEGER NOT NULL DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    UNIQUE (process_id, device_id, station_no),
                    CHECK (station_no > 0),
                    CHECK (visible IN (0, 1)),
                    FOREIGN KEY(process_id) REFERENCES processes(id) ON DELETE RESTRICT,
                    FOREIGN KEY(device_id) REFERENCES devices(id) ON DELETE RESTRICT
                )
            """))
            if id_scoped:
                active.execute(text(f"""
                    INSERT INTO dashboard_devices (
                        id, process_id, process_code, device_id, device_code,
                        station_no, visible, sort_order, created_at, updated_at
                    )
                    SELECT old.id, old.process_id, old.process_code, old.device_id, old.device_code,
                           {station_expr}, {visible_expr}, {order_expr},
                           {created_expr}, {updated_expr}
                    FROM dashboard_devices_old AS old
                """))
            elif process_scoped:
                active.execute(text(f"""
                    INSERT INTO dashboard_devices (
                        id, process_id, process_code, device_id, device_code,
                        station_no, visible, sort_order, created_at, updated_at
                    )
                    SELECT old.id,
                           p.id,
                           old.process_code,
                           d.id,
                           old.device_id,
                           1,
                           {visible_expr},
                           {order_expr},
                           {created_expr},
                           {updated_expr}
                    FROM dashboard_devices_old AS old
                    JOIN processes AS p ON p.process_code = old.process_code
                    JOIN devices AS d ON d.device_code = old.device_id
                """))
            active.execute(text("DROP TABLE dashboard_devices_old"))
        finally:
            active.execute(text("PRAGMA foreign_keys=ON"))
        return True

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)


def ensure_test_record_station_fields(*, conn: Conn | None = None) -> bool:
    """为 test_records 增加 station_no，并把 unit_no 重命名为 fixture_unit_no。"""
    def _run(active: Conn) -> bool:
        exists = active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='test_records'")
        ).fetchone()
        if exists is None:
            return False
        columns = [
            str(row[1])
            for row in active.execute(text("PRAGMA table_info(test_records)")).fetchall()
        ]
        changed = False
        if "unit_no" in columns and "fixture_unit_no" not in columns:
            active.execute(text("ALTER TABLE test_records RENAME COLUMN unit_no TO fixture_unit_no"))
            columns = ["fixture_unit_no" if col == "unit_no" else col for col in columns]
            changed = True
        if "station_no" not in columns:
            active.execute(text(
                "ALTER TABLE test_records ADD COLUMN station_no INTEGER "
                "CHECK (station_no IS NULL OR station_no > 0)"
            ))
            changed = True
        return changed

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)
