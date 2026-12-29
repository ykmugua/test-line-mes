"""功能模块配置服务：面向 API 的错误映射与只读/写入入口。"""

from __future__ import annotations

from ..application import feature_modules as _feature_uc
from .common import NotFoundError, ValidationError


def feature_catalog(process_code: str = "", step_no: str = "") -> dict:
    """返回模块目录与指定上下文的生效结果。"""

    return _feature_uc.feature_catalog_payload(
        process_code=process_code,
        step_no=step_no,
    )


def update_setting(
    module_key: str,
    *,
    scope_type: str,
    scope_id: str,
    enabled: bool | None,
    actor: str,
) -> dict:
    """写入或清除覆盖配置。"""

    try:
        return _feature_uc.update_feature_setting(
            module_key,
            scope_type=scope_type,
            scope_id=scope_id,
            enabled=enabled,
            actor=actor,
        )
    except KeyError as exc:
        raise NotFoundError(str(exc)) from exc
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def audit_logs(
    *,
    module_key: str | None = None,
    scope_type: str | None = None,
    scope_id: str | None = None,
    limit: int = 100,
) -> list[dict]:
    """返回配置审计日志。"""

    return _feature_uc.list_feature_audit(
        module_key=module_key,
        scope_type=scope_type,
        scope_id=scope_id,
        limit=limit,
    )


def is_enabled(key: str, *, process_code: str = "", step_no: str = "") -> bool:
    """读取指定上下文中的模块生效值。"""

    return _feature_uc.is_feature_enabled(
        key,
        process_code=process_code,
        step_no=step_no,
    )


def require_enabled(key: str, *, process_code: str = "", step_no: str = "") -> None:
    """要求模块生效，否则抛出功能关闭异常。"""

    _feature_uc.assert_feature_enabled(
        key,
        process_code=process_code,
        step_no=step_no,
    )
