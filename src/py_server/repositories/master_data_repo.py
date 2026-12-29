"""主数据仓储：按统一库表结构读写并向 UI 返回旧字段名。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select

from .. import engine as eg
from .. import db
from . import device_station_repo, fixture_testunit_repo, process_resource_repo
from .base import Conn, rows_to_dicts, with_conn, with_read_conn


def _dict(row) -> dict:
    """读取 SQLAlchemy Row 或适配 Row 的字段字典。"""
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    if mapping is not None:
        return dict(mapping)
    keys = getattr(row, "keys", None)
    if callable(keys):
        return {key: row[key] for key in keys()}
    return dict(row)


def _rows(conn: Conn, table, order_by=None) -> list[dict[str, Any]]:
    stmt = select(table)
    if "deleted" in table.c:
        stmt = stmt.where(table.c.deleted == 0)
    if order_by is not None:
        stmt = stmt.order_by(order_by)
    return rows_to_dicts(conn.execute(stmt).fetchall())


def _replace(conn: Conn, table, rows: list[dict], fields: list[str]) -> None:
    """整表保存：按业务键恢复/新增/更新，未出现的记录软删除。"""
    if not fields:
        return
    code_field = fields[0]
    kept: set[str] = set()
    for row in rows:
        code = str(row.get(code_field) or "").strip()
        if not code:
            continue
        kept.add(code)
        existing = conn.execute(
            select(table.c.id).where(table.c[code_field] == code)
        ).fetchone()
        payload = {key: row.get(key) for key in fields if key in row}
        payload["deleted"] = 0
        if existing is None:
            conn.execute(table.insert().values(**payload))
        else:
            conn.execute(table.update().where(table.c.id == existing["id"]).values(**payload))
    conn.execute(
        table.update()
        .where(table.c[code_field].notin_(kept))
        .values(deleted=1)
    )


def _bool_rows(rows: list[dict], key: str = "enabled") -> list[dict]:
    for row in rows:
        row[key] = bool(row.get(key))
    return rows


_MASTER_ENABLED_TARGETS = {
    "steps": (eg.steps, "step_no"),
    "devices": (eg.devices, "device_code"),
    "trays": (eg.trays, "traycode"),
    "fixtures": (eg.fixtures, "fixture_code"),
    "programs": (eg.programs, "program_code"),
    "components": (eg.components, "component_code"),
    "processes": (eg.processes, "process_code"),
}
ENABLED_KEYS = frozenset(_MASTER_ENABLED_TARGETS)


def update_master_enabled(conn: Conn, key: str, record_id: str, enabled: bool) -> bool | None:
    """更新单条主数据启用状态；记录不存在时返回 None。"""
    target = _MASTER_ENABLED_TARGETS.get(key)
    if target is None:
        return None
    table, code_col = target
    stmt = select(table.c.id).where(table.c[code_col] == record_id)
    if "deleted" in table.c:
        stmt = stmt.where(table.c.deleted == 0)
    row = conn.execute(stmt).fetchone()
    if row is None:
        return None
    conn.execute(
        table.update()
        .where(table.c.id == row["id"])
        .values(enabled=1 if enabled else 0)
    )
    return bool(enabled)


# --- steps ---
def list_steps(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_steps(c)
    rows = _rows(conn, eg.steps, eg.steps.c.id)
    rows = [row for row in rows if str(row.get("remark") or "") != "内置流转标记，不显示"]
    for row in rows:
        row["enabled"] = bool(row.get("enabled"))
    return rows


def replace_steps(conn: Conn, rows: list[dict]) -> None:
    _replace(conn, eg.steps, rows, ["step_no", "step_name", "enabled", "remark"])


def delete_step(conn: Conn, step_no: str | int) -> None:
    conn.execute(eg.steps.update().where(eg.steps.c.step_no == step_no).values(deleted=1))


# --- devices ---
def list_devices(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_devices(c)
    rows = _rows(conn, eg.devices, eg.devices.c.id)
    state_map = device_station_repo.station_enabled_map(
        conn,
        [int(row["id"]) for row in rows if row.get("id") is not None],
    )
    for row in rows:
        row["enabled"] = bool(row.get("enabled"))
        row["station_count"] = max(1, int(row.get("station_count") or 1))
        row["device_id"] = row.get("device_code") or ""
        station_states = state_map.get(int(row["id"]), {}) if row.get("id") is not None else {}
        row["station_states"] = [
            {"station_no": station_no, "enabled": bool(station_states.get(station_no, True))}
            for station_no in range(0, row["station_count"])
        ]
    return rows


def replace_devices(conn: Conn, rows: list[dict]) -> None:
    cleaned = []
    for row in rows:
        try:
            station_count = int(row.get("station_count") or 1)
        except (TypeError, ValueError) as exc:
            raise ValueError("设备工位数量必须是大于 0 的整数") from exc
        if station_count <= 0:
            raise ValueError("设备工位数量必须是大于 0 的整数")
        cleaned.append({
            "device_code": row.get("device_id") or row.get("device_code"),
            "device_name": row.get("device_name") or row.get("device_id") or row.get("device_code"),
            "device_model": row.get("device_model") or "",
            "station_count": station_count,
            "enabled": int(bool(row.get("enabled", True))),
            "remark": row.get("remark") or "",
        })
    # 新版表启用外键；设备可能被程序/心跳/流转历史引用，按业务“停用旧设备”处理。
    keep = {str(row.get("device_code") or "") for row in cleaned}
    for existing in _rows(conn, eg.devices, eg.devices.c.id):
        if str(existing.get("device_code") or "") not in keep:
            conn.execute(eg.devices.update()
                         .where(eg.devices.c.device_code == existing["device_code"])
                         .values(enabled=0))
    for row in cleaned:
        exists = conn.execute(
            select(eg.devices.c.id).where(eg.devices.c.device_code == row["device_code"])
        ).fetchone()
        if exists is None:
            conn.execute(eg.devices.insert().values(**row))
        else:
            conn.execute(eg.devices.update()
                         .where(eg.devices.c.device_code == row["device_code"])
                         .values(**{k: v for k, v in row.items() if k != "device_code"}))
    device_station_repo.sync_all_device_stations(conn)


# --- trays ---
def list_trays(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_trays(c)
    return _bool_rows(_rows(conn, eg.trays, eg.trays.c.id))


def replace_trays(conn: Conn, rows: list[dict]) -> None:
    _replace(conn, eg.trays, rows, ["traycode", "tray_name", "tray_model", "capacity", "enabled", "remark"])


# --- fixtures ---
def list_fixtures(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_fixtures(c)
    rows = _bool_rows(_rows(conn, eg.fixtures, eg.fixtures.c.id))
    state_map = fixture_testunit_repo.testunit_state_map(
        conn,
        [int(row["id"]) for row in rows if row.get("id") is not None],
    )
    for row in rows:
        unit_count = max(1, int(row.get("unit_count") or 1))
        row["unit_count"] = unit_count
        unit_states = state_map.get(int(row["id"]), {}) if row.get("id") is not None else {}
        states_out = []
        for unit_no in range(0, unit_count):
            saved = unit_states.get(unit_no) or {}
            usage_count = int(saved.get("usage_count") or 0)
            raw_max = saved.get("max_usage_count")
            max_usage_count = int(raw_max) if raw_max is not None else None
            states_out.append({
                "fixture_unit_no": unit_no,
                "enabled": bool(saved.get("enabled", True)),
                "usage_count": usage_count,
                "max_usage_count": max_usage_count,
                "usage_limit_reached": bool(
                    saved.get(
                        "usage_limit_reached",
                        max_usage_count is not None and usage_count >= max_usage_count,
                    )
                ),
            })
        row["testunit_states"] = states_out
    return rows


def find_fixtures_by_number(fixture_number: str, conn: Conn | None = None) -> list[dict]:
    """按治具识别编号查找未删除治具，返回完整主数据与测试单元状态。"""
    if conn is None:
        with with_read_conn() as c:
            return find_fixtures_by_number(fixture_number, c)
    normalized = str(fixture_number or "").strip()
    if not normalized:
        return []
    return [
        row
        for row in list_fixtures(conn)
        if str(row.get("fixture_number") or "").strip() == normalized
    ]


def replace_fixtures(conn: Conn, rows: list[dict]) -> None:
    _replace(conn, eg.fixtures, rows, [
        "fixture_code", "fixture_name", "fixture_number",
        "fixture_model", "unit_count", "enabled", "remark"
    ])
    fixture_testunit_repo.sync_all_fixture_testunits(conn)


# --- programs/versions ---
def list_program_masters(conn: Conn | None = None) -> list[dict]:
    """列出程序主数据；不依赖是否已有版本，供程序页显示。"""
    if conn is None:
        with with_read_conn() as c:
            return list_program_masters(c)
    return _bool_rows(_rows(conn, eg.programs, eg.programs.c.id))

def list_programs(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_programs(c)
    programs = _rows(conn, eg.programs, eg.programs.c.id)
    versions = _rows(conn, eg.program_versions, eg.program_versions.c.id)
    result = []
    for program in programs:
        program_versions = [v for v in versions if str(v.get("program_id", "")) == str(program.get("id", ""))]
        if not program_versions:
            continue
        for version in program_versions:
            item = dict(program)
            item.update({
                "program_version": version.get("program_version", ""),
                "version_description": version.get("version_description", ""),
                "sha256": version.get("sha256", ""),
                "manifest_hash": version.get("manifest_hash", ""),
                "download_url": version.get("download_url", ""),
                "enabled": bool(program.get("enabled")),
                "version_id": version.get("id"),
            })
            result.append(item)
    return result


def find_program_business_id(conn: Conn, product: str) -> str | None:
    """按程序名或业务编号查找 program_code。"""
    row = conn.execute(
        select(eg.programs.c.program_code).where(
            (eg.programs.c.program_name == product) | (eg.programs.c.program_code == product)
        ).limit(1)
    ).fetchone()
    return None if row is None else str(row["program_code"])

def replace_programs(conn: Conn, rows: list[dict]) -> None:
    seen: set[str] = set()
    keep_versions: set[tuple[int, str]] = set()
    active_versions = _rows(conn, eg.program_versions, eg.program_versions.c.id)
    for row in rows:
        program_code = str(row.get("program_code") or "").strip()
        if not program_code or program_code in seen:
            continue
        seen.add(program_code)
        exists = conn.execute(select(eg.programs.c.id).where(eg.programs.c.program_code == program_code)).fetchone()
        values = {
            "program_name": row.get("program_name") or program_code,
            "enabled": int(bool(row.get("enabled", True))),
            "remark": row.get("remark") or "",
            "deleted": 0,
        }
        if exists is None:
            conn.execute(eg.programs.insert().values(program_code=program_code, **values))
        else:
            conn.execute(eg.programs.update().where(eg.programs.c.program_code == program_code).values(**values))
        program_id = int(conn.execute(
            select(eg.programs.c.id).where(eg.programs.c.program_code == program_code)
        ).scalar_one())
        version = str(row.get("program_version") or "").strip()
        if version:
            keep_versions.add((program_id, version))
            existing_version = conn.execute(
                select(eg.program_versions).where(
                    eg.program_versions.c.program_id == program_id,
                    eg.program_versions.c.program_version == version,
                )
            ).fetchone()
            existing_data = _dict(existing_version) if existing_version is not None else {}
            version_enabled = row.get("version_enabled")
            if version_enabled is None:
                version_enabled = existing_data.get("enabled", 1)
            version_values = {
                "version_description": row.get("version_description") or "",
                "sha256": row.get("sha256") or "",
                "manifest_hash": row.get("manifest_hash") or "",
                "download_url": row.get("download_url") or "",
                "enabled": int(bool(version_enabled)),
                "created_at": row.get("created_at") or existing_data.get("created_at") or db.utc_now_iso(),
                "deleted": 0,
            }
            if existing_version is None:
                conn.execute(eg.program_versions.insert().values(
                    program_id=program_id, program_version=version, **version_values
                ))
            else:
                conn.execute(eg.program_versions.update().where(
                    (eg.program_versions.c.program_id == program_id)
                    & (eg.program_versions.c.program_version == version)
                ).values(**version_values))
        else:
            # Master-only rows keep all existing active versions for this program.
            for existing_version in active_versions:
                if int(existing_version.get("program_id") or 0) == program_id:
                    keep_versions.add((program_id, str(existing_version.get("program_version") or "")))
    for version_row in active_versions:
        key = (int(version_row.get("program_id") or 0), str(version_row.get("program_version") or ""))
        if key in keep_versions:
            continue
        conn.execute(eg.program_versions.update().where(eg.program_versions.c.id == version_row["id"]).values(deleted=1))
    for program_row in _rows(conn, eg.programs, eg.programs.c.id):
        program_code = str(program_row.get("program_code") or "")
        if program_code in seen:
            continue
        conn.execute(eg.programs.update().where(eg.programs.c.program_code == program_code).values(deleted=1))
        conn.execute(eg.program_versions.update().where(eg.program_versions.c.program_id == int(program_row["id"])).values(deleted=1))


def create_program_for_publish(conn: Conn, program_code: str, program_name: str) -> None:
    """发布程序时如程序业务编号不存在则补建程序主数据。"""
    row = conn.execute(
        select(eg.programs.c.id).where(eg.programs.c.program_code == program_code).limit(1)
    ).fetchone()
    if row is None:
        conn.execute(eg.programs.insert().values(
            program_code=program_code,
            program_name=program_name or program_code,
            enabled=1,
            remark="",
            deleted=0,
        ))


def find_program_by_code(conn: Conn, program_code: str) -> dict[str, Any] | None:
    """按程序号读取未删除的程序主数据。"""
    row = conn.execute(
        select(eg.programs).where(
            eg.programs.c.program_code == program_code,
            eg.programs.c.deleted == 0,
        ).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def create_program_master(
    conn: Conn,
    program_code: str,
    program_name: str,
    *,
    enabled: bool = True,
    remark: str = "",
) -> None:
    """新增程序主数据。"""
    conn.execute(eg.programs.insert().values(
        program_code=program_code,
        program_name=program_name,
        enabled=1 if enabled else 0,
        remark=remark,
        deleted=0,
    ))

def upsert_program_version_for_publish(
    conn: Conn, program_code: str, program_version: str, *, sha256: str,
    manifest_hash: str, manifest_json: str, download_url: str,
    version_description: str = "", enabled: bool = True,
) -> None:
    """发布程序时写入或更新程序版本。"""
    program_id = conn.execute(
        select(eg.programs.c.id).where(eg.programs.c.program_code == program_code).limit(1)
    ).scalar_one()
    version_id = find_program_version_id(conn, int(program_id), program_version)
    values = {
        "sha256": sha256,
        "manifest_hash": manifest_hash,
        "manifest_json": manifest_json,
        "download_url": download_url,
        "version_description": version_description,
        "enabled": 1 if enabled else 0,
        "deleted": 0,
    }
    if version_id is None:
        values["created_at"] = db.utc_now_iso()
        conn.execute(eg.program_versions.insert().values(
            program_id=int(program_id), program_version=program_version, **values
        ))
    else:
        conn.execute(eg.program_versions.update().where(
            eg.program_versions.c.id == version_id
        ).values(**values))

def find_program_version_id(conn: Conn, program_id: int, program_version: str) -> int | None:
    """查找程序版本代理键。"""
    row = conn.execute(
        select(eg.program_versions.c.id).where(
            eg.program_versions.c.program_id == program_id,
            eg.program_versions.c.program_version == program_version,
        ).limit(1)
    ).fetchone()
    return None if row is None else int(row["id"])

def list_program_versions_for_device(
    conn: Conn,
    product: str | None,
    *,
    enabled_only: bool = True,
) -> list[dict]:
    """读取程序版本及程序名，供设备端程序查询使用。

    ``enabled_only=False`` 允许旧逻辑查询到停用版本，用于关闭
    ``program.download.enabled_only`` 后保持可配置行为；已删除程序/版本仍不返回。
    """
    stmt = (
        select(
            eg.programs.c.id.label("program_id"),
            eg.programs.c.program_code.label("program_code"),
            eg.programs.c.program_name.label("program_name"),
            eg.programs.c.enabled.label("program_enabled"),
            eg.program_versions.c.id.label("program_version_id"),
            eg.program_versions.c.program_version,
            eg.program_versions.c.sha256,
            eg.program_versions.c.manifest_hash,
            eg.program_versions.c.manifest_json,
            eg.program_versions.c.download_url,
            eg.program_versions.c.enabled.label("version_enabled"),
        )
        .select_from(eg.program_versions)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .where(
            eg.programs.c.deleted == 0,
            eg.program_versions.c.deleted == 0,
        )
        .order_by(eg.program_versions.c.id.desc())
    )
    if enabled_only:
        stmt = stmt.where(
            eg.programs.c.enabled == 1,
            eg.program_versions.c.enabled == 1,
        )
    if product:
        stmt = stmt.where(eg.programs.c.program_name == product)
    rows = [_dict(row) for row in conn.execute(stmt).fetchall()]
    for row in rows:
        row["program_code"] = str(row.get("program_code") or "")
        row["program_enabled"] = bool(row.get("program_enabled"))
        row["version_enabled"] = bool(row.get("version_enabled"))
        row["program_plan_name"] = _single_program_plan_name(
            conn, int(row.get("program_version_id") or 0)
        )
    return rows


def _single_program_plan_name(conn: Conn, version_id: int) -> str:
    """仅当版本只有一个未删除计划时返回计划名，供响应补充。"""
    rows = conn.execute(
        select(eg.program_plans.c.program_plan_name)
        .where(
            eg.program_plans.c.program_version_id == int(version_id),
            eg.program_plans.c.deleted == 0,
        )
        .order_by(eg.program_plans.c.id)
    ).fetchall()
    if len(rows) == 1:
        return str(rows[0][0] or "")
    return ""

def list_program_versions(conn: Conn | None = None) -> list[dict]:
    """列出程序版本；只返回文件数，不把完整 manifest_json 放进总快照。"""
    if conn is None:
        with with_read_conn() as c:
            return list_program_versions(c)
    stmt = (
        select(
            eg.program_versions.c.id,
            eg.program_versions.c.program_id,
            eg.program_versions.c.program_version,
            eg.program_versions.c.manifest_hash,
            func.json_extract(eg.program_versions.c.manifest_json, "$.fileCount").label("file_count"),
            eg.program_versions.c.version_description,
            eg.program_versions.c.download_url,
            eg.program_versions.c.sha256,
            eg.program_versions.c.enabled,
            eg.program_versions.c.created_at,
            eg.program_versions.c.deleted,
            eg.programs.c.program_code.label("program_code"),
            eg.programs.c.program_name.label("program_name"),
        )
        .select_from(eg.program_versions)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .where(eg.program_versions.c.deleted == 0, eg.programs.c.deleted == 0)
        .order_by(eg.program_versions.c.id.desc())
    )
    rows = []
    for row in conn.execute(stmt).fetchall():
        data = _dict(row)
        file_count = data.get("file_count")
        data.update({
            "program_id": int(data.get("program_id", 0)),
            "program_code": str(data.get("program_code") or ""),
            "program_name": str(data.get("program_name") or ""),
            "file_count": None if file_count is None else int(file_count),
        })
        rows.append(data)
    return rows


def find_program_version_by_id(conn: Conn, version_id: int) -> dict[str, Any] | None:
    """按代理键读取未删除的程序版本（含完整 manifest_json，仅供内部使用）。"""
    row = conn.execute(
        select(eg.program_versions).where(
            eg.program_versions.c.id == version_id,
            eg.program_versions.c.deleted == 0,
        )
    ).fetchone()
    return None if row is None else _dict(row)


def replace_program_versions(conn: Conn, rows: list[dict]) -> None:
    # 已由 replace_programs 统一维护，这里保留入口但不做破坏性删除。
    return


def list_program_history(program_name: str, conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_program_history(program_name, c)
    rows = list_programs(conn)
    return [row for row in rows if row.get("program_name") == program_name][::-1]


def delete_program_version(conn: Conn, program_code: int) -> dict | None:
    rows = list_programs(conn)
    target = next((row for row in rows if int(row.get("id") or 0) == int(program_code)), None)
    if target is None:
        return None
    return _disable_or_delete_program(conn, str(target.get("program_id") or ""))


def delete_program_version_by_version_id(conn: Conn, version_id: int) -> dict | None:
    """按程序版本主键停用或删除版本；被引用时只停用。"""
    row = conn.execute(
        select(eg.program_versions).where(eg.program_versions.c.id == version_id)
    ).fetchone()
    if row is None:
        return None
    references = process_resource_repo.program_version_references(conn, version_id)
    if references:
        labels = "；".join(
            f"工艺 {item['process_code']} 工序 {item['step_no']} 设备型号 {item['device_model']} 组件 {item['component_code']}"
            for item in references
        )
        raise ValueError(
            f"程序版本 {str(row['program_version'] or '')} 下的程序计划正被 {labels} 引用，不能删除"
        )
    data = _dict(row)
    if _version_is_referenced(conn, version_id):
        conn.execute(
            eg.program_versions.update()
            .where(eg.program_versions.c.id == version_id)
            .values(deleted=1)
        )
        return {"version_id": version_id, "disabled": True, "deleted": False}
    conn.execute(eg.program_versions.update().where(eg.program_versions.c.id == version_id).values(deleted=1))
    program_id = int(data.get("program_id") or 0)
    remaining = conn.execute(
        select(eg.program_versions.c.id).where(
            eg.program_versions.c.program_id == program_id,
            eg.program_versions.c.deleted == 0,
        ).limit(1)
    ).fetchone()
    if remaining is None:
        conn.execute(
            eg.programs.update()
            .where(eg.programs.c.id == program_id)
            .values(deleted=1)
        )
    return {"version_id": version_id, "disabled": False, "deleted": True}


def update_program_version(
    conn: Conn,
    version_id: int,
    *,
    version_description: str | None = None,
    enabled: bool | None = None,
) -> dict | None:
    """更新程序版本说明或启用状态；仅处理未删除版本。"""
    row = conn.execute(
        select(eg.program_versions).where(
            eg.program_versions.c.id == version_id,
            eg.program_versions.c.deleted == 0,
        )
    ).fetchone()
    if row is None:
        return None
    values: dict[str, Any] = {}
    if version_description is not None:
        values["version_description"] = str(version_description).strip()
    if enabled is not None:
        values["enabled"] = 1 if enabled else 0
    if values:
        conn.execute(
            eg.program_versions.update()
            .where(eg.program_versions.c.id == version_id)
            .values(**values)
        )
    updated = conn.execute(
        select(eg.program_versions).where(eg.program_versions.c.id == version_id)
    ).fetchone()
    if updated is None:
        return None
    data = _dict(updated)
    data.pop("manifest_json", None)
    return data


def _version_is_referenced(conn: Conn, version_id: int) -> bool:
    # 测试报告仍通过代理键引用程序版本；程序计划绑定由 delete_program_plan 单独检查。
    return conn.execute(
        select(eg.test_records.c.id).where(eg.test_records.c.program_version_id == version_id).limit(1)
    ).fetchone() is not None


def _program_is_referenced(conn: Conn, program_id: int) -> bool:
    for version in _rows(conn, eg.program_versions, eg.program_versions.c.id):
        if int(version.get("program_id") or 0) == program_id and _version_is_referenced(conn, int(version["id"])):
            return True
    return False


def _disable_or_delete_program(conn: Conn, program_id: int) -> dict:
    """程序删除统一改为软删除，保留外键和历史引用。"""
    conn.execute(eg.programs.update().where(eg.programs.c.id == program_id).values(deleted=1))
    conn.execute(eg.program_versions.update().where(eg.program_versions.c.program_id == program_id).values(deleted=1))
    return {"program_id": program_id, "disabled": False, "deleted": True}


# --- program plans ---

def list_program_plans(conn: Conn | None = None) -> list[dict]:
    """列出未删除的程序计划（所属程序与版本也必须未删除）。"""
    if conn is None:
        with with_read_conn() as c:
            return list_program_plans(c)
    stmt = (
        select(
            eg.program_plans.c.id,
            eg.program_plans.c.program_version_id,
            eg.program_plans.c.program_plan_name,
            eg.program_versions.c.program_version,
            eg.programs.c.program_code,
            eg.programs.c.program_name,
        )
        .select_from(eg.program_plans)
        .join(eg.program_versions, eg.program_versions.c.id == eg.program_plans.c.program_version_id)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .where(
            eg.program_plans.c.deleted == 0,
            eg.program_versions.c.deleted == 0,
            eg.programs.c.deleted == 0,
        )
        .order_by(eg.program_plans.c.program_version_id, eg.program_plans.c.id)
    )
    return [
        {
            "id": int(row["id"]),
            "program_version_id": int(row["program_version_id"]),
            "program_code": str(row["program_code"] or ""),
            "program_version": str(row["program_version"] or ""),
            "program_name": str(row["program_name"] or ""),
            "program_plan_name": str(row["program_plan_name"] or ""),
        }
        for row in conn.execute(stmt).fetchall()
    ]


def replace_program_plans(conn: Conn, rows: list[dict]) -> None:
    """整表写入程序计划，主要用于初始化/演示主数据；同名软删除记录会恢复。"""
    versions = {
        (str(item.get("program_code") or ""), str(item.get("program_version") or "")): item
        for item in list_program_versions(conn)
    }
    existing = {}
    all_plans = conn.execute(select(eg.program_plans)).fetchall()
    for item in all_plans:
        data = _dict(item)
        existing[(int(data["program_version_id"]), str(data["program_plan_name"] or ""))] = data
    kept: set[tuple[int, str]] = set()
    for row in rows:
        program_code = str(row.get("program_code") or "")
        version = str(row.get("program_version") or "")
        name = str(row.get("program_plan_name") or "").strip()
        version_row = versions.get((program_code, version))
        if version_row is None or not name:
            continue
        key = (int(version_row["id"]), name)
        kept.add(key)
        if key in existing:
            conn.execute(
                eg.program_plans.update()
                .where(eg.program_plans.c.id == int(existing[key]["id"]))
                .values(deleted=0)
            )
        else:
            conn.execute(
                eg.program_plans.insert().values(
                    program_version_id=int(version_row["id"]),
                    program_plan_name=name,
                    deleted=0,
                )
            )
    for key, item in existing.items():
        if key not in kept and int(item.get("deleted") or 0) == 0:
            conn.execute(
                eg.program_plans.update()
                .where(eg.program_plans.c.id == int(item["id"]))
                .values(deleted=1)
            )


def add_program_plan(conn: Conn, version_id: int, program_plan_name: str) -> dict | None:
    """新增程序计划；同名已删除记录会被恢复，重名或名称为空抛 ValueError。"""
    name = str(program_plan_name or "").strip()
    if not name:
        raise ValueError("程序计划名称不能为空")
    version = conn.execute(
        select(
            eg.program_versions.c.id,
            eg.program_versions.c.program_version,
            eg.programs.c.program_code,
            eg.programs.c.program_name,
        )
        .select_from(eg.program_versions)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .where(
            eg.program_versions.c.id == int(version_id),
            eg.program_versions.c.deleted == 0,
            eg.programs.c.deleted == 0,
        )
    ).fetchone()
    if version is None:
        return None
    existing = conn.execute(
        select(eg.program_plans).where(
            eg.program_plans.c.program_version_id == int(version_id),
            eg.program_plans.c.program_plan_name == name,
        )
    ).fetchone()
    if existing is not None:
        if int(existing.get("deleted") or 0) == 0:
            raise ValueError(f"程序计划 {name} 已存在")
        conn.execute(
            eg.program_plans.update()
            .where(eg.program_plans.c.id == existing["id"])
            .values(deleted=0)
        )
        plan_id = int(existing["id"])
    else:
        conn.execute(
            eg.program_plans.insert().values(
                program_version_id=int(version_id),
                program_plan_name=name,
                deleted=0,
            )
        )
        plan_id = conn.lastrowid
        if plan_id is None:
            inserted = conn.execute(
                select(eg.program_plans.c.id).where(
                    eg.program_plans.c.program_version_id == int(version_id),
                    eg.program_plans.c.program_plan_name == name,
                )
            ).fetchone()
            plan_id = int(inserted["id"])
    return {
        "id": int(plan_id),
        "program_version_id": int(version_id),
        "program_code": str(version["program_code"] or ""),
        "program_version": str(version["program_version"] or ""),
        "program_name": str(version["program_name"] or ""),
        "program_plan_name": name,
        "deleted": 0,
    }


def update_program_plan(
    conn: Conn,
    version_id: int,
    plan_id: int,
    program_plan_name: str,
) -> dict | None:
    """原地修改程序计划名称；保留主键，已引用计划也可改名。"""
    name = str(program_plan_name or "").strip()
    if not name:
        raise ValueError("程序计划名称不能为空")
    version = conn.execute(
        select(
            eg.program_versions.c.id,
            eg.program_versions.c.program_version,
            eg.programs.c.program_code,
            eg.programs.c.program_name,
        )
        .select_from(eg.program_versions)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .where(
            eg.program_versions.c.id == int(version_id),
            eg.program_versions.c.deleted == 0,
            eg.programs.c.deleted == 0,
        )
    ).fetchone()
    if version is None:
        return None
    row = conn.execute(
        select(eg.program_plans).where(
            eg.program_plans.c.id == int(plan_id),
            eg.program_plans.c.program_version_id == int(version_id),
            eg.program_plans.c.deleted == 0,
        )
    ).fetchone()
    if row is None:
        return None
    collision = conn.execute(
        select(eg.program_plans.c.id).where(
            eg.program_plans.c.program_version_id == int(version_id),
            eg.program_plans.c.program_plan_name == name,
            eg.program_plans.c.id != int(plan_id),
        )
    ).fetchone()
    if collision is not None:
        raise ValueError(f"程序计划 {name} 已存在")
    if name != str(row["program_plan_name"] or ""):
        conn.execute(
            eg.program_plans.update()
            .where(eg.program_plans.c.id == int(plan_id))
            .values(program_plan_name=name)
        )
    return {
        "id": int(plan_id),
        "program_version_id": int(version_id),
        "program_code": str(version["program_code"] or ""),
        "program_version": str(version["program_version"] or ""),
        "program_name": str(version["program_name"] or ""),
        "program_plan_name": name,
        "deleted": 0,
    }


def delete_program_plan(conn: Conn, version_id: int, plan_id: int) -> dict | None:
    """软删除程序计划；被有效组件程序绑定引用时拒绝，不存在返回 None。"""
    row = conn.execute(
        select(eg.program_plans).where(
            eg.program_plans.c.id == int(plan_id),
            eg.program_plans.c.program_version_id == int(version_id),
            eg.program_plans.c.deleted == 0,
        )
    ).fetchone()
    if row is None:
        return None
    references = process_resource_repo.program_plan_references(conn, int(plan_id))
    if references:
        labels = "；".join(
            f"工艺 {item['process_code']} 工序 {item['step_no']} 设备型号 {item['device_model']} 组件 {item['component_code']}"
            for item in references
        )
        raise ValueError(
            f"程序计划 {str(row['program_plan_name'] or '')} 正被 {labels} 引用，不能删除"
        )
    conn.execute(
        eg.program_plans.update()
        .where(eg.program_plans.c.id == int(plan_id))
        .values(deleted=1)
    )
    return {
        "id": int(row["id"]),
        "program_version_id": int(row["program_version_id"]),
        "program_plan_name": str(row["program_plan_name"] or ""),
        "deleted": 1,
    }


# --- processes/routes/resources/products ---

def _id_by_code(conn: Conn, table, code_col: str, code: str) -> int | None:
    if not code:
        return None
    row = conn.execute(select(table.c.id).where(table.c[code_col] == code)).fetchone()
    return int(row[0]) if row is not None else None

def list_products(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_products(c)
    rows = _rows(conn, eg.components, eg.components.c.id)
    return _bool_rows(rows)


def replace_products(conn: Conn, rows: list[dict]) -> None:
    keep = {str(row.get("component_code") or "") for row in rows}
    for row in rows:
        values = {
            "component_name": row.get("component_name") or row.get("component_code") or "",
            "remark": row.get("remark") or "",
            "enabled": int(bool(row.get("enabled", True))),
            "created_at": row.get("created_at") or db.utc_now_iso(),
            "updated_at": row.get("updated_at") or "",
            "deleted": 0,
        }
        exists = conn.execute(select(eg.components.c.id)
                              .where(eg.components.c.component_code == row.get("component_code"))
                              ).fetchone()
        if exists is None:
            conn.execute(eg.components.insert().values(component_code=row.get("component_code"), **values))
        else:
            conn.execute(eg.components.update()
                         .where(eg.components.c.component_code == row.get("component_code"))
                         .values(**values))
    conn.execute(
        eg.components.update()
        .where(eg.components.c.component_code.notin_(keep))
        .values(deleted=1)
    )


def list_processes(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_processes(c)
    availability = process_resource_repo.process_available_component_codes(conn)
    rows = _rows(conn, eg.processes, eg.processes.c.id)
    for row in rows:
        row.pop("component_no", None)
        row["available_component_codes"] = availability.get(str(row.get("process_code") or ""), [])
    return _bool_rows(rows)


def replace_processes(conn: Conn, rows: list[dict]) -> None:
    existing = {
        int(row["id"]): row
        for row in rows_to_dicts(conn.execute(select(eg.processes)).fetchall())
    }
    kept_ids: set[int] = set()
    for row in rows:
        row_id = row.get("id")
        existing_by_id = existing.get(int(row_id)) if row_id not in (None, "") else None
        code = str(row.get("process_code") or "").strip()
        existing_by_code = next(
            (item for item in existing.values() if str(item.get("process_code") or "") == code),
            None,
        )
        current = existing_by_id or existing_by_code
        if current is None:
            if not code:
                continue
            conn.execute(eg.processes.insert().values(
                process_code=code,
                process_name=row.get("process_name") or code,
                enabled=int(bool(row.get("enabled", True))),
                remark=row.get("remark") or "",
                created_at=row.get("created_at") or db.utc_now_iso(),
                updated_at=row.get("updated_at") or "",
                deleted=0,
            ))
            inserted = conn.execute(
                select(eg.processes.c.id).where(eg.processes.c.process_code == code)
            ).fetchone()
            if inserted is not None:
                kept_ids.add(int(inserted[0]))
            continue
        current_id = int(current["id"])
        kept_ids.add(current_id)
        resolved_code = code or str(current.get("process_code") or "")
        conn.execute(
            eg.processes.update()
            .where(eg.processes.c.id == current_id)
            .values(
                process_code=resolved_code,
                process_name=row.get("process_name") or resolved_code,
                enabled=int(bool(row.get("enabled", True))),
                remark=row.get("remark") or "",
                updated_at=row.get("updated_at") or current.get("updated_at") or db.utc_now_iso(),
                deleted=0,
            )
        )
        if resolved_code != str(current.get("process_code") or ""):
            conn.execute(
                eg.process_routes.update()
                .where(eg.process_routes.c.process_id == current_id)
                .values(process_code=resolved_code)
            )
    for current_id, current in existing.items():
        if current_id in kept_ids:
            continue
        route_ids = [
            int(item["id"])
            for item in conn.execute(
                select(eg.process_routes.c.id).where(eg.process_routes.c.process_id == current_id)
            ).fetchall()
        ]
        process_resource_repo.soft_delete_route_resources(conn, route_ids)
        conn.execute(
            eg.process_routes.update()
            .where(eg.process_routes.c.process_id == current_id)
            .values(deleted=1)
        )
        conn.execute(
            eg.processes.update().where(eg.processes.c.id == current_id).values(deleted=1)
        )

def list_process_routes(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_process_routes(c)
    routes = _rows(conn, eg.process_routes, eg.process_routes.c.id)
    return [
        {
            "id": route["id"],
            "process_code": route["process_code"],
            "sequence_no": route["sequence_no"],
            "step_no": route["step_no"],
            "remark": route.get("remark") or "",
            "created_at": route.get("created_at") or db.utc_now_iso(),
        }
        for route in routes
    ]


def replace_process_routes(conn: Conn, rows: list[dict]) -> None:
    existing = {
        int(row["id"]): row
        for row in rows_to_dicts(conn.execute(select(eg.process_routes)).fetchall())
    }
    kept_ids: set[int] = set()
    for row in rows:
        process_code = str(row.get("process_code") or "").strip()
        step_no = str(row.get("step_no") or "").strip()
        if not process_code or not step_no:
            continue
        sequence_no = int(row.get("sequence_no") or 0)
        if not sequence_no and step_no.isdigit():
            sequence_no = int(step_no)
        process_id = _id_by_code(conn, eg.processes, "process_code", process_code)
        step_id = _id_by_code(conn, eg.steps, "step_no", step_no)
        if process_id is None:
            raise ValueError(f"工艺 {process_code} 不存在")
        if step_id is None:
            raise ValueError(f"工序 {step_no} 不存在")
        row_id = row.get("id")
        current = existing.get(int(row_id)) if row_id not in (None, "") else None
        if current is None:
            current = next(
                (
                    item for item in existing.values()
                    if str(item.get("process_code") or "") == process_code
                    and str(item.get("step_no") or "") == step_no
                ),
                None,
            )
        values = {
            "process_id": process_id,
            "process_code": process_code,
            "sequence_no": sequence_no,
            "step_id": step_id,
            "step_no": step_no,
            "remark": str(row.get("remark") or ""),
            "deleted": 0,
        }
        if current is None:
            conn.execute(eg.process_routes.insert().values(
                **values,
                created_at=row.get("created_at") or db.utc_now_iso(),
            ))
            inserted = conn.execute(
                select(eg.process_routes.c.id).where(
                    eg.process_routes.c.process_code == process_code,
                    eg.process_routes.c.step_no == step_no,
                )
            ).fetchone()
            if inserted is not None:
                kept_ids.add(int(inserted[0]))
        else:
            current_id = int(current["id"])
            kept_ids.add(current_id)
            conn.execute(
                eg.process_routes.update()
                .where(eg.process_routes.c.id == current_id)
                .values(
                    **values,
                    created_at=row.get("created_at") or current.get("created_at") or db.utc_now_iso(),
                )
            )
    removed_ids = [current_id for current_id in existing if current_id not in kept_ids]
    if removed_ids:
        conn.execute(
            eg.process_routes.update()
            .where(eg.process_routes.c.id.in_(removed_ids))
            .values(deleted=1)
        )
        process_resource_repo.soft_delete_route_resources(conn, removed_ids)

def snapshot(conn: Conn | None = None) -> dict:
    if conn is None:
        with with_read_conn() as c:
            return snapshot(c)
    return {
        "steps": list_steps(conn),
        "devices": list_devices(conn),
        "trays": list_trays(conn),
        "fixtures": list_fixtures(conn),
        "programs": list_program_masters(conn),
        "program_versions": list_program_versions(conn),
        "program_plans": list_program_plans(conn),
        "components": list_products(conn),
        "processes": list_processes(conn),
        "process_routes": list_process_routes(conn),
        "process_step_device_models": process_resource_repo.list_process_step_device_models(conn),
        "process_step_station_fixtures": process_resource_repo.list_process_step_station_fixtures(conn),
        "process_step_program_bindings": process_resource_repo.list_process_step_program_bindings(conn),
        "process_step_tray_models": process_resource_repo.list_process_step_tray_models(conn),
    }


# --- 内部反查辅助：供 application 层解析代理键，不直接拼 SQL ---
def find_component_by_code(conn: Conn, component_code: str) -> dict[str, Any] | None:
    """按组件业务编号读取主数据（含软删除标记，供上层判定）。"""

    row = conn.execute(
        select(eg.components).where(eg.components.c.component_code == component_code).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def find_device_by_code(conn: Conn, device_code: str) -> dict[str, Any] | None:
    """按设备编号读取设备主数据（含软删除/启用标记）。"""

    row = conn.execute(
        select(eg.devices).where(eg.devices.c.device_code == device_code).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def find_fixture_by_code(conn: Conn, fixture_code: str) -> dict[str, Any] | None:
    """按治具码读取治具主数据（含软删除/启用标记）。"""

    row = conn.execute(
        select(eg.fixtures).where(eg.fixtures.c.fixture_code == fixture_code).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def find_process_by_code(conn: Conn, process_code: str) -> dict[str, Any] | None:
    """按工艺编号读取工艺主数据。"""

    row = conn.execute(
        select(eg.processes).where(eg.processes.c.process_code == process_code).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def find_step_by_code(conn: Conn, step_no: str) -> dict[str, Any] | None:
    """按工序号读取工序主数据。"""

    row = conn.execute(
        select(eg.steps).where(eg.steps.c.step_no == step_no).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def find_program_by_code_any(conn: Conn, program_code: str) -> dict[str, Any] | None:
    """按程序号读取程序记录，不过滤软删除，交由上层校验模块判定。"""

    row = conn.execute(
        select(eg.programs).where(eg.programs.c.program_code == program_code).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def find_program_version_any(
    conn: Conn,
    program_id: int,
    program_version: str,
) -> dict[str, Any] | None:
    """读取指定程序下的版本记录，不过滤软删除。"""

    row = conn.execute(
        select(eg.program_versions).where(
            eg.program_versions.c.program_id == int(program_id),
            eg.program_versions.c.program_version == program_version,
        ).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def find_program_plan_any(
    conn: Conn,
    program_version_id: int,
    program_plan_name: str,
) -> dict[str, Any] | None:
    """读取指定版本下的程序计划，不过滤软删除。"""

    row = conn.execute(
        select(eg.program_plans).where(
            eg.program_plans.c.program_version_id == int(program_version_id),
            eg.program_plans.c.program_plan_name == program_plan_name,
        ).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def find_program_plan_row(
    conn: Conn,
    program_version_id: int,
    program_plan_name: str,
) -> dict[str, Any] | None:
    """兼容短名称：读取指定版本下的程序计划（含软删除标记）。"""

    return find_program_plan_any(conn, program_version_id, program_plan_name)
