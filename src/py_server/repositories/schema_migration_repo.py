"""轻量 schema 迁移：为旧库补丁软删除字段。"""

from __future__ import annotations

import json
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.dialects import sqlite
from sqlalchemy.schema import CreateIndex, CreateTable

from .. import engine as eg
from .base import Conn, with_conn, with_read_conn

SOFT_DELETE_TABLES = (
    "components", "processes", "steps", "process_routes",
    "devices", "trays", "fixtures", "programs", "program_versions",
    "program_plans", "process_step_resources", "process_step_device_models",
    "process_step_station_fixtures", "process_step_program_bindings",
    "process_step_tray_models", "upstream_devices",
)


@contextmanager
def _sqlite_rebuild_session():
    """在关闭外键并保留旧子表引用的连接上执行父表重建。"""
    pool = eg.get_engine().raw_connection()
    dbapi = pool.driver_connection
    try:
        if getattr(dbapi, "in_transaction", False):
            dbapi.rollback()
        dbapi.execute("PRAGMA foreign_keys=OFF")
        dbapi.execute("PRAGMA legacy_alter_table=ON")
        dbapi.execute("BEGIN IMMEDIATE")
        yield dbapi
        violations = dbapi.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(f"外键校验失败：{violations[:5]}")
        dbapi.commit()
    except Exception:
        try:
            dbapi.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            dbapi.execute("PRAGMA legacy_alter_table=OFF")
            dbapi.execute("PRAGMA foreign_keys=ON")
        finally:
            pool.close()


def _execute_sql(active, sql: str):
    return active.execute(text(sql)) if isinstance(active, Conn) else active.execute(sql)


def _table_exists(active, table_name: str) -> bool:
    row = _execute_sql(
        active,
        f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table_name}'",
    ).fetchone()
    return row is not None


def _table_columns(active, table_name: str) -> list[str]:
    return [
        str(row[1])
        for row in _execute_sql(active, f"PRAGMA table_info({table_name})").fetchall()
    ]


def _table_column_types(active, table_name: str) -> dict[str, str]:
    return {
        str(row[1]): str(row[2] or "").upper()
        for row in _execute_sql(active, f"PRAGMA table_info({table_name})").fetchall()
    }


def _table_primary_keys(active, table_name: str) -> set[str]:
    return {
        str(row[1])
        for row in _execute_sql(active, f"PRAGMA table_info({table_name})").fetchall()
        if int(row[5] or 0) > 0
    }


def _sql_literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return str(int(value))
    return "'" + str(value).replace("'", "''") + "'"


def _legacy_result_int_sql(table_name: str, column: str) -> str | None:
    """返回旧文本测试结果到 1/0 的迁移表达式。"""
    if table_name == "test_records" and column == "result":
        return (
            "CASE WHEN UPPER(TRIM(CAST(result AS TEXT))) IN ('1','PASS') THEN 1 "
            "WHEN UPPER(TRIM(CAST(result AS TEXT))) IN ('0','FAIL') THEN 0 "
            "ELSE result END"
        )
    if table_name == "test_records" and column == "is_final_report":
        return (
            "CASE WHEN UPPER(TRIM(CAST(is_final_report AS TEXT))) IN ('1','TRUE') THEN 1 "
            "WHEN UPPER(TRIM(CAST(is_final_report AS TEXT))) IN ('0','FALSE') THEN 0 "
            "ELSE is_final_report END"
        )
    if table_name == "test_record_details" and column == "test_result":
        return (
            "CASE WHEN UPPER(TRIM(CAST(test_result AS TEXT))) IN ('1','TRUE') THEN 1 "
            "WHEN UPPER(TRIM(CAST(test_result AS TEXT))) IN ('0','FALSE') THEN 0 "
            "ELSE test_result END"
        )
    if table_name == "flow_product_overview" and column == "last_test_result":
        return (
            "CASE WHEN last_test_result IS NULL THEN NULL "
            "WHEN UPPER(TRIM(CAST(last_test_result AS TEXT))) IN ('1','PASS','TRUE') THEN 1 "
            "WHEN UPPER(TRIM(CAST(last_test_result AS TEXT))) IN ('0','FAIL','FALSE') THEN 0 "
            "ELSE last_test_result END"
        )
    return None


