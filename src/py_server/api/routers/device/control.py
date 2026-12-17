"""设备控制状态路由：心跳和测试开始信号。"""

from __future__ import annotations

from fastapi import APIRouter

from ...websocket.dashboard import dashboard_events
from ....services import dashboard as services
from ...schemas import DeviceHeartbeatIn, DeviceTestStartIn

router = APIRouter(tags=["device"])


@router.post("/api/device/heartbeat")
def post_device_heartbeat(payload: DeviceHeartbeatIn) -> dict:
    """记录设备心跳。"""
    result = services.record_device_heartbeat(payload.device_id)
    dashboard_events.notify("devices")
    return result


@router.post("/api/device/test-start")
def post_device_test_start(payload: DeviceTestStartIn) -> dict:
    """记录测试开始，将设备看板状态切换为测试中。"""
    result = services.record_test_start(
        device_id=payload.device_id,
        station_no=payload.stationunit,
        workpiece=payload.workpiece,
    )
    dashboard_events.notify("devices")
    return result
