"""工序锁路由。"""

from __future__ import annotations

from fastapi import APIRouter, Query

from ....services import operations as services
from ....services.common import NotFoundError, ValidationError
from ...schemas import UnlockBatchIn, UnlockIn, UpstreamRulesIn
from .batch import batch_response, validate_batch_keys

router = APIRouter(tags=["interlock"])


@router.get("/api/ui/interlock-check")
def ui_interlock_check(
    workpiece: str = Query(..., min_length=1),
    device_id: str | None = Query(default=None),
    product: str | None = Query(default=None),
) -> dict:
    """UI 模拟设备查询联锁放行结果。"""
    return services.interlock_check(workpiece=workpiece, device_id=device_id, product=product)


@router.get("/api/ui/workpieces/locked")
def ui_locked() -> list[dict]:
    """执行 ui_locked。"""
    return services.list_locked_workpieces()


@router.get("/api/ui/unlock-logs")
def ui_unlock_logs(limit: int = 50) -> list[dict]:
    """执行 ui_unlock_logs。"""
    return services.list_unlock_logs(limit)


@router.post("/api/ui/unlock")
def ui_unlock(payload: UnlockIn) -> dict:
    """执行 ui_unlock。"""
    return services.unlock_workpiece(
        workpiece=payload.workpiece,
        operator=payload.operator,
        reason=payload.reason,
        confirmed=payload.confirmed,
        target_step=payload.target_step,
        note=payload.note,
    )


@router.post("/api/ui/unlock/batch")
def ui_unlock_batch(payload: UnlockBatchIn) -> dict:
    """批量解锁工件；逐条独立事务，单条失败不影响其余。"""
    workpieces = validate_batch_keys(payload.workpieces, "工件条码列表")
    results: list[dict] = []
    for workpiece in workpieces:
        try:
            data = services.unlock_workpiece(
                workpiece=workpiece,
                operator=payload.operator,
                reason=payload.reason,
                confirmed=payload.confirmed,
                target_step=payload.target_step,
                note=payload.note,
            )
            results.append({"key": workpiece, "ok": True, "data": data})
        except (ValidationError, NotFoundError) as exc:
            results.append({"key": workpiece, "ok": False, "error": str(exc)})
    return batch_response(results)

@router.get("/api/ui/upstream")
def ui_upstream() -> list[dict]:
    """执行 ui_upstream。"""
    return services.list_upstream_rules()


@router.post("/api/ui/upstream")
def ui_replace_upstream(payload: UpstreamRulesIn) -> dict:
    """执行 ui_replace_upstream。"""
    return {"count": services.replace_upstream_rules(payload.rows)}