def _rebuild_table_in_order(
    active,
    table,
    *,
    aliases: dict[str, str] | None = None,
    force: bool = False,
) -> bool:
    table_name = str(table.name)
    if not _table_exists(active, table_name):
        return False
    desired = [str(column.name) for column in table.columns]
    existing = _table_columns(active, table_name)
    if existing == desired and not force:
        return False
    aliases = aliases or {}
    insert_columns: list[str] = []
    select_expressions: list[str] = []
    existing_set = set(existing)
    for column in desired:
        if column in existing_set:
            insert_columns.append(column)
            select_expressions.append(_legacy_result_int_sql(table_name, column) or column)
        elif column in aliases and aliases[column] in existing_set:
            insert_columns.append(column)
            select_expressions.append(aliases[column])
    old_name = f"{table_name}__migration_old"
    if _table_exists(active, old_name):
        raise RuntimeError(f"迁移临时表已存在：{old_name}")
    _execute_sql(active, f"ALTER TABLE {table_name} RENAME TO {old_name}")
    ddl = str(CreateTable(table).compile(dialect=sqlite.dialect()))
    _execute_sql(active, ddl)
    if insert_columns:
        _execute_sql(
            active,
            f"INSERT INTO {table_name} ({', '.join(insert_columns)}) "
            f"SELECT {', '.join(select_expressions)} FROM {old_name}",
        )
    _execute_sql(active, f"DROP TABLE {old_name}")
    return True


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


def ensure_process_resource_schema(*, conn: Conn | None = None) -> bool:
    """为旧库补齐新工艺资源结构所需的列；新表由 create_all 自动创建。"""
    def _run(active: Conn) -> bool:
        if not _table_exists(active, "process_routes"):
            return False
        columns = set(_table_columns(active, "process_routes"))
        if "remark" not in columns:
            _execute_sql(
                active,
                "ALTER TABLE process_routes ADD COLUMN remark TEXT NOT NULL DEFAULT ''",
            )
            return True
        return False

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)


def _prepare_program_fields(active) -> tuple[bool, bool]:
    """补齐程序表字段并转换为内部 program_id，返回 (是否新增列, 是否需要重排)。"""
    exists = _execute_sql(
        active,
        "SELECT name FROM sqlite_master WHERE type='table' AND name='program_versions'",
    ).fetchone()
    if exists is None:
        return False, False
    rows = _execute_sql(active, "PRAGMA table_info(program_versions)").fetchall()
    cols = [str(row[1]) for row in rows]
    db_cols = list(cols)
    program_rows = _execute_sql(active, "PRAGMA table_info(programs)").fetchall()
    program_cols = [str(row[1]) for row in program_rows]
    if "program_id" in program_cols and "program_code" not in program_cols:
        _execute_sql(active, "ALTER TABLE programs RENAME COLUMN program_id TO program_code")
    _execute_sql(
        active,
        "UPDATE program_versions SET program_id = "
        "(SELECT programs.id FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT)) "
        "WHERE EXISTS (SELECT 1 FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT))",
    )
    added = False
    if "manifest_hash" not in cols:
        _execute_sql(active, "ALTER TABLE program_versions ADD COLUMN manifest_hash TEXT")
        cols.append("manifest_hash")
        added = True
    if "manifest_json" not in cols:
        _execute_sql(active, "ALTER TABLE program_versions ADD COLUMN manifest_json TEXT")
        cols.append("manifest_json")
        added = True
    if "program_code" in cols:
        cols.remove("program_code")
    desired = [
        "id", "program_id", "program_version", "manifest_hash", "manifest_json",
        "version_description", "download_url", "sha256", "enabled", "created_at", "deleted",
    ]
    types = {str(row[1]): str(row[2]).upper() for row in rows}
    if db_cols == desired and types.get("program_id") == "INTEGER":
        return added, False
    values_changed = _execute_sql(
        active,
        "SELECT 1 FROM program_versions WHERE CAST(program_id AS TEXT) != "
        "CAST((SELECT programs.id FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT)) AS TEXT) LIMIT 1",
    ).fetchone()
    if values_changed is not None:
        _execute_sql(
            active,
            "UPDATE program_versions SET program_id = "
            "(SELECT programs.id FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT))",
        )
    return added, True


