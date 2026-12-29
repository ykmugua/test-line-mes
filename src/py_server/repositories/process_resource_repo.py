"""工艺资源新模型：工序 -> 设备型号 -> 工位治具 / 组件程序绑定，以及工序载具型号。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from .. import engine as eg
from .base import Conn, rows_to_dicts, with_read_conn


def _dict(row) -> dict:
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    if mapping is not None:
        return dict(mapping)
    keys = getattr(row, "keys", None)
    if callable(keys):
        return {key: row[key] for key in keys()}
    return dict(row)


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _rows(conn: Conn, table, order_by=None, *, include_deleted: bool = False) -> list[dict]:
    stmt = select(table)
    if not include_deleted and "deleted" in table.c:
        stmt = stmt.where(table.c.deleted == 0)
    if order_by is not None:
        stmt = stmt.order_by(order_by)
    return rows_to_dicts(conn.execute(stmt).fetchall())


def _device_station_counts(conn: Conn) -> dict[str, int]:
    result: dict[str, int] = {}
    for row in _rows(conn, eg.devices, eg.devices.c.id):
        model = _clean(row.get("device_model"))
        if not model:
            continue
        count = max(1, int(row.get("station_count") or 1))
        result[model] = max(result.get(model, 0), count)
    return result


def _active_route(conn: Conn, *, route_step_id: int | None = None, process_code: str = "", step_no: str = "") -> dict | None:
    if route_step_id is not None and str(route_step_id).strip() != "":
        try:
            route_id = int(route_step_id)
        except (TypeError, ValueError):
            return None
        row = conn.execute(
            select(eg.process_routes).where(
                eg.process_routes.c.id == route_id,
                eg.process_routes.c.deleted == 0,
            )
        ).fetchone()
        return _dict(row) if row is not None else None
    code = _clean(process_code)
    step = _clean(step_no)
    if not code or not step:
        return None
    row = conn.execute(
        select(eg.process_routes).where(
            eg.process_routes.c.process_code == code,
            eg.process_routes.c.step_no == step,
            eg.process_routes.c.deleted == 0,
        )
    ).fetchone()
    return _dict(row) if row is not None else None


def _resolve_row_route(conn: Conn, row: dict) -> dict | None:
    return _active_route(
        conn,
        route_step_id=row.get("route_step_id"),
        process_code=str(row.get("process_code") or ""),
        step_no=str(row.get("step_no") or ""),
    )


def _active_device_model(conn: Conn, row: dict) -> dict | None:
    model_id = row.get("step_device_model_id")
    if model_id not in (None, ""):
        try:
            target_id = int(model_id)
        except (TypeError, ValueError):
            return None
        result = conn.execute(
            select(eg.process_step_device_models).where(
                eg.process_step_device_models.c.id == target_id,
                eg.process_step_device_models.c.deleted == 0,
            )
        ).fetchone()
        return _dict(result) if result is not None else None
    route = _resolve_row_route(conn, row)
    model = _clean(row.get("device_model"))
    if route is None or not model:
        return None
    result = conn.execute(
        select(eg.process_step_device_models).where(
            eg.process_step_device_models.c.route_step_id == int(route["id"]),
            eg.process_step_device_models.c.device_model == model,
            eg.process_step_device_models.c.deleted == 0,
        )
    ).fetchone()
    return _dict(result) if result is not None else None


def _resolve_component(conn: Conn, row: dict, *, require_enabled: bool = True) -> dict | None:
    component_id = row.get("component_id")
    if component_id not in (None, ""):
        try:
            target_id = int(component_id)
        except (TypeError, ValueError):
            return None
        stmt = select(eg.components).where(
            eg.components.c.id == target_id,
            eg.components.c.deleted == 0,
        )
    else:
        code = _clean(row.get("component_code"))
        if not code:
            return None
        stmt = select(eg.components).where(
            eg.components.c.component_code == code,
            eg.components.c.deleted == 0,
        )
    if require_enabled:
        stmt = stmt.where(eg.components.c.enabled == 1)
    component = conn.execute(stmt).fetchone()
    return _dict(component) if component is not None else None


def _resolve_program_plan(conn: Conn, row: dict, *, require_enabled: bool = True) -> dict | None:
    plan_id = row.get("program_plan_id")
    stmt = (
        select(
            eg.program_plans.c.id.label("program_plan_id"),
            eg.program_plans.c.program_version_id,
            eg.program_plans.c.program_plan_name,
            eg.program_versions.c.program_version,
            eg.program_versions.c.enabled.label("version_enabled"),
            eg.programs.c.id.label("program_id"),
            eg.programs.c.program_code,
            eg.programs.c.program_name,
            eg.programs.c.enabled.label("program_enabled"),
        )
        .select_from(eg.program_plans)
        .join(eg.program_versions, eg.program_versions.c.id == eg.program_plans.c.program_version_id)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .where(
            eg.program_plans.c.deleted == 0,
            eg.program_versions.c.deleted == 0,
            eg.programs.c.deleted == 0,
        )
    )
    if plan_id not in (None, ""):
        try:
            stmt = stmt.where(eg.program_plans.c.id == int(plan_id))
        except (TypeError, ValueError):
            return None
    else:
        program_code = _clean(row.get("program_code"))
        version = _clean(row.get("program_version"))
        plan_name = _clean(row.get("program_plan_name"))
        if not program_code or not version or not plan_name:
            return None
        stmt = stmt.where(
            eg.programs.c.program_code == program_code,
            eg.program_versions.c.program_version == version,
            eg.program_plans.c.program_plan_name == plan_name,
        )
    if require_enabled:
        stmt = stmt.where(
            eg.program_versions.c.enabled == 1,
            eg.programs.c.enabled == 1,
        )
    result = conn.execute(stmt).fetchone()
    return _dict(result) if result is not None else None


def _normalize_tray_models(values: Any) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        text = values.strip()
        if not text:
            return []
        values = [item.strip() for item in text.replace("，", ",").split(",") if item.strip()]
    if not isinstance(values, (list, tuple, set)):
        raise ValueError("载具型号必须是数组")
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        value = _clean(item.get("tray_model") if isinstance(item, dict) else item)
        if not value:
            continue
        if value in seen:
            raise ValueError(f"载具型号 {value} 重复")
        seen.add(value)
        result.append(value)
    return sorted(result)


def _normalize_station_fixtures(items: Any, *, device_model: str, station_limit: int) -> list[dict]:
    if items is None:
        return []
    if not isinstance(items, (list, tuple)):
        raise ValueError(f"设备型号 {device_model} 的工位治具配置必须是数组")
    result: list[dict] = []
    seen: set[int] = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"设备型号 {device_model} 的工位治具项格式不合法")
        try:
            station_no = int(item.get("station_no"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"设备型号 {device_model} 的工位号必须是非负整数") from exc
        if station_no < 0:
            raise ValueError(f"设备型号 {device_model} 的工位号必须是非负整数")
        if station_no >= station_limit:
            raise ValueError(
                f"设备型号 {device_model} 工位 {station_no + 1} 超出该型号最大工位数 {station_limit}"
            )
        if station_no in seen:
            raise ValueError(f"设备型号 {device_model} 工位 {station_no + 1} 重复")
        seen.add(station_no)
        result.append({
            "station_no": station_no,
            "fixture_model": _clean(item.get("fixture_model")),
        })
    return sorted(result, key=lambda item: item["station_no"])


def _normalize_binding(conn: Conn, item: Any, *, device_model: str) -> dict:
    if not isinstance(item, dict):
        raise ValueError(f"设备型号 {device_model} 的组件程序绑定格式不合法")
    component = _resolve_component(conn, item, require_enabled=True)
    if component is None:
        label = _clean(item.get("component_code")) or _clean(item.get("component_id")) or "未知组件"
        raise ValueError(f"组件 {label} 不存在、已删除或已停用")
    plan = _resolve_program_plan(conn, item, require_enabled=True)
    if plan is None:
        label = (
            _clean(item.get("program_plan_id"))
            or _clean(item.get("program_plan_name"))
            or "未知程序计划"
        )
        raise ValueError(f"程序计划 {label} 不存在、已删除或已失效")
    return {
        "component_id": int(component["id"]),
        "component_code": _clean(component.get("component_code")),
        "program_plan_id": int(plan["program_plan_id"]),
        "program_plan_name": _clean(plan.get("program_plan_name")),
    }


def list_process_step_device_models(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_process_step_device_models(c)
    stmt = (
        select(
            eg.process_step_device_models.c.id,
            eg.process_step_device_models.c.route_step_id,
            eg.process_step_device_models.c.device_model,
            eg.process_routes.c.process_code,
            eg.process_routes.c.step_no,
            eg.process_routes.c.sequence_no,
        )
        .select_from(eg.process_step_device_models)
        .join(eg.process_routes, eg.process_routes.c.id == eg.process_step_device_models.c.route_step_id)
        .where(
            eg.process_step_device_models.c.deleted == 0,
            eg.process_routes.c.deleted == 0,
        )
        .order_by(
            eg.process_routes.c.process_code,
            eg.process_routes.c.sequence_no,
            eg.process_step_device_models.c.device_model,
            eg.process_step_device_models.c.id,
        )
    )
    return [_dict(row) for row in conn.execute(stmt).fetchall()]


def list_process_step_station_fixtures(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_process_step_station_fixtures(c)
    stmt = (
        select(
            eg.process_step_station_fixtures.c.id,
            eg.process_step_station_fixtures.c.step_device_model_id,
            eg.process_step_station_fixtures.c.station_no,
            eg.process_step_station_fixtures.c.fixture_model,
            eg.process_step_device_models.c.route_step_id,
            eg.process_step_device_models.c.device_model,
            eg.process_routes.c.process_code,
            eg.process_routes.c.step_no,
            eg.process_routes.c.sequence_no,
        )
        .select_from(eg.process_step_station_fixtures)
        .join(
            eg.process_step_device_models,
            eg.process_step_device_models.c.id == eg.process_step_station_fixtures.c.step_device_model_id,
        )
        .join(eg.process_routes, eg.process_routes.c.id == eg.process_step_device_models.c.route_step_id)
        .where(
            eg.process_step_station_fixtures.c.deleted == 0,
            eg.process_step_device_models.c.deleted == 0,
            eg.process_routes.c.deleted == 0,
        )
        .order_by(
            eg.process_routes.c.process_code,
            eg.process_routes.c.sequence_no,
            eg.process_step_device_models.c.device_model,
            eg.process_step_station_fixtures.c.station_no,
        )
    )
    return [_dict(row) for row in conn.execute(stmt).fetchall()]


def list_process_step_program_bindings(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_process_step_program_bindings(c)
    stmt = (
        select(
            eg.process_step_program_bindings.c.id,
            eg.process_step_program_bindings.c.step_device_model_id,
            eg.process_step_program_bindings.c.component_id,
            eg.process_step_program_bindings.c.program_plan_id,
            eg.process_step_device_models.c.route_step_id,
            eg.process_step_device_models.c.device_model,
            eg.process_routes.c.process_code,
            eg.process_routes.c.step_no,
            eg.components.c.component_code,
            eg.components.c.component_name,
            eg.components.c.enabled.label("component_enabled"),
            eg.program_plans.c.program_plan_name,
            eg.program_versions.c.program_version,
            eg.program_versions.c.enabled.label("version_enabled"),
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
            eg.process_step_program_bindings.c.deleted == 0,
            eg.process_step_device_models.c.deleted == 0,
            eg.process_routes.c.deleted == 0,
            eg.components.c.deleted == 0,
            eg.program_plans.c.deleted == 0,
            eg.program_versions.c.deleted == 0,
            eg.programs.c.deleted == 0,
        )
        .order_by(
            eg.process_routes.c.process_code,
            eg.process_routes.c.sequence_no,
            eg.process_step_device_models.c.device_model,
            eg.components.c.component_code,
            eg.process_step_program_bindings.c.id,
        )
    )
    rows = []
    for row in conn.execute(stmt).fetchall():
        data = _dict(row)
        data["component_enabled"] = bool(data.get("component_enabled"))
        data["version_enabled"] = bool(data.get("version_enabled"))
        data["program_enabled"] = bool(data.get("program_enabled"))
        rows.append(data)
    return rows


def list_process_step_tray_models(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_process_step_tray_models(c)
    stmt = (
        select(
            eg.process_step_tray_models.c.id,
            eg.process_step_tray_models.c.route_step_id,
            eg.process_step_tray_models.c.tray_model,
            eg.process_routes.c.process_code,
            eg.process_routes.c.step_no,
            eg.process_routes.c.sequence_no,
        )
        .select_from(eg.process_step_tray_models)
        .join(eg.process_routes, eg.process_routes.c.id == eg.process_step_tray_models.c.route_step_id)
        .where(
            eg.process_step_tray_models.c.deleted == 0,
            eg.process_routes.c.deleted == 0,
        )
        .order_by(
            eg.process_routes.c.process_code,
            eg.process_routes.c.sequence_no,
            eg.process_step_tray_models.c.tray_model,
        )
    )
    return [_dict(row) for row in conn.execute(stmt).fetchall()]


def _component_rows(conn: Conn) -> list[dict]:
    return [
        row for row in _rows(conn, eg.components, eg.components.c.id)
        if int(row.get("enabled") or 0) == 1
    ]


def process_available_component_codes(conn: Conn | None = None) -> dict[str, list[str]]:
    """按工序绑定反推每个启用工艺可用的启用组件。"""
    if conn is None:
        with with_read_conn() as c:
            return process_available_component_codes(c)
    processes = [
        row for row in _rows(conn, eg.processes, eg.processes.c.id)
        if int(row.get("enabled") or 0) == 1
    ]
    routes = _rows(conn, eg.process_routes, eg.process_routes.c.sequence_no)
    routes_by_process: dict[str, set[int]] = {}
    for route in routes:
        code = _clean(route.get("process_code"))
        if code:
            routes_by_process.setdefault(code, set()).add(int(route["id"]))
    components = _component_rows(conn)
    stmt = (
        select(
            eg.process_routes.c.id.label("route_step_id"),
            eg.process_routes.c.process_code,
            eg.process_step_program_bindings.c.component_id,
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
            eg.process_step_program_bindings.c.deleted == 0,
            eg.process_step_device_models.c.deleted == 0,
            eg.process_routes.c.deleted == 0,
            eg.components.c.deleted == 0,
            eg.components.c.enabled == 1,
            eg.program_plans.c.deleted == 0,
            eg.program_versions.c.deleted == 0,
            eg.program_versions.c.enabled == 1,
            eg.programs.c.deleted == 0,
            eg.programs.c.enabled == 1,
        )
    )
    bound_routes: dict[tuple[str, int], set[int]] = {}
    for row in conn.execute(stmt).fetchall():
        data = _dict(row)
        code = _clean(data.get("process_code"))
        if not code:
            continue
        bound_routes.setdefault((code, int(data["component_id"])), set()).add(int(data["route_step_id"]))
    result: dict[str, list[str]] = {}
    for process in processes:
        code = _clean(process.get("process_code"))
        route_ids = routes_by_process.get(code) or set()
        if not code or not route_ids:
            continue
        usable = []
        for component in components:
            component_id = int(component["id"])
            if (bound_routes.get((code, component_id)) or set()) >= route_ids:
                usable.append(_clean(component.get("component_code")))
        result[code] = sorted(set(usable))
    return result


def usable_processes_for_component(conn: Conn, component_code: str) -> list[dict]:
    """返回启用且在每个工序都已绑定该组件的工艺。"""
    code = _clean(component_code)
    if not code:
        return []
    availability = process_available_component_codes(conn)
    usable_codes = {
        process_code for process_code, component_codes in availability.items()
        if code in component_codes
    }
    if not usable_codes:
        return []
    return [
        row for row in _rows(conn, eg.processes, eg.processes.c.id)
        if _clean(row.get("process_code")) in usable_codes
        and int(row.get("enabled") or 0) == 1
    ]


def save_process_step_configurations(conn: Conn, rows: list[dict]) -> dict:
    """按工序保存完整配置；只替换传入工序，允许未完成配置。"""
    counts = _device_station_counts(conn)
    normalized: list[dict] = []
    seen_steps: set[tuple[str, str]] = set()
    for raw in rows:
        if not isinstance(raw, dict):
            raise ValueError("工序配置行格式不合法")
        process_code = _clean(raw.get("process_code"))
        step_no = _clean(raw.get("step_no"))
        route = _active_route(
            conn,
            route_step_id=raw.get("route_step_id"),
            process_code=process_code,
            step_no=step_no,
        )
        if route is None:
            raise ValueError(f"工艺 {process_code} 工序 {step_no} 未配置路线")
        process_code = _clean(route.get("process_code"))
        step_no = _clean(route.get("step_no"))
        key = (process_code, step_no)
        if key in seen_steps:
            raise ValueError(f"工艺 {process_code} 工序 {step_no} 配置重复")
        seen_steps.add(key)
        tray_models = _normalize_tray_models(raw.get("tray_models"))
        raw_models = raw.get("device_models")
        if raw_models is None:
            raw_models = []
        if not isinstance(raw_models, (list, tuple)):
            raise ValueError(f"工艺 {process_code} 工序 {step_no} 的设备型号配置必须是数组")
        models: list[dict] = []
        seen_models: set[str] = set()
        for raw_model in raw_models:
            if not isinstance(raw_model, dict):
                raise ValueError(f"工艺 {process_code} 工序 {step_no} 的设备型号项格式不合法")
            device_model = _clean(raw_model.get("device_model"))
            if not device_model:
                raise ValueError(f"工艺 {process_code} 工序 {step_no} 的设备型号不能为空")
            if device_model not in counts:
                raise ValueError(f"设备型号 {device_model} 未在设备主数据中配置")
            if device_model in seen_models:
                raise ValueError(f"工艺 {process_code} 工序 {step_no} 的设备型号 {device_model} 重复")
            seen_models.add(device_model)
            station_fixtures = _normalize_station_fixtures(
                raw_model.get("station_fixtures"),
                device_model=device_model,
                station_limit=counts[device_model],
            )
            raw_bindings = raw_model.get("program_bindings")
            if raw_bindings is None:
                raw_bindings = raw_model.get("component_bindings")
            if raw_bindings is None:
                raw_bindings = []
            if not isinstance(raw_bindings, (list, tuple)):
                raise ValueError(f"设备型号 {device_model} 的组件程序绑定必须是数组")
            bindings: list[dict] = []
            seen_components: set[int] = set()
            for raw_binding in raw_bindings:
                binding = _normalize_binding(conn, raw_binding, device_model=device_model)
                component_id = int(binding["component_id"])
                if component_id in seen_components:
                    raise ValueError(
                        f"同一工序设备型号 {device_model} 下组件 {binding['component_code']} 只能绑定一个程序计划"
                    )
                seen_components.add(component_id)
                bindings.append(binding)
            models.append({
                "device_model": device_model,
                "station_fixtures": station_fixtures,
                "program_bindings": bindings,
            })
        normalized.append({
            "route_step_id": int(route["id"]),
            "process_code": process_code,
            "step_no": step_no,
            "tray_models": tray_models,
            "device_models": models,
        })

    total_models = 0
    total_fixtures = 0
    total_bindings = 0
    for config in normalized:
        route_id = config["route_step_id"]
        existing_trays = _rows(conn, eg.process_step_tray_models, include_deleted=True)
        by_tray = {
            _clean(row.get("tray_model")): row
            for row in existing_trays
            if int(row.get("route_step_id") or 0) == route_id
        }
        desired_trays = set(config["tray_models"])
        for tray_model in config["tray_models"]:
            existing = by_tray.get(tray_model)
            if existing is None:
                conn.execute(eg.process_step_tray_models.insert().values(
                    route_step_id=route_id,
                    tray_model=tray_model,
                    deleted=0,
                ))
            else:
                conn.execute(
                    eg.process_step_tray_models.update()
                    .where(eg.process_step_tray_models.c.id == int(existing["id"]))
                    .values(deleted=0)
                )
        for tray_model, existing in by_tray.items():
            if tray_model not in desired_trays and int(existing.get("deleted") or 0) == 0:
                conn.execute(
                    eg.process_step_tray_models.update()
                    .where(eg.process_step_tray_models.c.id == int(existing["id"]))
                    .values(deleted=1)
                )

        existing_models = _rows(conn, eg.process_step_device_models, include_deleted=True)
        by_model = {
            _clean(row.get("device_model")): row
            for row in existing_models
            if int(row.get("route_step_id") or 0) == route_id
        }
        desired_models = {item["device_model"] for item in config["device_models"]}
        for item in config["device_models"]:
            model_name = item["device_model"]
            existing_model = by_model.get(model_name)
            if existing_model is None:
                conn.execute(eg.process_step_device_models.insert().values(
                    route_step_id=route_id,
                    device_model=model_name,
                    deleted=0,
                ))
                model_row = conn.execute(
                    select(eg.process_step_device_models).where(
                        eg.process_step_device_models.c.route_step_id == route_id,
                        eg.process_step_device_models.c.device_model == model_name,
                    )
                ).fetchone()
                model_id = int(model_row["id"])
            else:
                model_id = int(existing_model["id"])
                conn.execute(
                    eg.process_step_device_models.update()
                    .where(eg.process_step_device_models.c.id == model_id)
                    .values(deleted=0)
                )
            total_models += 1

            existing_fixtures = _rows(conn, eg.process_step_station_fixtures, include_deleted=True)
            fixture_by_station = {
                int(row["station_no"]): row
                for row in existing_fixtures
                if int(row.get("step_device_model_id") or 0) == model_id
            }
            desired_stations = {int(fixture["station_no"]) for fixture in item["station_fixtures"]}
            for fixture in item["station_fixtures"]:
                existing_fixture = fixture_by_station.get(int(fixture["station_no"]))
                if existing_fixture is None:
                    conn.execute(eg.process_step_station_fixtures.insert().values(
                        step_device_model_id=model_id,
                        station_no=int(fixture["station_no"]),
                        fixture_model=fixture["fixture_model"],
                        deleted=0,
                    ))
                else:
                    conn.execute(
                        eg.process_step_station_fixtures.update()
                        .where(eg.process_step_station_fixtures.c.id == int(existing_fixture["id"]))
                        .values(fixture_model=fixture["fixture_model"], deleted=0)
                    )
                total_fixtures += 1
            for station_no, existing_fixture in fixture_by_station.items():
                if station_no not in desired_stations and int(existing_fixture.get("deleted") or 0) == 0:
                    conn.execute(
                        eg.process_step_station_fixtures.update()
                        .where(eg.process_step_station_fixtures.c.id == int(existing_fixture["id"]))
                        .values(deleted=1)
                    )

            existing_bindings = _rows(conn, eg.process_step_program_bindings, include_deleted=True)
            binding_by_component = {
                int(row["component_id"]): row
                for row in existing_bindings
                if int(row.get("step_device_model_id") or 0) == model_id
            }
            desired_components = {int(binding["component_id"]) for binding in item["program_bindings"]}
            for binding in item["program_bindings"]:
                component_id = int(binding["component_id"])
                existing_binding = binding_by_component.get(component_id)
                if existing_binding is None:
                    conn.execute(eg.process_step_program_bindings.insert().values(
                        step_device_model_id=model_id,
                        component_id=component_id,
                        program_plan_id=int(binding["program_plan_id"]),
                        deleted=0,
                    ))
                else:
                    conn.execute(
                        eg.process_step_program_bindings.update()
                        .where(eg.process_step_program_bindings.c.id == int(existing_binding["id"]))
                        .values(program_plan_id=int(binding["program_plan_id"]), deleted=0)
                    )
                total_bindings += 1
            for component_id, existing_binding in binding_by_component.items():
                if component_id not in desired_components and int(existing_binding.get("deleted") or 0) == 0:
                    conn.execute(
                        eg.process_step_program_bindings.update()
                        .where(eg.process_step_program_bindings.c.id == int(existing_binding["id"]))
                        .values(deleted=1)
                    )
        for model_name, existing_model in by_model.items():
            if model_name in desired_models:
                continue
            model_id = int(existing_model["id"])
            if int(existing_model.get("deleted") or 0) == 0:
                conn.execute(
                    eg.process_step_device_models.update()
                    .where(eg.process_step_device_models.c.id == model_id)
                    .values(deleted=1)
                )
            conn.execute(
                eg.process_step_station_fixtures.update()
                .where(
                    eg.process_step_station_fixtures.c.step_device_model_id == model_id,
                    eg.process_step_station_fixtures.c.deleted == 0,
                )
                .values(deleted=1)
            )
            conn.execute(
                eg.process_step_program_bindings.update()
                .where(
                    eg.process_step_program_bindings.c.step_device_model_id == model_id,
                    eg.process_step_program_bindings.c.deleted == 0,
                )
                .values(deleted=1)
            )
    return {
        "routes": len(normalized),
        "device_models": total_models,
        "station_fixtures": total_fixtures,
        "program_bindings": total_bindings,
    }


def replace_process_step_device_models(conn: Conn, rows: list[dict]) -> None:
    counts = _device_station_counts(conn)
    desired: dict[tuple[int, str], dict] = {}
    for raw in rows:
        if not isinstance(raw, dict):
            raise ValueError("设备型号配置行格式不合法")
        route = _resolve_row_route(conn, raw)
        model = _clean(raw.get("device_model"))
        if route is None:
            raise ValueError(f"工艺 {_clean(raw.get('process_code'))} 工序 {_clean(raw.get('step_no'))} 未配置路线")
        if not model:
            raise ValueError("设备型号不能为空")
        if model not in counts:
            raise ValueError(f"设备型号 {model} 未在设备主数据中配置")
        key = (int(route["id"]), model)
        if key in desired:
            raise ValueError(f"工序 {route['step_no']} 设备型号 {model} 重复")
        desired[key] = {"route_step_id": int(route["id"]), "device_model": model}
    existing = _rows(conn, eg.process_step_device_models, include_deleted=True)
    by_key = {(int(row["route_step_id"]), _clean(row["device_model"])): row for row in existing}
    for key, payload in desired.items():
        row = by_key.get(key)
        if row is None:
            conn.execute(eg.process_step_device_models.insert().values(**payload, deleted=0))
        else:
            conn.execute(
                eg.process_step_device_models.update()
                .where(eg.process_step_device_models.c.id == int(row["id"]))
                .values(deleted=0)
            )
    for key, row in by_key.items():
        if key in desired:
            continue
        model_id = int(row["id"])
        if int(row.get("deleted") or 0) == 0:
            conn.execute(
                eg.process_step_device_models.update()
                .where(eg.process_step_device_models.c.id == model_id)
                .values(deleted=1)
            )
        conn.execute(
            eg.process_step_station_fixtures.update()
            .where(eg.process_step_station_fixtures.c.step_device_model_id == model_id)
            .values(deleted=1)
        )
        conn.execute(
            eg.process_step_program_bindings.update()
            .where(eg.process_step_program_bindings.c.step_device_model_id == model_id)
            .values(deleted=1)
        )


def replace_process_step_station_fixtures(conn: Conn, rows: list[dict]) -> None:
    counts = _device_station_counts(conn)
    desired: dict[tuple[int, int], dict] = {}
    for raw in rows:
        if not isinstance(raw, dict):
            raise ValueError("工位治具配置行格式不合法")
        parent = _active_device_model(conn, raw)
        if parent is None:
            raise ValueError("工位治具配置引用的工序设备型号不存在")
        model = _clean(parent.get("device_model"))
        if model not in counts:
            raise ValueError(f"设备型号 {model} 未在设备主数据中配置")
        try:
            station_no = int(raw.get("station_no"))
        except (TypeError, ValueError) as exc:
            raise ValueError("工位号必须是非负整数") from exc
        if station_no < 0:
            raise ValueError("工位号必须是非负整数")
        if station_no >= counts[model]:
            raise ValueError(f"设备型号 {model} 工位 {station_no + 1} 超出该型号最大工位数 {counts[model]}")
        key = (int(parent["id"]), station_no)
        if key in desired:
            raise ValueError(f"设备型号 {model} 工位 {station_no + 1} 重复")
        desired[key] = {
            "step_device_model_id": int(parent["id"]),
            "station_no": station_no,
            "fixture_model": _clean(raw.get("fixture_model")),
        }
    existing = _rows(conn, eg.process_step_station_fixtures, include_deleted=True)
    by_key = {(int(row["step_device_model_id"]), int(row["station_no"])): row for row in existing}
    for key, payload in desired.items():
        row = by_key.get(key)
        if row is None:
            conn.execute(eg.process_step_station_fixtures.insert().values(**payload, deleted=0))
        else:
            conn.execute(
                eg.process_step_station_fixtures.update()
                .where(eg.process_step_station_fixtures.c.id == int(row["id"]))
                .values(fixture_model=payload["fixture_model"], deleted=0)
            )
    for key, row in by_key.items():
        if key not in desired and int(row.get("deleted") or 0) == 0:
            conn.execute(
                eg.process_step_station_fixtures.update()
                .where(eg.process_step_station_fixtures.c.id == int(row["id"]))
                .values(deleted=1)
            )


def replace_process_step_program_bindings(conn: Conn, rows: list[dict]) -> None:
    desired: dict[tuple[int, int], dict] = {}
    for raw in rows:
        if not isinstance(raw, dict):
            raise ValueError("组件程序绑定行格式不合法")
        parent = _active_device_model(conn, raw)
        if parent is None:
            raise ValueError("组件程序绑定引用的工序设备型号不存在")
        component = _resolve_component(conn, raw, require_enabled=True)
        if component is None:
            raise ValueError("组件不存在、已删除或已停用")
        plan = _resolve_program_plan(conn, raw, require_enabled=True)
        if plan is None:
            raise ValueError("程序计划不存在、已删除或已失效")
        key = (int(parent["id"]), int(component["id"]))
        if key in desired:
            raise ValueError(
                f"同一工序设备型号 {_clean(parent.get('device_model'))} 下组件 {_clean(component.get('component_code'))} 只能绑定一个程序计划"
            )
        desired[key] = {
            "step_device_model_id": int(parent["id"]),
            "component_id": int(component["id"]),
            "program_plan_id": int(plan["program_plan_id"]),
        }
    existing = _rows(conn, eg.process_step_program_bindings, include_deleted=True)
    by_key = {(int(row["step_device_model_id"]), int(row["component_id"])): row for row in existing}
    for key, payload in desired.items():
        row = by_key.get(key)
        if row is None:
            conn.execute(eg.process_step_program_bindings.insert().values(**payload, deleted=0))
        else:
            conn.execute(
                eg.process_step_program_bindings.update()
                .where(eg.process_step_program_bindings.c.id == int(row["id"]))
                .values(program_plan_id=payload["program_plan_id"], deleted=0)
            )
    for key, row in by_key.items():
        if key not in desired and int(row.get("deleted") or 0) == 0:
            conn.execute(
                eg.process_step_program_bindings.update()
                .where(eg.process_step_program_bindings.c.id == int(row["id"]))
                .values(deleted=1)
            )


def replace_process_step_tray_models(conn: Conn, rows: list[dict]) -> None:
    desired: dict[tuple[int, str], dict] = {}
    for raw in rows:
        if not isinstance(raw, dict):
            raise ValueError("载具型号配置行格式不合法")
        route = _resolve_row_route(conn, raw)
        if route is None:
            raise ValueError(f"工艺 {_clean(raw.get('process_code'))} 工序 {_clean(raw.get('step_no'))} 未配置路线")
        tray_model = _clean(raw.get("tray_model"))
        if not tray_model:
            raise ValueError("载具型号不能为空")
        key = (int(route["id"]), tray_model)
        if key in desired:
            raise ValueError(f"工序 {route['step_no']} 载具型号 {tray_model} 重复")
        desired[key] = {"route_step_id": int(route["id"]), "tray_model": tray_model}
    existing = _rows(conn, eg.process_step_tray_models, include_deleted=True)
    by_key = {(int(row["route_step_id"]), _clean(row["tray_model"])): row for row in existing}
    for key, payload in desired.items():
        row = by_key.get(key)
        if row is None:
            conn.execute(eg.process_step_tray_models.insert().values(**payload, deleted=0))
        else:
            conn.execute(
                eg.process_step_tray_models.update()
                .where(eg.process_step_tray_models.c.id == int(row["id"]))
                .values(deleted=0)
            )
    for key, row in by_key.items():
        if key not in desired and int(row.get("deleted") or 0) == 0:
            conn.execute(
                eg.process_step_tray_models.update()
                .where(eg.process_step_tray_models.c.id == int(row["id"]))
                .values(deleted=1)
            )


def soft_delete_route_resources(conn: Conn, route_ids: list[int]) -> None:
    ids = [int(route_id) for route_id in route_ids if str(route_id).strip()]
    if not ids:
        return
    model_ids = [
        int(row["id"])
        for row in conn.execute(
            select(eg.process_step_device_models.c.id).where(
                eg.process_step_device_models.c.route_step_id.in_(ids)
            )
        ).fetchall()
    ]
    if model_ids:
        conn.execute(
            eg.process_step_program_bindings.update()
            .where(eg.process_step_program_bindings.c.step_device_model_id.in_(model_ids))
            .values(deleted=1)
        )
        conn.execute(
            eg.process_step_station_fixtures.update()
            .where(eg.process_step_station_fixtures.c.step_device_model_id.in_(model_ids))
            .values(deleted=1)
        )
        conn.execute(
            eg.process_step_device_models.update()
            .where(eg.process_step_device_models.c.id.in_(model_ids))
            .values(deleted=1)
        )
    conn.execute(
        eg.process_step_tray_models.update()
        .where(eg.process_step_tray_models.c.route_step_id.in_(ids))
        .values(deleted=1)
    )


def move_component_bindings(conn: Conn, old_component_id: int, new_component_id: int) -> None:
    """组件号改名后，把代理键引用迁移到新组件记录，保留绑定关系。"""
    if int(old_component_id) == int(new_component_id):
        return
    conn.execute(
        eg.process_step_program_bindings.update()
        .where(eg.process_step_program_bindings.c.component_id == int(old_component_id))
        .values(component_id=int(new_component_id))
    )


def find_step_configuration(conn: Conn, process_code: str, step_no: str) -> dict | None:
    route = _active_route(conn, process_code=process_code, step_no=step_no)
    if route is None:
        return None
    models = _rows(conn, eg.process_step_device_models)
    model_rows = [row for row in models if int(row.get("route_step_id") or 0) == int(route["id"])]
    if not model_rows:
        return None
    model_by_id = {int(row["id"]): row for row in model_rows}
    fixtures = _rows(conn, eg.process_step_station_fixtures, eg.process_step_station_fixtures.c.station_no)
    station_fixtures = []
    for fixture in fixtures:
        model = model_by_id.get(int(fixture.get("step_device_model_id") or 0))
        if model is None:
            continue
        station_fixtures.append({
            "device_model": _clean(model.get("device_model")),
            "station_no": int(fixture.get("station_no") or 0),
            "fixture_model": _clean(fixture.get("fixture_model")),
        })
    trays = _rows(conn, eg.process_step_tray_models, eg.process_step_tray_models.c.tray_model)
    tray_models = tuple(
        _clean(row.get("tray_model"))
        for row in trays
        if int(row.get("route_step_id") or 0) == int(route["id"]) and _clean(row.get("tray_model"))
    )
    return {
        "station_fixtures": tuple(station_fixtures),
        "tray_model_set": tray_models,
    }


def find_step_for_station(conn: Conn, process_code: str, device_model: str, station_no: int) -> str:
    route = conn.execute(
        select(eg.process_routes.c.step_no)
        .select_from(eg.process_routes)
        .join(
            eg.process_step_device_models,
            eg.process_step_device_models.c.route_step_id == eg.process_routes.c.id,
        )
        .join(
            eg.process_step_station_fixtures,
            eg.process_step_station_fixtures.c.step_device_model_id == eg.process_step_device_models.c.id,
        )
        .where(
            eg.process_routes.c.process_code == process_code,
            eg.process_routes.c.deleted == 0,
            eg.process_step_device_models.c.device_model == device_model,
            eg.process_step_device_models.c.deleted == 0,
            eg.process_step_station_fixtures.c.station_no == int(station_no),
            eg.process_step_station_fixtures.c.deleted == 0,
        )
        .order_by(eg.process_routes.c.sequence_no, eg.process_routes.c.id)
        .limit(1)
    ).fetchone()
    return _clean(route[0]) if route is not None else ""


def program_plan_references(conn: Conn, plan_id: int) -> list[dict]:
    stmt = (
        select(
            eg.processes.c.process_code,
            eg.process_routes.c.step_no,
            eg.process_step_device_models.c.device_model,
            eg.components.c.component_code,
        )
        .select_from(eg.process_step_program_bindings)
        .join(
            eg.process_step_device_models,
            eg.process_step_device_models.c.id == eg.process_step_program_bindings.c.step_device_model_id,
        )
        .join(eg.process_routes, eg.process_routes.c.id == eg.process_step_device_models.c.route_step_id)
        .join(eg.processes, eg.processes.c.id == eg.process_routes.c.process_id)
        .join(eg.components, eg.components.c.id == eg.process_step_program_bindings.c.component_id)
        .where(
            eg.process_step_program_bindings.c.program_plan_id == int(plan_id),
            eg.process_step_program_bindings.c.deleted == 0,
            eg.process_step_device_models.c.deleted == 0,
            eg.process_routes.c.deleted == 0,
            eg.processes.c.deleted == 0,
            eg.components.c.deleted == 0,
        )
        .order_by(eg.processes.c.process_code, eg.process_routes.c.sequence_no, eg.components.c.component_code)
    )
    return [
        {
            "process_code": _clean(row["process_code"]),
            "step_no": _clean(row["step_no"]),
            "device_model": _clean(row["device_model"]),
            "component_code": _clean(row["component_code"]),
        }
        for row in conn.execute(stmt).fetchall()
    ]


def program_version_references(conn: Conn, version_id: int) -> list[dict]:
    """返回程序版本下所有程序计划被有效组件程序绑定引用的明细。"""
    plan_ids = conn.execute(
        select(eg.program_plans.c.id).where(
            eg.program_plans.c.program_version_id == int(version_id),
        )
    ).fetchall()
    references: list[dict] = []
    for plan_row in plan_ids:
        references.extend(program_plan_references(conn, int(plan_row[0])))
    return references


def find_component_program_binding(
    conn: Conn,
    *,
    process_code: str,
    step_no: str,
    device_model: str,
    component_code: str,
) -> dict | None:
    """读取指定工艺/工序/设备型号下的组件程序绑定（仅未删除关系）。"""

    stmt = (
        select(
            eg.process_step_program_bindings.c.id.label("binding_id"),
            eg.process_step_program_bindings.c.component_id.label("component_id"),
            eg.components.c.component_code.label("component_code"),
            eg.process_step_device_models.c.id.label("step_device_model_id"),
            eg.process_step_device_models.c.device_model.label("device_model"),
            eg.process_routes.c.process_code.label("process_code"),
            eg.process_routes.c.step_no.label("step_no"),
            eg.program_plans.c.id.label("program_plan_id"),
            eg.program_plans.c.program_plan_name.label("program_plan_name"),
            eg.program_versions.c.id.label("program_version_id"),
            eg.program_versions.c.program_version.label("program_version"),
            eg.program_versions.c.enabled.label("version_enabled"),
            eg.programs.c.id.label("program_id"),
            eg.programs.c.program_code.label("program_code"),
            eg.programs.c.program_name.label("program_name"),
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
            eg.process_routes.c.process_code == process_code,
            eg.process_routes.c.step_no == step_no,
            eg.process_step_device_models.c.device_model == device_model,
            eg.components.c.component_code == component_code,
            eg.process_step_program_bindings.c.deleted == 0,
            eg.process_step_device_models.c.deleted == 0,
            eg.process_routes.c.deleted == 0,
            eg.components.c.deleted == 0,
            eg.program_plans.c.deleted == 0,
            eg.program_versions.c.deleted == 0,
            eg.programs.c.deleted == 0,
        )
        .limit(1)
    )
    row = conn.execute(stmt).fetchone()
    if row is None:
        return None
    data = _dict(row)
    data["version_enabled"] = bool(data.get("version_enabled"))
    data["program_enabled"] = bool(data.get("program_enabled"))
    return data
