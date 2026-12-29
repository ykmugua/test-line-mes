"""功能模块配置与审计接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ....services import feature_modules as services
from ....services.auth import require_admin_session
from ...schemas_feature_modules import FeatureModuleSettingIn

router = APIRouter(tags=["ui_feature_modules"])


@router.get("/api/ui/feature-modules")
def list_feature_modules(
    process_code: str | None = Query(default=None),
    step_no: str | None = Query(default=None),
) -> dict:
    """返回模块目录、作用域覆盖、生效值与继承/依赖来源。"""

    return services.feature_catalog(
        process_code=str(process_code or "").strip(),
        step_no=str(step_no or "").strip(),
    )


@router.put("/api/ui/feature-modules/{module_key}")
def update_feature_module(
    module_key: str,
    payload: FeatureModuleSettingIn,
    admin: dict = Depends(require_admin_session),
) -> dict:
    """写入或清除指定作用域的模块覆盖；仅管理员可操作。"""

    return services.update_setting(
        module_key,
        scope_type=payload.scope_type,
        scope_id=payload.scope_id,
        enabled=payload.enabled,
        actor=str(admin.get("username") or ""),
    )


@router.get("/api/ui/feature-modules/audit")
def list_feature_module_audit(
    module_key: str | None = Query(default=None),
    scope_type: str | None = Query(default=None),
    scope_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict]:
    """返回功能模块配置审计日志，新记录在前。"""

    return services.audit_logs(
        module_key=module_key,
        scope_type=scope_type,
        scope_id=scope_id,
        limit=limit,
    )
