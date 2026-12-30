"""设备端在制工件上下文查询服务。"""

from __future__ import annotations

from .. import constants
from ..repositories import active_product_repo
from . import feature_modules
from .common import ConflictError, NotFoundError, ValidationError


def _text(value: object) -> str:
    """把数据库值规范化为接口使用的字符串。"""
    return "" if value is None else str(value)


def _tray_row_sort_key(row: dict) -> tuple[int, int | str, str]:
    """按 tray_slot 升序、条码升序排列；空或非数字仓位稳定排在数字仓位之后。"""
    raw_slot = row.get("tray_slot")
    slot = "" if raw_slot is None else str(raw_slot).strip()
    barcode = _text(row.get("barcode"))
    if slot.isdigit():
        return (0, int(slot), barcode)
    return (1, slot, barcode)


def _row_signature(row: dict) -> tuple[str, str, str]:
    """返回判断同载具在制工件是否一致的三个业务值。"""
    return (
        _text(row.get("componentcode")),
        _text(row.get("process_code")),
        _text(row.get("current_step")),
    )


def _payload(row: dict, *, traycode: str, barcodes: list[str]) -> dict:
    """构造设备端上下文响应数据。"""
    componentcode, processcode, stepon = _row_signature(row)
    return {
        "traycode": traycode or constants.MISSING_VALUE,
        "componentcode": componentcode,
        "processcode": processcode,
        "stepon": stepon,
        "barcodes": barcodes,
    }


def get_workpiece_context(
    *,
    barcode: str | None = None,
    traycode: str | None = None,
) -> dict:
    """按条码或载具查询当前在制工件上下文，全程只读。"""
    barcode_text = "" if barcode is None else str(barcode).strip()
    traycode_text = "" if traycode is None else str(traycode).strip()
    if bool(barcode_text) == bool(traycode_text):
        raise ValidationError("barcode 与 traycode 必须二选一")

    feature_modules.require_enabled("flow")

    if barcode_text:
        rows = active_product_repo.list_active(barcode=barcode_text)
        if not rows:
            raise NotFoundError("未找到在制工件，请先入站")
        return _payload(
            rows[0],
            traycode=_text(rows[0].get("traycode")) or constants.MISSING_VALUE,
            barcodes=[barcode_text],
        )

    rows = active_product_repo.list_active(traycode=traycode_text)
    if not rows:
        raise NotFoundError("未找到在制工件，请先入站")

    ordered = sorted(rows, key=_tray_row_sort_key)
    first_signature = _row_signature(ordered[0])
    if any(_row_signature(row) != first_signature for row in ordered[1:]):
        raise ConflictError(
            f"载具 {traycode_text} 上的在制工件型号/工艺/工序不一致"
        )
    return _payload(
        ordered[0],
        traycode=traycode_text,
        barcodes=[_text(row.get("barcode")) for row in ordered],
    )
