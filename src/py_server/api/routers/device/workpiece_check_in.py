"""产品进站校验设备接口：只读校验，不改变任何业务状态。"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ...device_response import internal_error
from ...schemas_checkin import WorkpieceCheckInIn, WorkpieceCheckInOut
from ....application.workpiece_check_in import CheckInRequest, execute

router = APIRouter(tags=["device"])


@router.post("/api/workpiece/check-in", response_model=WorkpieceCheckInOut)
def check_in(payload: WorkpieceCheckInIn) -> WorkpieceCheckInOut | JSONResponse:
    """校验产品是否允许在指定工位进站；业务失败以 HTTP 200 的 success=false 表示。"""
    try:
        result = execute(CheckInRequest(
            barcode=payload.barcode,
            devicecode=payload.devicecode,
            stationunit=payload.stationunit,
            fixturecode=payload.fixturecode,
            fixtureunit=payload.fixtureunit,
            traycode=payload.traycode,
            programcode=payload.programcode,
            programversion=payload.programversion,
            programplanname=payload.programplanname,
        ))
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content=internal_error("产品进站失败", exc),
        )
    return WorkpieceCheckInOut(**result.envelope())
