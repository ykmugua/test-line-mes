"""设备端首次入站路由：协议映射与统一信封。"""

from __future__ import annotations

import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ....domain import FeatureDisabledError
from ....services import workbench as services
from ....services.common import ServiceError
from ...device_response import fail, from_service_error, internal_error, ok
from ...schemas_workpiece_inbound import WorkpieceInboundIn, WorkpieceInboundOut

router = APIRouter(tags=["device"])
logger = logging.getLogger(__name__)


@router.post("/api/workpiece/inbound", response_model=WorkpieceInboundOut)
def post_workpiece_inbound(payload: WorkpieceInboundIn) -> WorkpieceInboundOut | JSONResponse:
    """设备首次入站；业务失败返回 HTTP 200 + success=false。"""
    try:
        result = services.device_inbound(
            barcodes=payload.barcodes,
            traycode=payload.traycode,
            devicecode=payload.devicecode,
            componentcode=payload.componentcode,
            processcode=payload.processcode,
            stepon=payload.stepon,
        )
    except FeatureDisabledError as exc:
        return JSONResponse(status_code=200, content=fail("403", str(exc)))
    except ServiceError as exc:
        return JSONResponse(status_code=200, content=from_service_error(exc))
    except Exception as exc:
        logger.exception("device workpiece inbound failed")
        return JSONResponse(
            status_code=500,
            content=internal_error("设备入站失败", exc),
        )
    return WorkpieceInboundOut(**ok(result, "入站成功"))
