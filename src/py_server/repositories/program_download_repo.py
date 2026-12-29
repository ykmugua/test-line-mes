"""设备程序查询与下载解析仓储。"""

from __future__ import annotations

from typing import Any
from urllib.parse import unquote, urlparse

from sqlalchemy import exists, select

from .. import engine as eg
from .base import Conn, rows_to_dicts


def _dict(row) -> dict[str, Any]:
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)


def _attach_plan_name(conn: Conn, version_id: int, requested_plan: str | None = None) -> str:
    """无显式计划时，仅在版本只有一个未删除计划时返回其名称。"""

    plans = rows_to_dicts(
        conn.execute(
            select(eg.program_plans.c.id, eg.program_plans.c.program_plan_name)
            .where(
                eg.program_plans.c.program_version_id == int(version_id),
                eg.program_plans.c.deleted == 0,
            )
            .order_by(eg.program_plans.c.id)
        ).fetchall()
    )
    if requested_plan:
        match = next(
            (row for row in plans if str(row.get("program_plan_name") or "") == requested_plan),
            None,
        )
        return str(match.get("program_plan_name") or "") if match is not None else ""
    if len(plans) == 1:
        return str(plans[0].get("program_plan_name") or "")
    return ""


def list_version_candidates(
    conn: Conn,
    *,
    enabled_only: bool = True,
    product_name: str | None = None,
    program_code: str | None = None,
    program_version: str | None = None,
    program_plan_name: str | None = None,
) -> list[dict]:
    """列出可下载的程序版本候选，供显式解析、旧逻辑与唯一绑定解析使用。"""

    stmt = (
        select(
            eg.programs.c.id.label("program_id"),
            eg.programs.c.program_code,
            eg.programs.c.program_name,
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
    if product_name:
        stmt = stmt.where(eg.programs.c.program_name == product_name)
    if program_code:
        stmt = stmt.where(eg.programs.c.program_code == program_code)
    if program_version:
        stmt = stmt.where(eg.program_versions.c.program_version == program_version)
    if program_plan_name:
        stmt = stmt.where(
            exists(
                select(eg.program_plans.c.id).where(
                    eg.program_plans.c.program_version_id == eg.program_versions.c.id,
                    eg.program_plans.c.program_plan_name == program_plan_name,
                    eg.program_plans.c.deleted == 0,
                )
            )
        )
    rows = []
    for row in conn.execute(stmt).fetchall():
        data = _dict(row)
        data["program_enabled"] = bool(data.get("program_enabled"))
        data["version_enabled"] = bool(data.get("version_enabled"))
        data["program_plan_name"] = _attach_plan_name(
            conn,
            int(data["program_version_id"]),
            requested_plan=program_plan_name,
        )
        rows.append(data)
    return rows


def list_binding_candidates(
    conn: Conn,
    *,
    device_model: str,
    component_code: str | None = None,
    process_code: str | None = None,
    step_no: str | None = None,
    enabled_only: bool = True,
) -> list[dict]:
    """读取设备型号下的组件程序绑定候选。"""

    stmt = (
        select(
            eg.process_step_program_bindings.c.id.label("binding_id"),
            eg.components.c.component_code,
            eg.components.c.id.label("component_id"),
            eg.process_routes.c.process_code,
            eg.process_routes.c.step_no,
            eg.process_routes.c.sequence_no,
            eg.process_step_device_models.c.device_model,
            eg.program_plans.c.id.label("program_plan_id"),
            eg.program_plans.c.program_plan_name,
            eg.program_versions.c.id.label("program_version_id"),
            eg.program_versions.c.program_version,
            eg.program_versions.c.sha256,
            eg.program_versions.c.manifest_hash,
            eg.program_versions.c.manifest_json,
            eg.program_versions.c.download_url,
            eg.program_versions.c.enabled.label("version_enabled"),
            eg.programs.c.id.label("program_id"),
            eg.programs.c.program_code,
            eg.programs.c.program_name,
            eg.programs.c.enabled.label("program_enabled"),
        )
        .select_from(eg.process_step_program_bindings)
        .join(
            eg.process_step_device_models,
            eg.process_step_device_models.c.id == eg.process_step_program_bindings.c.step_device_model_id,
        )
        .join(eg.process_routes, eg.process_routes.c.id == eg.process_step_device_models.c.route_step_id)
        .join(eg.components, eg.components.c.id == eg.process_step_program_bindings.c.component_id)
        .join(eg.program_plans, eg.program_plans.c.id == eg.process_step_program_bindings.c.program_plan_id)
        .join(eg.program_versions, eg.program_versions.c.id == eg.program_plans.c.program_version_id)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .where(
            eg.process_step_device_models.c.device_model == device_model,
            eg.process_step_program_bindings.c.deleted == 0,
            eg.process_step_device_models.c.deleted == 0,
            eg.process_routes.c.deleted == 0,
            eg.components.c.deleted == 0,
            eg.program_plans.c.deleted == 0,
            eg.program_versions.c.deleted == 0,
            eg.programs.c.deleted == 0,
        )
        .order_by(
            eg.process_routes.c.sequence_no,
            eg.process_routes.c.id,
            eg.process_step_program_bindings.c.id,
        )
    )
    if component_code:
        stmt = stmt.where(eg.components.c.component_code == component_code)
    if process_code:
        stmt = stmt.where(eg.process_routes.c.process_code == process_code)
    if step_no:
        stmt = stmt.where(eg.process_routes.c.step_no == step_no)
    if enabled_only:
        stmt = stmt.where(
            eg.programs.c.enabled == 1,
            eg.program_versions.c.enabled == 1,
        )
    rows = []
    for row in conn.execute(stmt).fetchall():
        data = _dict(row)
        data["program_enabled"] = bool(data.get("program_enabled"))
        data["version_enabled"] = bool(data.get("version_enabled"))
        rows.append(data)
    return rows


def list_downloadable_versions(conn: Conn) -> list[dict]:
    """列出所有未删除且启用的程序版本，供文件归属校验。"""

    stmt = (
        select(
            eg.program_versions.c.id,
            eg.program_versions.c.download_url,
            eg.programs.c.id.label("program_id"),
        )
        .select_from(eg.program_versions)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .where(
            eg.program_versions.c.deleted == 0,
            eg.programs.c.deleted == 0,
            eg.program_versions.c.enabled == 1,
            eg.programs.c.enabled == 1,
        )
    )
    return rows_to_dicts(conn.execute(stmt).fetchall())


def find_downloadable_version_by_filename(conn: Conn, filename: str) -> dict | None:
    """按存储文件名查找未删除且启用的程序版本。"""

    target = unquote(str(filename or "").strip())
    if not target:
        return None
    for row in list_downloadable_versions(conn):
        url = str(row.get("download_url") or "")
        if not url:
            continue
        basename = unquote(urlparse(url).path.rsplit("/", 1)[-1])
        if basename == target:
            return row
    return None
