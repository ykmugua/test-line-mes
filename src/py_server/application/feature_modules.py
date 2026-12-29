"""功能模块配置用例：目录读取、生效解析、覆盖写入与审计编排。"""

from __future__ import annotations

from typing import Any

from .. import db
from ..domain import FeatureDisabledError
from ..domain.feature_modules import (
    CATEGORY_LABELS,
    SCOPE_LABELS,
    FeatureModuleDefinition,
    ModuleResolution,
    catalog,
    get_definition,
    resolve_modules as _resolve_domain_modules,
)
from ..repositories import feature_module_repo
from ..repositories.base import Conn


def _setting_row(rows: list[dict], module_key: str, scope_type: str, scope_id: str) -> dict | None:
    for row in rows:
        if (
            str(row.get("module_key") or "") == module_key
            and str(row.get("scope_type") or "") == scope_type
            and str(row.get("scope_id") or "") == scope_id
        ):
            return row
    return None


def _overrides(rows: list[dict]) -> dict[tuple[str, str, str], bool]:
    return {
        (
            str(row.get("module_key") or ""),
            str(row.get("scope_type") or ""),
            str(row.get("scope_id") or ""),
        ): bool(row.get("enabled"))
        for row in rows
    }


def resolve_feature_modules(
    *,
    process_code: str = "",
    step_no: str = "",
    conn: Conn | None = None,
) -> dict[str, ModuleResolution]:
    """解析指定工艺/工序上下文下的全部模块生效值。"""

    rows = feature_module_repo.list_settings(conn)
    return _resolve_domain_modules(
        _overrides(rows),
        process_code=str(process_code or ""),
        step_no=str(step_no or ""),
    )


def is_feature_enabled(
    key: str,
    *,
    process_code: str = "",
    step_no: str = "",
    conn: Conn | None = None,
) -> bool:
    """读取单个模块的生效值。"""

    resolution = resolve_feature_modules(
        process_code=process_code,
        step_no=step_no,
        conn=conn,
    ).get(str(key))
    return bool(resolution and resolution.effective)


def assert_feature_enabled(
    key: str,
    *,
    process_code: str = "",
    step_no: str = "",
    conn: Conn | None = None,
) -> None:
    """要求模块生效；关闭时抛出 403 业务异常。"""

    resolution = resolve_feature_modules(
        process_code=process_code,
        step_no=step_no,
        conn=conn,
    ).get(str(key))
    if resolution is not None and resolution.effective:
        return
    definition = get_definition(key)
    name = definition.name if definition is not None else str(key)
    raise FeatureDisabledError(f"{name}功能已关闭")


def _scope_setting_payload(
    definition: FeatureModuleDefinition,
    rows: list[dict],
    *,
    scope_type: str,
    scope_id: str,
) -> dict | None:
    row = _setting_row(rows, definition.key, scope_type, scope_id)
    if row is None:
        return None
    return {
        "enabled": bool(row.get("enabled")),
        "updated_at": str(row.get("updated_at") or ""),
        "updated_by": str(row.get("updated_by") or ""),
    }


def _source_label(
    source: str,
    *,
    process_code: str,
    step_no: str,
) -> str:
    if source == "default":
        return "代码默认值"
    if source == "global":
        return "全局覆盖"
    if source == "process":
        return f"工艺 {process_code} 覆盖"
    if source == "step":
        return f"工序 {step_no} 覆盖"
    if source == "dependency":
        return "受依赖模块关闭影响"
    return source


def feature_catalog_payload(
    *,
    process_code: str = "",
    step_no: str = "",
) -> dict:
    """返回配置页面所需的模块目录、作用域覆盖与当前生效值。"""

    process_code = str(process_code or "").strip()
    step_no = str(step_no or "").strip()
    rows = feature_module_repo.list_settings()
    resolutions = _resolve_domain_modules(
        _overrides(rows),
        process_code=process_code,
        step_no=step_no,
    )
    modules: list[dict[str, Any]] = []
    for definition in catalog():
        resolution = resolutions[definition.key]
        settings: dict[str, dict | None] = {}
        for scope in definition.supported_scopes:
            if scope == "global":
                scope_id = ""
            elif scope == "process":
                scope_id = process_code
            elif scope == "step":
                scope_id = step_no
            else:
                continue
            if scope != "global" and not scope_id:
                settings[scope] = None
                continue
            settings[scope] = _scope_setting_payload(
                definition,
                rows,
                scope_type=scope,
                scope_id=scope_id,
            )
        modules.append(
            {
                "key": definition.key,
                "name": definition.name,
                "category": definition.category.value,
                "category_label": CATEGORY_LABELS.get(definition.category.value, definition.category.value),
                "description": definition.description,
                "default_enabled": definition.default_enabled,
                "supported_scopes": list(definition.supported_scopes),
                "dependencies": list(definition.dependencies),
                "dependency_names": [
                    get_definition(dep).name if get_definition(dep) is not None else dep
                    for dep in definition.dependencies
                ],
                "settings": settings,
                "base_value": resolution.base_value,
                "base_source": resolution.base_source,
                "base_source_label": _source_label(
                    resolution.base_source,
                    process_code=process_code,
                    step_no=step_no,
                ),
                "effective": resolution.effective,
                "effective_source": resolution.effective_source,
                "effective_source_label": _source_label(
                    resolution.effective_source,
                    process_code=process_code,
                    step_no=step_no,
                ),
                "blocked_by": list(resolution.blocked_by),
                "blocked_by_names": [
                    get_definition(dep).name if get_definition(dep) is not None else dep
                    for dep in resolution.blocked_by
                ],
            }
        )
    return {
        "scope_context": {"process_code": process_code, "step_no": step_no},
        "scope_labels": SCOPE_LABELS,
        "modules": modules,
    }


