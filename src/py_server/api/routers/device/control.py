"""设备控制状态路由：工位心跳、测试开始与测试结束。"""

from __future__ import annotations

from fastapi import APIRouter

from ...websocket.dashboard import dashboard_events
from ....services import dashboard as services
from ...schemas import DeviceHeartbeatIn, DeviceTestEndIn, DeviceTestStartIn

router = APIRouter(tags=["device"])


@router.post("/api/device/heartbeat")
def post_device_heartbeat(payload: DeviceHeartbeatIn) -> dict:
    """记录设备工位心跳，并返回工位在线/禁用状态。"""
    result = services.record_device_heartbeat(payload.device_id, payload.stationunit)
    dashboard_events.notify("devices")
    return result


@router.post("/api/device/test-start")
def post_device_test_start(payload: DeviceTestStartIn) -> dict:
    """记录单个治具测试单元开始测试。"""
    result = services.record_test_start(
        device_id=payload.device_id,
        station_no=payload.stationunit,
        fixture_unit_no=payload.fixtureunit,
        barcode=payload.barcode,
    )
    dashboard_events.notify("devices")
    return result


@router.post("/api/device/test-end")
def post_device_test_end(payload: DeviceTestEndIn) -> dict:
    """记录单个治具测试单元结束结果：1=通过、0=失败、-1=取消。"""
    result = services.record_test_end(
        device_id=payload.device_id,
        station_no=payload.stationunit,
        fixture_unit_no=payload.fixtureunit,
        barcode=payload.barcode,
        result=payload.result,
    )
    dashboard_events.notify("devices")
    return result
