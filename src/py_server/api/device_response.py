"""设备端 API 统一业务响应信封。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from ..services.common import ServiceError


class DeviceEnvelope(BaseModel):
    """设备端统一响应信封模型。"""

    success: bool
    code: str
    message: str
    data: Any = None


def envelope(success: bool, code: str, message: str, data: Any = None) -> dict:
    """构造设备端统一响应信封。"""
    return {
        "success": success,
        "code": code,
        "message": message,
        "data": data,
    }


def ok(data: Any = None, message: str = "成功") -> dict:
    """构造成功响应。"""
    return envelope(True, "200", message, data)


def fail(code: str, message: str, data: Any = None) -> dict:
    """构造业务失败响应；HTTP 状态仍由调用方决定。"""
    return envelope(False, code, message, data)


def from_service_error(exc: ServiceError) -> dict:
    """把服务层业务异常映射为设备端业务失败信封。"""
    return fail(str(exc.status_code), str(exc) or "请求失败")


def internal_error(message: str, exc: Exception | None = None) -> dict:
    """构造内部异常响应信封。"""
    detail = message if exc is None else f"{message}：MES 内部异常：{exc}"
    return fail("500", detail)