def _reorder_program_versions(active) -> bool:
    """按当前模型重排 program_versions；必须在重建会话（FK 关闭、legacy_alter_table 开启）中调用。"""
    if not _table_exists(active, "program_versions"):
        return False
    ordered = [
        "id", "program_id", "program_version", "manifest_hash", "manifest_json",
        "version_description", "download_url", "sha256", "enabled", "created_at", "deleted",
    ]
    old_name = "program_versions__migration_old"
    if _table_exists(active, old_name):
        _execute_sql(active, f"DROP TABLE {old_name}")
    _execute_sql(active, f"ALTER TABLE program_versions RENAME TO {old_name}")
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
    _execute_sql(active, f"CREATE TABLE program_versions ({', '.join(col_sql)})")
    _execute_sql(
        active,
        f"INSERT INTO program_versions ({', '.join(ordered)}) "
        f"SELECT {', '.join(ordered)} FROM {old_name}",
    )
    _execute_sql(active, f"DROP TABLE {old_name}")
    return True


def repair_dangling_program_version_refs(*, conn: Conn | None = None) -> int:
    """修复旧迁移遗留的 program_versions_old_order 外键引用。"""
    def _references(active) -> list[str]:
        rows = _execute_sql(
            active,
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND sql LIKE '%program_versions_old_order%' ORDER BY name",
        ).fetchall()
        return [str(row[0]) for row in rows]

    def _run(active) -> int:
        changed = 0
        for name in _references(active):
            table = eg.metadata.tables.get(name)
            if table is None:
                raise RuntimeError(f"无法修复未知表的程序版本外键引用：{name}")
            changed += int(_rebuild_table_in_order(active, table, force=True))
        return changed

    if conn is not None:
        return _run(conn)
    with with_read_conn() as own:
        if not _references(own):
            return 0
    with _sqlite_rebuild_session() as active:
        return _run(active)


def ensure_program_fields(*, conn: Conn | None = None) -> bool:
    """把程序主表业务编号改为 program_code，并补齐版本表 manifest_hash/manifest_json/列顺序。"""
    if conn is not None:
        added, needs_reorder = _prepare_program_fields(conn)
        reordered = _reorder_program_versions(conn) if needs_reorder else False
        return added or reordered
    with with_conn() as own:
        added, needs_reorder = _prepare_program_fields(own)
    reordered = False
    if needs_reorder:
        with _sqlite_rebuild_session() as active:
            reordered = _reorder_program_versions(active)
    return added or reordered


def _table_needs_rebuild(active, table) -> bool:
    exists = _table_exists(active, str(table.name))
    if not exists:
        return False
    desired = [str(column.name) for column in table.columns]
    return _table_columns(active, str(table.name)) != desired


def ensure_device_station_count(*, conn: Conn | None = None) -> bool:
    """重建 devices 为正式列顺序，并补齐 station_count（默认 1）。"""
    def _run(active) -> bool:
        return _rebuild_table_in_order(active, eg.devices)

    if conn is not None:
        return _run(conn)
    with with_read_conn() as own:
        if not _table_needs_rebuild(own, eg.devices):
            return False
    with _sqlite_rebuild_session() as active:
        return _run(active)


def ensure_device_station_rows(*, conn: Conn | None = None) -> bool:
    """为设备补齐 0..station_count-1 工位状态，并删除超出当前工位数的旧记录。"""
    from . import device_station_repo

    def _run(active: Conn) -> bool:
        if not _table_exists(active, "device_station_states") or not _table_exists(active, "devices"):
            return False
        return device_station_repo.sync_all_device_stations(active)

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)


