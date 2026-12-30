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


def _normalize_identifier(name: str, value: str | None) -> str | None:
    """规范化查询参数：缺省或 `/` 表示不检查，显式空串/全空白则拒绝。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        raise ValidationError(
            f'{name} 不允许为空字符串；不检查该参数请传 "/"'
        )
    if text == constants.MISSING_VALUE:
        return None
    return text


def get_workpiece_context(
    *,
    barcode: str | None = None,
    traycode: str | None = None,
) -> dict:
    """按条码、载具或两者查询当前在制工件上下文，全程只读。"""
    barcode_text = _normalize_identifier("barcode", barcode)
    traycode_text = _normalize_identifier("traycode", traycode)
    if barcode_text is None and traycode_text is None:
        raise ValidationError("barcode 与 traycode 至少需要传一个有效参数")

    feature_modules.require_enabled("flow")

    if barcode_text is not None:
        rows = active_product_repo.list_active(barcode=barcode_text)
        if not rows:
            raise NotFoundError("未找到在制工件，请先入站")
        row = rows[0]
        row_traycode = _text(row.get("traycode")) or constants.MISSING_VALUE
        if traycode_text is not None and row_traycode != traycode_text:
            raise ConflictError(
                f"工件 {barcode_text} 当前绑定载具 {row_traycode}，"
                f"与请求载具 {traycode_text} 不一致"
            )
        if row_traycode != constants.MISSING_VALUE:
            tray_rows = active_product_repo.list_active(traycode=row_traycode)
            ordered_tray_rows = sorted(tray_rows, key=_tray_row_sort_key)
            barcodes = [
                _text(tray_row.get("barcode")) for tray_row in ordered_tray_rows
            ]
        else:
            barcodes = [barcode_text]
        return _payload(
            row,
            traycode=row_traycode,
            barcodes=barcodes,
        )

    assert traycode_text is not None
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
