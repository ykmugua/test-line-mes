"""主数据接口：工序/设备/程序/组件/工艺（供页面使用）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ....repositories import fixture_testunit_repo, master_data_repo, process_resource_repo
from ....repositories.base import with_conn
from ....services.programs import get_program_version_manifest, require_program_manage
from ...websocket.dashboard import dashboard_events
from ...schemas import (
    FixtureTestUnitEnabledIn,
    FixtureTestUnitUsageLimitIn,
    MasterDataIn,
    MasterEnabledPatch,
    ProgramPlanIn,
    ProgramPlanPatch,
    ProgramVersionPatch,
)

router = APIRouter(tags=["master_data"])

# 单项读：直接返回列表（页面只需 init 时拉一次全量）
@router.get("/api/ui/master")
def get_master() -> dict:
    """获取master。"""
    return master_data_repo.snapshot()


@router.get("/api/ui/program-history")
def get_program_history(name: str) -> list[dict]:
    """获取program_history。"""
    return master_data_repo.list_program_history(name)


@router.get("/api/ui/program-versions/{version_id}/manifest")
def get_program_version_manifest_api(version_id: int) -> dict:
    """获取指定程序版本的完整程序清单。"""
    return get_program_version_manifest(version_id)


@router.delete("/api/ui/program-version/{version_id}")
def delete_program_version(version_id: int) -> dict:
    """停用或删除程序版本。"""
    require_program_manage()
    from ....repositories.base import with_conn

    try:
        with with_conn() as conn:
            result = master_data_repo.delete_program_version_by_version_id(conn, version_id)
    except ValueError as exc:
        from ....services.common import ValidationError

        raise ValidationError(str(exc)) from exc
    if result is None:
        from ....services.common import NotFoundError

        raise NotFoundError(f"程序版本 {version_id} 不存在")
    return result


@router.patch("/api/ui/program-versions/{version_id}")
def update_program_version(version_id: int, payload: ProgramVersionPatch) -> dict:
    """更新程序版本说明或启用状态。"""
    require_program_manage()
    with with_conn() as conn:
        result = master_data_repo.update_program_version(
            conn,
            version_id,
            version_description=payload.version_description,
            enabled=payload.enabled,
        )
    if result is None:
        from ....services.common import NotFoundError

        raise NotFoundError(f"程序版本 {version_id} 不存在")
    return result


@router.post("/api/ui/program-versions/{version_id}/plans")
def create_program_plan(version_id: int, payload: ProgramPlanIn) -> dict:
    """为程序版本新增程序计划；同名软删除记录会被恢复。"""
    require_program_manage()
    try:
        with with_conn() as conn:
            result = master_data_repo.add_program_plan(conn, version_id, payload.program_plan_name)
    except ValueError as exc:
        from ....services.common import ValidationError

        raise ValidationError(str(exc)) from exc
    if result is None:
        from ....services.common import NotFoundError

        raise NotFoundError(f"程序版本 {version_id} 不存在")
    return result


@router.patch("/api/ui/program-versions/{version_id}/plans/{plan_id}")
def update_program_plan(
    version_id: int,
    plan_id: int,
    payload: ProgramPlanPatch,
) -> dict:
    """原地修改程序计划名称；已引用计划仍可改名。"""
    require_program_manage()
    try:
        with with_conn() as conn:
            result = master_data_repo.update_program_plan(
                conn,
                version_id,
                plan_id,
                payload.program_plan_name,
            )
    except ValueError as exc:
        from ....services.common import ValidationError

        raise ValidationError(str(exc)) from exc
    if result is None:
        from ....services.common import NotFoundError

        raise NotFoundError(f"程序计划 {plan_id} 不存在")
    return result


@router.delete("/api/ui/program-versions/{version_id}/plans/{plan_id}")
def delete_program_plan(version_id: int, plan_id: int) -> dict:
    """软删除程序版本下的程序计划；仍被组件程序绑定时返回 400。"""
    require_program_manage()
    try:
        with with_conn() as conn:
            result = master_data_repo.delete_program_plan(conn, version_id, plan_id)
    except ValueError as exc:
        from ....services.common import ValidationError

        raise ValidationError(str(exc)) from exc
    if result is None:
        from ....services.common import NotFoundError

        raise NotFoundError(f"程序计划 {plan_id} 不存在")
    return result


@router.patch("/api/ui/master/{key}/enabled")
def update_master_enabled(key: str, payload: MasterEnabledPatch) -> dict:
    """更新单条主数据启用状态。"""
    if key == "programs":
        require_program_manage()
    if key not in master_data_repo.ENABLED_KEYS:
        from ....services.common import NotFoundError

        raise NotFoundError(f"未知主数据类型 {key}")
    with with_conn() as conn:
        result = master_data_repo.update_master_enabled(conn, key, payload.record_id, payload.enabled)
    if result is None:
        from ....services.common import NotFoundError

        raise NotFoundError(f"主数据记录 {payload.record_id} 不存在")
    return {"key": key, "record_id": payload.record_id, "enabled": result}


@router.patch("/api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/enabled")
def update_fixture_testunit_enabled(
    fixture_code: str,
    fixture_unit_no: int,
    payload: FixtureTestUnitEnabledIn,
) -> dict:
    """启用或禁用治具的单个测试单元。"""
    try:
        with with_conn() as conn:
            result = fixture_testunit_repo.set_fixture_testunit_enabled(
                fixture_code,
                fixture_unit_no,
                payload.enabled,
                conn=conn,
            )
    except ValueError as exc:
        from ....services.common import ValidationError

        raise ValidationError(str(exc)) from exc
    if result is None:
        from ....services.common import NotFoundError

        raise NotFoundError(f"治具 {fixture_code} 测试单元 {fixture_unit_no + 1} 不存在")
    dashboard_events.notify("devices")
    return result


@router.patch("/api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/usage-limit")
def update_fixture_testunit_usage_limit(
    fixture_code: str,
    fixture_unit_no: int,
    payload: FixtureTestUnitUsageLimitIn,
) -> dict:
    """设置治具测试单元的使用次数上限；null 表示不限。"""
    try:
        with with_conn() as conn:
            result = fixture_testunit_repo.set_fixture_testunit_usage_limit(
                fixture_code,
                fixture_unit_no,
                payload.max_usage_count,
                conn=conn,
            )
    except ValueError as exc:
        from ....services.common import ValidationError

        raise ValidationError(str(exc)) from exc
    if result is None:
        from ....services.common import NotFoundError

        raise NotFoundError(f"治具 {fixture_code} 测试单元 {fixture_unit_no + 1} 不存在")
    return result


@router.post("/api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/usage/reset")
def reset_fixture_testunit_usage(fixture_code: str, fixture_unit_no: int) -> dict:
    """将治具测试单元使用次数重置为 0。"""
    try:
        with with_conn() as conn:
            result = fixture_testunit_repo.reset_fixture_testunit_usage(
                fixture_code,
                fixture_unit_no,
                conn=conn,
            )
    except ValueError as exc:
        from ....services.common import ValidationError

        raise ValidationError(str(exc)) from exc
    if result is None:
        from ....services.common import NotFoundError

        raise NotFoundError(f"治具 {fixture_code} 测试单元 {fixture_unit_no + 1} 不存在")
    return result


@router.get("/api/ui/master/{key}")
def get_master_key(key: str) -> list[dict]:
    """获取master_key。"""
    getters = {
        "steps": master_data_repo.list_steps,
        "devices": master_data_repo.list_devices,
        "trays": master_data_repo.list_trays,
        "fixtures": master_data_repo.list_fixtures,
        "programs": master_data_repo.list_program_masters,
        "program_versions": master_data_repo.list_program_versions,
        "program_plans": master_data_repo.list_program_plans,
        "components": master_data_repo.list_products,
        "processes": master_data_repo.list_processes,
        "process_routes": master_data_repo.list_process_routes,
        "process_step_device_models": process_resource_repo.list_process_step_device_models,
        "process_step_station_fixtures": process_resource_repo.list_process_step_station_fixtures,
        "process_step_program_bindings": process_resource_repo.list_process_step_program_bindings,
        "process_step_tray_models": process_resource_repo.list_process_step_tray_models,
    }
    if key not in getters:
        from ....services.common import NotFoundError

        raise NotFoundError(f"未知主数据类型 {key}")
    return getters[key]()


@router.post("/api/ui/master/{key}")
def save_master_key(key: str, payload: MasterDataIn) -> dict:
    """保存主数据或工艺资源关系；工艺配置保存接口按关系表拆分。"""
    if key in {"programs", "program_versions"}:
        require_program_manage()
    old_rows: list[dict] = []
    if key in {"components", "processes"}:
        with with_conn() as conn:
            if key == "components":
                old_rows = master_data_repo.list_products(conn)
            else:
                old_rows = master_data_repo.list_processes(conn)
    setters = {
        "steps": master_data_repo.replace_steps,
        "devices": master_data_repo.replace_devices,
        "trays": master_data_repo.replace_trays,
        "fixtures": master_data_repo.replace_fixtures,
        "programs": master_data_repo.replace_programs,
        "program_versions": master_data_repo.replace_program_versions,
        "components": master_data_repo.replace_products,
        "processes": master_data_repo.replace_processes,
        "process_routes": master_data_repo.replace_process_routes,
        "process_step_device_models": process_resource_repo.replace_process_step_device_models,
        "process_step_station_fixtures": process_resource_repo.replace_process_step_station_fixtures,
        "process_step_program_bindings": process_resource_repo.replace_process_step_program_bindings,
        "process_step_tray_models": process_resource_repo.replace_process_step_tray_models,
        "process_step_configuration": process_resource_repo.save_process_step_configurations,
    }
    if key not in setters:
        from ....services.common import NotFoundError

        raise NotFoundError(f"未知主数据类型 {key}")
    if key == "processes":
        old_codes = {str(row.get("process_code") or "") for row in old_rows}
        new_codes = {str(row.get("process_code") or "") for row in payload.rows}
        for old, new in zip(old_rows, payload.rows):
            old_code = str(old.get("process_code") or "")
            new_code = str(new.get("process_code") or "")
            if (
                old_code and new_code and old_code != new_code
                and old_code not in new_codes and new_code not in old_codes
                and new.get("id") in (None, "")
            ):
                new["id"] = old.get("id")
    component_renames: dict[str, str] = {}
    process_renames: dict[str, str] = {}
    with with_conn() as conn:
        try:
            setters[key](conn, payload.rows)
        except ValueError as exc:
            from ....services.common import ValidationError

            raise ValidationError(str(exc)) from exc
        if key == "components":
            component_renames = {
                str(old.get("component_code") or ""): str(new.get("component_code") or "")
                for old, new in zip(old_rows, payload.rows)
                if old.get("component_code") and new.get("component_code")
                and str(old.get("component_code")) != str(new.get("component_code"))
            }
            for old_code, new_code in component_renames.items():
                old_component = next((row for row in old_rows if str(row.get("component_code") or "") == old_code), None)
                new_component = next(
                    (row for row in master_data_repo.list_products(conn) if str(row.get("component_code") or "") == new_code),
                    None,
                )
                if old_component and new_component and old_component.get("id") and new_component.get("id"):
                    process_resource_repo.move_component_bindings(
                        conn, int(old_component["id"]), int(new_component["id"])
                    )
        elif key == "processes":
            process_renames = {
                str(old.get("process_code") or ""): str(new.get("process_code") or "")
                for old, new in zip(old_rows, payload.rows)
                if old.get("process_code") and new.get("process_code")
                and str(old.get("process_code")) != str(new.get("process_code"))
            }
            if process_renames:
                routes = master_data_repo.list_process_routes(conn)
                route_changed = False
                for row in routes:
                    code = str(row.get("process_code") or "")
                    if code in process_renames:
                        row["process_code"] = process_renames[code]
                        route_changed = True
                if route_changed:
                    master_data_repo.replace_process_routes(conn, routes)
    if key in {
        "devices", "steps", "processes", "process_routes",
        "process_step_device_models", "process_step_station_fixtures",
        "process_step_program_bindings", "process_step_tray_models",
        "process_step_configuration",
    }:
        dashboard_events.notify("devices")
        dashboard_events.notify("metrics")
    return {"count": len(payload.rows)}