def ensure_device_heartbeat_station_fields(*, conn: Conn | None = None) -> bool:
    """迁移旧 device_heartbeats 到 dashboard_device_heartbeats；设备级心跳复制到所有工位。"""
    def _run(active) -> bool:
        if not _table_exists(active, "device_heartbeats"):
            return False
        columns = set(_table_columns(active, "device_heartbeats"))
        if not _table_exists(active, "dashboard_device_heartbeats"):
            _execute_sql(
                active,
                str(CreateTable(eg.dashboard_device_heartbeats).compile(dialect=sqlite.dialect())),
            )
        station_counts: dict[int, int] = {}
        if _table_exists(active, "devices"):
            device_columns = set(_table_columns(active, "devices"))
            if "id" in device_columns and "station_count" in device_columns:
                for row in _execute_sql(active, "SELECT id, station_count FROM devices").fetchall():
                    station_counts[int(row[0])] = max(1, int(row[1] or 1))
        if "station_no" in columns:
            insert_columns = ["device_id", "station_no", "last_seen_at", "created_at", "updated_at"]
            select_expressions = [
                name if name in columns else fallback
                for name, fallback in (
                    ("device_id", "NULL"),
                    ("station_no", "0"),
                    ("last_seen_at", "''"),
                    ("created_at", "''"),
                    ("updated_at", "''"),
                )
            ]
            station_index = insert_columns.index("station_no")
            select_expressions[station_index] = (
                "CASE WHEN station_no IS NULL THEN 0 "
                "WHEN station_no > 0 THEN station_no - 1 ELSE station_no END"
            )
            _execute_sql(
                active,
                f"INSERT OR IGNORE INTO dashboard_device_heartbeats ({', '.join(insert_columns)}) "
                f"SELECT {', '.join(select_expressions)} FROM device_heartbeats",
            )
        else:
            old_rows = _execute_sql(
                active,
                "SELECT device_id, last_seen_at, created_at, updated_at FROM device_heartbeats",
            ).fetchall()
            for row in old_rows:
                if row[0] is None:
                    continue
                device_id = int(row[0])
                last_seen = str(row[1] or "")
                created_at = str(row[2] or "")
                updated_at = str(row[3] or "")
                for station_no in range(0, station_counts.get(device_id, 1)):
                    _execute_sql(
                        active,
                        "INSERT OR IGNORE INTO dashboard_device_heartbeats "
                        "(device_id, station_no, last_seen_at, created_at, updated_at) VALUES "
                        f"({device_id}, {station_no}, {_sql_literal(last_seen)}, "
                        f"{_sql_literal(created_at)}, {_sql_literal(updated_at)})",
                    )
        _execute_sql(active, "DROP TABLE device_heartbeats")
        return True

    if conn is not None:
        return _run(conn)
    with with_read_conn() as own:
        if not _table_exists(own, "device_heartbeats"):
            return False
    with _sqlite_rebuild_session() as active:
        return _run(active)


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
                                "station_no": 0,
                                "fixture_model": "",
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

