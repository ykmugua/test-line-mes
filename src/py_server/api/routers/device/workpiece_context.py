"""设备端在制工件上下文只读查询接口。"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from ...device_response import (
    DeviceEnvelope,
    fail,
    from_service_error,
    internal_error,
    ok,
)
from ....domain import FeatureDisabledError
from ....services import workpiece_context as services
from ....services.common import ServiceError

router = APIRouter(tags=["device"])
logger = logging.getLogger(__name__)


@router.get("/api/workpiece/context", response_model=DeviceEnvelope)
def get_workpiece_context(
    barcode: Annotated[
        str | None,
        Query(description="工件条码；参数缺省或传 / 表示不检查，空字符串不允许；与 traycode 至少传一个有效参数，两个都有效时作为主查询条件"),
    ] = None,
    traycode: Annotated[
        str | None,
        Query(description="载具号；参数缺省或传 / 表示不检查，空字符串不允许；与 barcode 至少传一个有效参数，两个都有效时用于与在制绑定载具交叉校验"),
    ] = None,
) -> dict | JSONResponse:
    """按条码、载具或两者查询当前在制工件上下文，不写入任何业务数据。"""
    try:
        data = services.get_workpiece_context(
            barcode=barcode,
            traycode=traycode,
        )
    except FeatureDisabledError as exc:
        return JSONResponse(status_code=200, content=fail("403", str(exc)))
    except ServiceError as exc:
        return JSONResponse(status_code=200, content=from_service_error(exc))
    except Exception as exc:
        logger.exception("workpiece context query failed")
        return JSONResponse(
            status_code=500,
            content=internal_error("查询在制工件上下文失败", exc),
        )
    return ok(data, "查询成功")
