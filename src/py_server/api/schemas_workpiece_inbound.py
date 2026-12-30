"""设备端首次入站接口请求/响应模型。"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, StringConstraints

CleanCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
BarcodeItem = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class WorkpieceInboundIn(BaseModel):
    """设备扫描载具/条码后的首次入站请求。"""

    barcodes: list[BarcodeItem]
    traycode: CleanCode
    devicecode: CleanCode
    componentcode: CleanCode
    processcode: CleanCode
    stepon: str | None = None


class WorkpieceInboundData(BaseModel):
    """入站成功后供设备继续取程序等流程使用的上下文。"""

    traycode: str
    componentcode: str
    processcode: str
    stepon: str
    next_step: str
    count: int
    barcodes: list[str]


class WorkpieceInboundOut(BaseModel):
    """设备端统一业务信封；业务失败仍使用 HTTP 200。"""

    success: bool
    code: str
    message: str
    data: WorkpieceInboundData | None = None