def ensure_fixture_schema(*, conn: Conn | None = None) -> bool:
    """迁移 needle_beds 到 fixtures，并同步测试记录与工序资源中的 fixture 命名。"""
    def _needs(active) -> bool:
        if _table_exists(active, "needle_beds"):
            return True
        if _table_exists(active, "test_records") and "needle_bed_id" in set(_table_columns(active, "test_records")):
            return True
        if _table_exists(active, "process_step_resources") and "station_fixtures_json" in set(
            _table_columns(active, "process_step_resources")
        ):
            row = _execute_sql(
                active,
                "SELECT station_fixtures_json FROM process_step_resources "
                "WHERE station_fixtures_json LIKE '%needle_bed_model%' LIMIT 1",
            ).fetchone()
            if row is not None:
                return True
        return False

    def _run(active) -> bool:
        changed = False
        if _table_exists(active, "needle_beds"):
            if not _table_exists(active, "fixtures"):
                _execute_sql(active, str(CreateTable(eg.fixtures).compile(dialect=sqlite.dialect())))
            old_columns = set(_table_columns(active, "needle_beds"))

            def pick(*names: str, fallback: str = "NULL") -> str:
                for name in names:
                    if name in old_columns:
                        return name
                return fallback

            insert_columns = [
                "id", "fixture_code", "fixture_name", "fixture_number",
                "fixture_model", "unit_count", "enabled", "remark", "deleted",
            ]
            select_expressions = [
                pick("id"),
                pick("needle_bed_code", "fixture_code", fallback="''"),
                pick("needle_bed_name", "fixture_name", fallback="''"),
                pick("needle_bed_number", "fixture_number"),
                pick("needle_bed_model", "fixture_model"),
                pick("unit_count", fallback="1"),
                pick("enabled", fallback="1"),
                pick("remark", fallback="''"),
                pick("deleted", fallback="0"),
            ]
            _execute_sql(
                active,
                f"INSERT OR IGNORE INTO fixtures ({', '.join(insert_columns)}) "
                f"SELECT {', '.join(select_expressions)} FROM needle_beds",
            )
            _execute_sql(active, "DROP TABLE needle_beds")
            changed = True

        if _table_exists(active, "test_records"):
            if _rebuild_table_in_order(
                active,
                eg.test_records,
                aliases={"fixture_id": "needle_bed_id", "fixture_unit_no": "unit_no"},
            ):
                changed = True

        if _table_exists(active, "process_step_resources") and "station_fixtures_json" in set(
            _table_columns(active, "process_step_resources")
        ):
            rows = _execute_sql(
                active,
                "SELECT id, station_fixtures_json FROM process_step_resources",
            ).fetchall()
            for row in rows:
                raw = row[1]
                if not raw:
                    continue
                try:
                    parsed = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if not isinstance(parsed, list):
                    continue
                converted = []
                dirty = False
                for item in parsed:
                    if not isinstance(item, dict):
                        converted.append(item)
                        continue
                    normalized = dict(item)
                    if "needle_bed_model" in normalized:
                        model = normalized.pop("needle_bed_model")
                        normalized.setdefault("fixture_model", model)
                        dirty = True
                    converted.append(normalized)
                if not dirty:
                    continue
                new_value = json.dumps(converted, ensure_ascii=False)
                _execute_sql(
                    active,
                    "UPDATE process_step_resources SET station_fixtures_json = "
                    f"{_sql_literal(new_value)} WHERE id = {int(row[0])}",
                )
                changed = True
        return changed

    if conn is not None:
        return _run(conn)
    with with_read_conn() as own:
        if not _needs(own):
            return False
    with _sqlite_rebuild_session() as active:
        return _run(active)


def ensure_fixture_testunit_rows(*, conn: Conn | None = None) -> bool:
    """按治具测试单元数补齐 fixture_testunit_states，并删除超出范围的旧记录。"""
    from . import fixture_testunit_repo

    def _run(active) -> bool:
        if not _table_exists(active, "fixtures") or not _table_exists(active, "fixture_testunit_states"):
            return False
        return fixture_testunit_repo.sync_all_fixture_testunits(active)

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)


def ensure_fixture_testunit_usage_fields(*, conn: Conn | None = None) -> bool:
    """为旧 fixture_testunit_states 补齐使用次数和次数上限字段。"""
    def _run(active) -> bool:
        return _rebuild_table_in_order(active, eg.fixture_testunit_states)

    if conn is not None:
        return _run(conn)
    with with_read_conn() as own:
        if not _table_needs_rebuild(own, eg.fixture_testunit_states):
            return False
    with _sqlite_rebuild_session() as active:
        return _run(active)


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
                    test_result INTEGER NOT NULL,
                    test_begin_time TEXT,
                    test_end_time TEXT,
                    CHECK (test_result IN (0,1)),
                    FOREIGN KEY(record_id) REFERENCES test_records(id)
                        ON DELETE RESTRICT
                )
            """))
            test_result_select = _legacy_result_int_sql(
                "test_record_details", "test_result"
            ) or "test_result"
            active.execute(text(f"""
                INSERT INTO test_record_details (
                    id, record_id, test_item, test_step, standard_value,
                    upper_value, lower_value, measure_value, measure_unit,
                    test_result, test_begin_time, test_end_time
                )
                SELECT id, record_id, test_item, test_step, standard_value,
                       upper_value, lower_value, measure_value, {unit_select},
                       {test_result_select}, test_begin_time, test_end_time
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
        station_expr = "COALESCE(old.station_no, 0)" if "station_no" in columns else "0"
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
                    station_no INTEGER NOT NULL DEFAULT 0,
                    visible INTEGER NOT NULL DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    UNIQUE (process_id, device_id, station_no),
                    CHECK (station_no >= 0),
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
                           0,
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