def update_feature_setting(
    module_key: str,
    *,
    scope_type: str,
    scope_id: str = "",
    enabled: bool | None,
    actor: str,
) -> dict:
    """写入或清除一条覆盖配置，并在同一事务内写审计日志。"""

    definition = get_definition(module_key)
    if definition is None:
        raise KeyError(f"未知功能模块：{module_key}")
    scope_type = str(scope_type or "").strip()
    if scope_type not in definition.supported_scopes:
        raise ValueError(f"模块 {module_key} 不支持 {scope_type or '空'} 作用域")
    scope_id = str(scope_id or "").strip()
    if scope_type == "global":
        scope_id = ""
    elif not scope_id:
        raise ValueError("工艺或工序作用域必须提供 scope_id")

    now = db.utc_now_iso()
    with db_conn() as conn:
        if scope_type == "process" and not feature_module_repo.process_exists(conn, scope_id):
            raise ValueError(f"工艺不存在：{scope_id}")
        if scope_type == "step" and not feature_module_repo.step_exists(conn, scope_id):
            raise ValueError(f"工序不存在：{scope_id}")
        existing = feature_module_repo.get_setting(conn, module_key, scope_type, scope_id)
        old_value = bool(existing.get("enabled")) if existing is not None else None
        new_value = None if enabled is None else bool(enabled)
        if old_value == new_value:
            return {
                "changed": False,
                "module_key": module_key,
                "scope_type": scope_type,
                "scope_id": scope_id,
                "old_value": old_value,
                "new_value": new_value,
                "updated_at": str((existing or {}).get("updated_at") or ""),
                "updated_by": str((existing or {}).get("updated_by") or ""),
            }
        if new_value is None:
            feature_module_repo.delete_setting(conn, module_key, scope_type, scope_id)
            setting = None
        else:
            setting = feature_module_repo.upsert_setting(
                conn,
                module_key=module_key,
                scope_type=scope_type,
                scope_id=scope_id,
                enabled=new_value,
                updated_by=actor,
                updated_at=now,
            )
        feature_module_repo.insert_audit_log(
            conn,
            module_key=module_key,
            scope_type=scope_type,
            scope_id=scope_id,
            old_value=old_value,
            new_value=new_value,
            changed_by=actor,
            changed_at=now,
        )
        return {
            "changed": True,
            "module_key": module_key,
            "scope_type": scope_type,
            "scope_id": scope_id,
            "old_value": old_value,
            "new_value": new_value,
            "updated_at": now,
            "updated_by": actor,
            "setting": _public_setting(setting) if setting else None,
        }


def _public_setting(row: dict | None) -> dict | None:
    if row is None:
        return None
    return {
        "module_key": str(row.get("module_key") or ""),
        "scope_type": str(row.get("scope_type") or ""),
        "scope_id": str(row.get("scope_id") or ""),
        "enabled": bool(row.get("enabled")),
        "updated_at": str(row.get("updated_at") or ""),
        "updated_by": str(row.get("updated_by") or ""),
    }


def list_feature_audit(
    *,
    module_key: str | None = None,
    scope_type: str | None = None,
    scope_id: str | None = None,
    limit: int = 100,
) -> list[dict]:
    """返回带有模块名称的配置审计历史。"""

    rows = feature_module_repo.list_audit_logs(
        module_key=module_key,
        scope_type=scope_type,
        scope_id=scope_id,
        limit=limit,
    )
    result = []
    for row in rows:
        definition = get_definition(str(row.get("module_key") or ""))
        scope = str(row.get("scope_type") or "")
        result.append(
            {
                **row,
                "module_name": definition.name if definition else str(row.get("module_key") or ""),
                "scope_label": SCOPE_LABELS.get(scope, scope),
                "old_value": None if row.get("old_value") is None else bool(row.get("old_value")),
                "new_value": None if row.get("new_value") is None else bool(row.get("new_value")),
            }
        )
    return result


# 延迟导入，保持 application 模块导入顺序清晰。
from ..repositories.base import with_conn as db_conn  # noqa: E402
