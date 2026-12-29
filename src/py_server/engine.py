"""存储适配：按 docs/database/MES数据库总设计_外键统一代理键版 (1).xlsx 的正式表定义。

原则：外部接口使用业务编号；服务层翻译为 INTEGER 代理键；历史与当前状态同时保存业务编号/名称快照。
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine

from . import config, constants

metadata = MetaData()


def _pk() -> Column:
    return Column("id", Integer, primary_key=True, autoincrement=True)


def _fk(*, ondelete: str = "RESTRICT") -> dict:
    return {"ondelete": ondelete}


users = Table(
    "users", metadata,
    _pk(),
    Column("username", Text, nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("display_name", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint(f"role IN ({constants.ROLE_SQL_VALUES})"),
    CheckConstraint("enabled IN (0, 1)"),
)

user_sessions = Table(
    "user_sessions", metadata,
    _pk(),
    Column("user_id", Integer, nullable=False),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("expires_at", Text, nullable=False, default="", server_default=""),
    ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
)


dashboard_devices = Table(
    "dashboard_devices", metadata,
    _pk(),
    Column("process_id", Integer, nullable=False),
    Column("process_code", Text, nullable=False),
    Column("device_id", Integer, nullable=False),
    Column("device_code", Text, nullable=False),
    Column("station_no", Integer, nullable=False, default=0, server_default="0"),
    Column("visible", Integer, nullable=False, default=1, server_default="1"),
    Column("sort_order", Integer, nullable=False, default=0, server_default="0"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("process_id", "device_id", "station_no"),
    CheckConstraint("station_no >= 0"),
    CheckConstraint("visible IN (0, 1)"),
    ForeignKeyConstraint(["process_id"], ["processes.id"], **_fk()),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
)


components = Table(
    "components", metadata,
    _pk(),
    Column("component_code", Text, nullable=False, unique=True),
    Column("component_name", Text, nullable=False),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("enabled IN (0, 1)"),
)

processes = Table(
    "processes", metadata,
    _pk(),
    Column("process_code", Text, nullable=False, unique=True),
    Column("process_name", Text, nullable=False),
    Column("component_no", Integer),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("enabled IN (0, 1)"),
)

steps = Table(
    "steps", metadata,
    _pk(),
    Column("step_no", Text, nullable=False, unique=True),
    Column("step_name", Text, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("enabled IN (0, 1)"),
)

process_routes = Table(
    "process_routes", metadata,
    _pk(),
    Column("process_id", Integer, nullable=False),
    Column("process_code", Text, nullable=False),
    Column("sequence_no", Integer, nullable=False),
    Column("step_id", Integer, nullable=False),
    Column("step_no", Text, nullable=False),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    UniqueConstraint("process_id", "sequence_no"),
    UniqueConstraint("process_id", "step_id"),
    CheckConstraint("sequence_no > 0"),
    ForeignKeyConstraint(["process_id"], ["processes.id"], **_fk()),
    ForeignKeyConstraint(["step_id"], ["steps.id"], **_fk()),
)

devices = Table(
    "devices", metadata,
    _pk(),
    Column("device_code", Text, nullable=False, unique=True),
    Column("device_name", Text, nullable=False),
    Column("device_model", Text),
    Column("station_count", Integer, nullable=False, default=1, server_default="1"),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("station_count > 0"),
    CheckConstraint("enabled IN (0, 1)"),
)

trays = Table(
    "trays", metadata,
    _pk(),
    Column("traycode", Text, nullable=False, unique=True),
    Column("tray_name", Text, nullable=False),
    Column("tray_model", Text),
    Column("capacity", Integer),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("capacity IS NULL OR capacity > 0"),
    CheckConstraint("enabled IN (0, 1)"),
)

fixtures = Table(
    "fixtures", metadata,
    _pk(),
    Column("fixture_code", Text, nullable=False, unique=True),
    Column("fixture_name", Text, nullable=False),
    Column("fixture_number", Text),
    Column("fixture_model", Text),
    Column("unit_count", Integer, nullable=False, default=1, server_default="1"),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("unit_count > 0"),
    CheckConstraint("enabled IN (0, 1)"),
)

fixture_testunit_states = Table(
    "fixture_testunit_states", metadata,
    _pk(),
    Column("fixture_id", Integer, nullable=False),
    Column("fixture_unit_no", Integer, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("usage_count", Integer, nullable=False, default=0, server_default="0"),
    Column("max_usage_count", Integer),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("fixture_id", "fixture_unit_no"),
    CheckConstraint("fixture_unit_no >= 0"),
    CheckConstraint("enabled IN (0, 1)"),
    CheckConstraint("usage_count >= 0"),
    CheckConstraint("max_usage_count IS NULL OR max_usage_count > 0"),
    ForeignKeyConstraint(["fixture_id"], ["fixtures.id"], **_fk()),
)

programs = Table(
    "programs", metadata,
    _pk(),
    Column("program_code", Text, nullable=False, unique=True),
    Column("program_name", Text, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("enabled IN (0, 1)"),
)

program_versions = Table(
    "program_versions", metadata,
    _pk(),
    Column("program_id", Integer, nullable=False),
    Column("program_version", Text, nullable=False),
    Column("manifest_hash", Text),
    Column("manifest_json", Text),
    Column("version_description", Text),
    Column("download_url", Text),
    Column("sha256", Text),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    UniqueConstraint("program_id", "program_version"),
    CheckConstraint("enabled IN (0, 1)"),
    ForeignKeyConstraint(["program_id"], ["programs.id"], **_fk()),
)

program_plans = Table(
    "program_plans", metadata,
    _pk(),
    Column("program_version_id", Integer, nullable=False),
    Column("program_plan_name", Text, nullable=False),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    UniqueConstraint("program_version_id", "program_plan_name"),
    ForeignKeyConstraint(["program_version_id"], ["program_versions.id"], **_fk()),
)

process_step_device_models = Table(
    "process_step_device_models", metadata,
    _pk(),
    Column("route_step_id", Integer, nullable=False),
    Column("device_model", Text, nullable=False),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    UniqueConstraint("route_step_id", "device_model"),
    ForeignKeyConstraint(["route_step_id"], ["process_routes.id"], **_fk()),
)


process_step_station_fixtures = Table(
    "process_step_station_fixtures", metadata,
    _pk(),
    Column("step_device_model_id", Integer, nullable=False),
    Column("station_no", Integer, nullable=False),
    Column("fixture_model", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    UniqueConstraint("step_device_model_id", "station_no"),
    CheckConstraint("station_no >= 0"),
    ForeignKeyConstraint(["step_device_model_id"], ["process_step_device_models.id"], **_fk()),
)


process_step_program_bindings = Table(
    "process_step_program_bindings", metadata,
    _pk(),
    Column("step_device_model_id", Integer, nullable=False),
    Column("component_id", Integer, nullable=False),
    Column("program_plan_id", Integer, nullable=False),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    UniqueConstraint("step_device_model_id", "component_id"),
    ForeignKeyConstraint(["step_device_model_id"], ["process_step_device_models.id"], **_fk()),
    ForeignKeyConstraint(["component_id"], ["components.id"], **_fk()),
    ForeignKeyConstraint(["program_plan_id"], ["program_plans.id"], **_fk()),
)


process_step_tray_models = Table(
    "process_step_tray_models", metadata,
    _pk(),
    Column("route_step_id", Integer, nullable=False),
    Column("tray_model", Text, nullable=False),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    UniqueConstraint("route_step_id", "tray_model"),
    ForeignKeyConstraint(["route_step_id"], ["process_routes.id"], **_fk()),
)


upstream_devices = Table(
    "upstream_devices", metadata,
    _pk(),
    Column("component_id", Integer),
    Column("component_code", Text),
    Column("device_id", Integer, nullable=False),
    Column("upstream_device_id", Text, nullable=False),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    ForeignKeyConstraint(["component_id"], ["components.id"], **_fk()),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
)

variables = Table(
    "variables", metadata,
    _pk(),
    Column("key1", Text, nullable=False),
    Column("key2", Text, nullable=False, default="", server_default=""),
    Column("key3", Text, nullable=False, default="", server_default=""),
    Column("value_json", Text, nullable=False),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("key1", "key2", "key3"),
)

dashboard_device_heartbeats = Table(
    "dashboard_device_heartbeats", metadata,
    Column("device_id", Integer, primary_key=True),
    Column("station_no", Integer, primary_key=True, default=0, server_default="0"),
    Column("last_seen_at", Text, nullable=False),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("station_no >= 0"),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
)

device_station_states = Table(
    "device_station_states", metadata,
    _pk(),
    Column("device_id", Integer, nullable=False),
    Column("station_no", Integer, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("device_id", "station_no"),
    CheckConstraint("station_no >= 0"),
    CheckConstraint("enabled IN (0, 1)"),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
)

station_test_states = Table(
    "station_test_states", metadata,
    _pk(),
    Column("device_id", Integer, nullable=False),
    Column("device_code", Text, nullable=False, default="", server_default=""),
    Column("station_no", Integer, nullable=False),
    Column("fixture_unit_no", Integer, nullable=False),
    Column("barcode", Text, nullable=False, default="", server_default=""),
    Column("status", Text, nullable=False),
    Column("started_at", Text, nullable=False, default="", server_default=""),
    Column("ended_at", Text, nullable=False, default="", server_default=""),
    Column("reason", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("device_id", "station_no", "fixture_unit_no"),
    CheckConstraint("station_no >= 0"),
    CheckConstraint("fixture_unit_no >= 0"),
    CheckConstraint("status IN ('testing','pass','fail','cancel')"),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
)

dashboard_settings = Table(
    "dashboard_settings", metadata,
    Column("id", Integer, primary_key=True),
    Column("heartbeat_timeout_seconds", Integer, nullable=False, default=90, server_default="90"),
    Column("idle_threshold_seconds", Integer, nullable=False, default=300, server_default="300"),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("id = 1"),
    CheckConstraint("heartbeat_timeout_seconds > 0"),
    CheckConstraint("idle_threshold_seconds > 0"),
)

feature_module_settings = Table(
    "feature_module_settings", metadata,
    _pk(),
    Column("module_key", Text, nullable=False),
    Column("scope_type", Text, nullable=False),
    Column("scope_id", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    Column("updated_by", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("module_key", "scope_type", "scope_id"),
    CheckConstraint("scope_type IN ('global', 'process', 'step')"),
    CheckConstraint("enabled IN (0, 1)"),
)

feature_module_audit_logs = Table(
    "feature_module_audit_logs", metadata,
    _pk(),
    Column("module_key", Text, nullable=False),
    Column("scope_type", Text, nullable=False),
    Column("scope_id", Text, nullable=False, default="", server_default=""),
    Column("old_value", Integer),
    Column("new_value", Integer),
    Column("changed_by", Text, nullable=False, default="", server_default=""),
    Column("changed_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("scope_type IN ('global', 'process', 'step')"),
    CheckConstraint("old_value IS NULL OR old_value IN (0, 1)"),
    CheckConstraint("new_value IS NULL OR new_value IN (0, 1)"),
)
Index(
    "ix_feature_module_audit_module_time",
    feature_module_audit_logs.c.module_key,
    feature_module_audit_logs.c.changed_at,
)

flow_workpieces = Table(
    "flow_workpieces", metadata,
    _pk(),
    Column("barcode", Text, nullable=False, unique=True),
    Column("component_id", Integer, nullable=False),
    Column("component_code", Text, nullable=False),
    Column("workpiece_status", Text, nullable=False, default="PENDING", server_default="PENDING"),
    Column("is_locked", Integer, nullable=False, default=0, server_default="0"),
    Column("lock_reason", Text),
    Column("locked_at", Text),
    Column("lock_device_id", Integer),
    Column("lock_device_code", Text),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("workpiece_status IN ('PENDING','PASS','FAIL')"),
    CheckConstraint("is_locked IN (0, 1)"),
    ForeignKeyConstraint(["component_id"], ["components.id"], **_fk()),
    ForeignKeyConstraint(["lock_device_id"], ["devices.id"], **_fk()),
)

flow_active_components = Table(
    "flow_active_components", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False, unique=True),
    Column("current_device_id", Integer),
    Column("current_device_code", Text),
    Column("tray_id", Integer),
    Column("traycode", Text),
    Column("tray_slot", Integer),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("(tray_id IS NULL AND traycode IS NULL AND tray_slot IS NULL) OR (tray_id IS NOT NULL AND traycode IS NOT NULL AND tray_slot IS NOT NULL)"),
    CheckConstraint("tray_slot IS NULL OR tray_slot >= 0"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["current_device_id"], ["devices.id"], **_fk()),
    ForeignKeyConstraint(["tray_id"], ["trays.id"], **_fk()),
)
Index("uq_active_tray_slot", flow_active_components.c.tray_id, flow_active_components.c.tray_slot,
      unique=True, sqlite_where=(flow_active_components.c.tray_id.isnot(None)) & (flow_active_components.c.tray_slot.isnot(None)))

flow_product_overview = Table(
    "flow_product_overview", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False, unique=True),
    Column("process_id", Integer, nullable=False),
    Column("process_code", Text, nullable=False),
    Column(
        "flow_status",
        Text,
        nullable=False,
        default=constants.FLOW_STATUS_NOT_ENTERED,
        server_default=constants.FLOW_STATUS_NOT_ENTERED,
    ),
    Column("current_step_id", Integer),
    Column("current_step", Text),
    Column("next_step_id", Integer),
    Column("next_step", Text),
    Column("last_test_result", Integer),
    Column("last_test_device_id", Integer),
    Column("last_test_device_code", Text),
    Column("last_test_at", Text),
    Column("last_event_type", Text),
    Column("last_event_note", Text),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("flow_status IN ('NOT_ENTERED','IN_PROCESS','COMPLETED','OFFLINE')"),
    CheckConstraint("last_test_result IS NULL OR last_test_result IN (0,1)"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["process_id"], ["processes.id"], **_fk()),
    ForeignKeyConstraint(["current_step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["next_step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["last_test_device_id"], ["devices.id"], **_fk()),
)

test_records = Table(
    "test_records", metadata,
    _pk(),
    Column("test_no", Text, nullable=False, unique=True),
    Column("workpiece_id", Integer, nullable=True),
    Column("barcode", Text, nullable=False),
    Column("component_id", Integer),
    Column("component_code", Text),
    Column("process_id", Integer),
    Column("process_code", Text),
    Column("step_id", Integer),
    Column("step_no", Text),
    Column("device_id", Integer),
    Column("device_code", Text),
    Column("fixture_id", Integer),
    Column("station_no", Integer),
    Column("fixture_unit_no", Integer),
    Column("fixture_code", Text),
    Column("program_id", Integer),
    Column("program_code", Text),
    Column("program_version_id", Integer),
    Column("program_version", Text),
    Column("program_plan_id", Integer),
    Column("program_plan_name", Text),
    Column("program_name", Text),
    Column("test_execute_time", Text),
    Column("test_long_time", Text),
    Column("result", Integer, nullable=False),
    Column("is_final_report", Integer, nullable=False, default=0, server_default="0"),
    Column("fail_count", Integer),
    Column("fail_test_steps", Text),
    Column("create_time", Text, nullable=False, default="", server_default=""),
    CheckConstraint("result IN (0,1)"),
    CheckConstraint("is_final_report IN (0,1)"),
    CheckConstraint("station_no IS NULL OR station_no >= 0"),
    CheckConstraint("fixture_unit_no IS NULL OR fixture_unit_no >= 0"),
    CheckConstraint("fail_count IS NULL OR fail_count >= 0"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["component_id"], ["components.id"], **_fk()),
    ForeignKeyConstraint(["process_id"], ["processes.id"], **_fk()),
    ForeignKeyConstraint(["step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
    ForeignKeyConstraint(["fixture_id"], ["fixtures.id"], **_fk()),
    ForeignKeyConstraint(["program_version_id"], ["program_versions.id"], **_fk()),
    ForeignKeyConstraint(["program_id"], ["programs.id"], **_fk()),
    ForeignKeyConstraint(["program_plan_id"], ["program_plans.id"], **_fk()),
)


flow_product_route_logs = Table(
    "flow_product_route_logs", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False),
    Column("process_id", Integer),
    Column("process_code", Text),
    Column("event_type", Text, nullable=False),
    Column("from_step_id", Integer),
    Column("from_step", Text),
    Column("to_step_id", Integer),
    Column("to_step", Text),
    Column("flow_status_after", Text),
    Column("device_id", Integer),
    Column("device_code", Text),
    Column("tray_id", Integer),
    Column("traycode", Text),
    Column("tray_slot", Integer),
    Column("operator", Text),
    Column("test_record_id", Integer),
    Column("note", Text),
    Column("occurred_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("(tray_id IS NULL AND traycode IS NULL AND tray_slot IS NULL) OR (tray_id IS NOT NULL AND traycode IS NOT NULL AND tray_slot IS NOT NULL)"),
    CheckConstraint("tray_slot IS NULL OR tray_slot >= 0"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["process_id"], ["processes.id"], **_fk()),
    ForeignKeyConstraint(["from_step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["to_step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
    ForeignKeyConstraint(["tray_id"], ["trays.id"], **_fk()),
    ForeignKeyConstraint(["test_record_id"], ["test_records.id"], **_fk()),
)

flow_product_lock_logs = Table(
    "flow_product_lock_logs", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False),
    Column("action", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("operator", Text),
    Column("device_id", Integer),
    Column("device_code", Text),
    Column("occurred_at", Text, nullable=False, default="", server_default=""),
    Column("route_log_id", Integer),
    CheckConstraint("action IN ('LOCK','UNLOCK')"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
    ForeignKeyConstraint(["route_log_id"], ["flow_product_route_logs.id"], **_fk()),
)

test_record_details = Table(
    "test_record_details", metadata,
    _pk(),
    Column("record_id", Integer, nullable=False),
    *(
        Column(
            name,
            Integer if name == "test_result" else Text,
            nullable=False if name == "test_result" else True,
        )
        for name in constants.TEST_RECORD_DETAIL_TEXT_COLUMNS
    ),
    CheckConstraint("test_result IN (0,1)"),
    ForeignKeyConstraint(["record_id"], ["test_records.id"], **_fk()),
)

_engines: dict[str, Engine] = {}


def get_engine() -> Engine:
    """唯一 SQLite Engine。"""
    path = str(config.db_path())
    engine = _engines.get(path)
    if engine is None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(f"sqlite:///{path}", future=True)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

        _engines[path] = engine
    return engine


def reset_for_tests() -> None:
    _engines.clear()


def init_schema() -> None:
    metadata.create_all(get_engine())