TEST_RECORD_PROGRAM_COLUMNS = (
    ("program_id", "INTEGER"),
    ("program_code", "TEXT"),
    ("program_plan_id", "INTEGER"),
    ("program_plan_name", "TEXT"),
)


def ensure_test_record_program_fields(*, conn: Conn | None = None) -> bool:
    """为旧库 test_records 追加六程序字段模型缺失的新列（幂等，不回填旧数据）。

    只做 ALTER TABLE ADD COLUMN，不做高风险表重建；program_id / program_plan_id
    在旧库中为普通 INTEGER 列（SQLite 无法直接为已有表补外键约束）。
    """
    def _run(active) -> bool:
        if not _table_exists(active, "test_records"):
            return False
        columns = set(_table_columns(active, "test_records"))
        changed = False
        for name, col_type in TEST_RECORD_PROGRAM_COLUMNS:
            if name not in columns:
                _execute_sql(active, f"ALTER TABLE test_records ADD COLUMN {name} {col_type}")
                changed = True
        return changed

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)


def ensure_test_record_station_fields(*, conn: Conn | None = None) -> bool:
    """重建 test_records 为正式列顺序，并兼容旧 unit_no。

    若差异仅为追加在表尾的程序快照列（由 ensure_test_record_program_fields 补齐），
    则跳过重建，避免对已有子表外键的高风险重建。
    """
    def _run(active) -> bool:
        return _rebuild_table_in_order(
            active,
            eg.test_records,
            aliases={
                "fixture_unit_no": "unit_no",
                "fixture_id": "needle_bed_id",
            },
        )

    def _needs(active) -> bool:
        if not _table_exists(active, "test_records"):
            return False
        desired = [str(column.name) for column in eg.test_records.columns]
        existing = _table_columns(active, "test_records")
        if set(existing) != set(desired):
            return True
        # 仅列顺序不同（新列追加在表尾）时不需要重建。
        return False

    if conn is not None:
        if _needs(conn):
            return _run(conn)
        return False
    with with_read_conn() as own:
        if not _needs(own):
            return False
    with _sqlite_rebuild_session() as active:
        return _run(active)


ZERO_BASED_NUMBERING_VERSION = 1

_RESULT_INTEGER_TABLES = (
    (eg.test_records, ("result", "is_final_report")),
    (eg.test_record_details, ("test_result",)),
    (eg.flow_product_overview, ("last_test_result",)),
)


def _needs_result_integer_migration(active) -> bool:
    for table, columns in _RESULT_INTEGER_TABLES:
        table_name = str(table.name)
        if not _table_exists(active, table_name):
            continue
        types = _table_column_types(active, table_name)
        if any(column in types and types[column] != "INTEGER" for column in columns):
            return True
    return False


def ensure_test_result_integer_fields(*, conn: Conn | None = None) -> bool:
    """把测试结果相关列迁移为 0/1 INTEGER，并转换旧文本值。"""
    def _run(active) -> bool:
        changed = False
        for table, columns in _RESULT_INTEGER_TABLES:
            table_name = str(table.name)
            if not _table_exists(active, table_name):
                continue
            types = _table_column_types(active, table_name)
            if any(column in types and types[column] != "INTEGER" for column in columns):
                changed |= _rebuild_table_in_order(active, table, force=True)
        return changed

    if conn is not None:
        return _run(conn)
    with with_read_conn() as own:
        if not _needs_result_integer_migration(own):
            return False
    with _sqlite_rebuild_session() as active:
        return _run(active)


