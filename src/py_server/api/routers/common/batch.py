"""工位操作台批量端点的通用校验与结果组装。"""

from __future__ import annotations

from ....services.common import ValidationError

BATCH_MAX_ITEMS = 500


def validate_batch_keys(items: list[str], label: str) -> list[str]:
    """校验批量列表非空且不超过上限，返回清洗后的条码/载具号列表。"""
    if not items:
        raise ValidationError(f"{label}不能为空")
    if len(items) > BATCH_MAX_ITEMS:
        raise ValidationError("批量操作最多支持 500 条")
    return [str(item).strip() for item in items]


def batch_response(results: list[dict]) -> dict:
    """按统一格式汇总批量操作结果。"""
    success = sum(1 for item in results if item.get("ok"))
    return {
        "total": len(results),
        "success": success,
        "failed": len(results) - success,
        "results": results,
    }
