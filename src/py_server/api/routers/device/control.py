"""设备控制状态路由：工位心跳、测试开始与测试结束。"""

from __future__ import annotations

import logging
from collections.abc import Callable

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ...device_response import DeviceEnvelope, from_service_error, internal_error, ok
from ...websocket.dashboard import dashboard_events
from ....services import dashboard as services
from ....services.common import ServiceError
from ...schemas import DeviceHeartbeatIn, DeviceTestEndIn, DeviceTestStartIn

router = APIRouter(tags=["device"])
logger = logging.getLogger(__name__)


def _run_device_action(
    action: Callable[[], dict],
    *,
    success_message: str,
    failure_message: str,
) -> dict | JSONResponse:
    """执行会改变看板状态的设备操作并返回统一信封。"""
    try:
        result = action()
    except ServiceError as exc:
        return JSONResponse(status_code=200, content=from_service_error(exc))
    except Exception as exc:
        logger.exception("%s", failure_message)
        return JSONResponse(status_code=500, content=internal_error(failure_message, exc))
    dashboard_events.notify("devices")
    return ok(result, success_message)


@router.post("/api/device/heartbeat", response_model=DeviceEnvelope)
def post_device_heartbeat(payload: DeviceHeartbeatIn) -> dict | JSONResponse:
    """记录设备工位心跳，并返回工位在线/禁用状态。"""
    return _run_device_action(
        lambda: services.record_device_heartbeat(payload.device_id, payload.stationunit),
        success_message="心跳上报成功",
        failure_message="心跳上报失败",
    )


@router.post("/api/device/test-start", response_model=DeviceEnvelope)
def post_device_test_start(payload: DeviceTestStartIn) -> dict | JSONResponse:
    """记录单个治具测试单元开始测试。"""
    return _run_device_action(
        lambda: services.record_test_start(
            device_id=payload.device_id,
            station_no=payload.stationunit,
            fixture_unit_no=payload.fixtureunit,
            barcode=payload.barcode,
        ),
        success_message="测试开始上报成功",
        failure_message="测试开始上报失败",
    )


@router.post("/api/device/test-end", response_model=DeviceEnvelope)
def post_device_test_end(payload: DeviceTestEndIn) -> dict | JSONResponse:
    """记录单个治具测试单元结束结果：1=通过、0=失败、-1=取消。"""
    return _run_device_action(
        lambda: services.record_test_end(
            device_id=payload.device_id,
            station_no=payload.stationunit,
            fixture_unit_no=payload.fixtureunit,
            barcode=payload.barcode,
            result=payload.result,
        ),
        success_message="测试结束上报成功",
        failure_message="测试结束上报失败",
    )