_ZERO_BASED_TABLES = (
    (eg.dashboard_devices, ("station_no",)),
    (eg.dashboard_device_heartbeats, ("station_no",)),
    (eg.device_station_states, ("station_no",)),
    (eg.station_test_states, ("station_no", "fixture_unit_no")),
    (eg.fixture_testunit_states, ("fixture_unit_no",)),
    (eg.flow_active_components, ("tray_slot",)),
    (eg.flow_product_route_logs, ("tray_slot",)),
    (eg.test_records, ("station_no", "fixture_unit_no")),
)


def _sqlite_user_version(active) -> int:
    row = _execute_sql(active, "PRAGMA user_version").fetchone()
    return int(row[0]) if row is not None and row[0] is not None else 0


def _rebuild_table_shifted(active, table, shift_columns: tuple[str, ...]) -> bool:
    """按最新表定义重建表，并把指定编号列整体减 1（NULL 保持 NULL）。"""
    table_name = str(table.name)
    if not _table_exists(active, table_name):
        return False
    existing = set(_table_columns(active, table_name))
    desired = [str(column.name) for column in table.columns]
    insert_columns = [name for name in desired if name in existing]
    if not insert_columns:
        return False
    select_expressions = []
    for name in insert_columns:
        if name in shift_columns:
            select_expressions.append(f"CASE WHEN {name} IS NULL THEN NULL WHEN {name} > 0 THEN {name} - 1 ELSE {name} END")
        else:
            select_expressions.append(_legacy_result_int_sql(table_name, name) or name)
    old_name = f"{table_name}__zero_based_old"
    if _table_exists(active, old_name):
        _execute_sql(active, f"DROP TABLE {old_name}")
    _execute_sql(active, f"ALTER TABLE {table_name} RENAME TO {old_name}")
    ddl = str(CreateTable(table).compile(dialect=sqlite.dialect()))
    _execute_sql(active, ddl)
    _execute_sql(
        active,
        f"INSERT INTO {table_name} ({', '.join(insert_columns)}) "
        f"SELECT {', '.join(select_expressions)} FROM {old_name}",
    )
    _execute_sql(active, f"DROP TABLE {old_name}")
    for index in table.indexes:
        _execute_sql(active, str(CreateIndex(index).compile(dialect=sqlite.dialect())))
    return True


def _shift_station_fixtures_json(active) -> bool:
    """把 process_step_resources.station_fixtures_json 中的工位号从 1 基改为 0 基。"""
    if not _table_exists(active, "process_step_resources"):
        return False
    if "station_fixtures_json" not in set(_table_columns(active, "process_step_resources")):
        return False
    rows = _execute_sql(
        active,
        "SELECT id, station_fixtures_json FROM process_step_resources",
    ).fetchall()
    changed = False
    for row in rows:
        raw = row[1]
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(parsed, list):
            continue
        converted = []
        dirty = False
        for item in parsed:
            if not isinstance(item, dict):
                converted.append(item)
                continue
            normalized = dict(item)
            try:
                station_no = int(normalized.get("station_no"))
            except (TypeError, ValueError):
                station_no = None
            if station_no is not None and station_no > 0:
                normalized["station_no"] = station_no - 1
                dirty = True
            converted.append(normalized)
        if not dirty:
            continue
        payload = json.dumps(converted, ensure_ascii=False)
        _execute_sql(
            active,
            "UPDATE process_step_resources SET station_fixtures_json = "
            f"{_sql_literal(payload)} WHERE id = {int(row[0])}",
        )
        changed = True
    return changed


def ensure_zero_based_numbering(*, conn: Conn | None = None) -> bool:
    """把旧库的工位号 / 治具测试单元号 / 载具仓位从 1 基平移为 0 基（只执行一次）。

    station_count、unit_count、capacity 是数量，保持 >= 1 不变。
    """
    def _run(active) -> bool:
        if _sqlite_user_version(active) >= ZERO_BASED_NUMBERING_VERSION:
            return False
        for table, columns in _ZERO_BASED_TABLES:
            _rebuild_table_shifted(active, table, columns)
        _shift_station_fixtures_json(active)
        _execute_sql(active, f"PRAGMA user_version = {ZERO_BASED_NUMBERING_VERSION}")
        return True

    if conn is not None:
        return _run(conn)
    with _sqlite_rebuild_session() as active:
        return _run(active)
