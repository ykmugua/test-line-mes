"""测试数据看板：按工艺和设备工位管理监控显示配置。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel

from ...websocket.dashboard import dashboard_events
from ....services import dashboard as dashboard_services

router = APIRouter(tags=["dashboard_devices"])


class DashboardDeviceOrderIn(BaseModel):
    """看板设备工位拖拽顺序。"""
    process_code: str = ""
    stations: list[dict[str, Any]] = []


class DashboardProcessDevicesIn(BaseModel):
    """按工艺自动补充监控设备工位。"""
    process_code: str = ""


class DashboardDeviceVisibleIn(BaseModel):
    """看板卡片显示/隐藏状态。"""
    visible: bool


@router.get("/api/ui/dashboard/devices")
def list_devices(process_code: str = Query(..., min_length=1)) -> list[dict]:
    """列出指定工艺的设备工位监控配置。"""
    return dashboard_services.dashboard_device_config(process_code)


@router.put("/api/ui/dashboard/devices/order")
def reorder_devices(payload: DashboardDeviceOrderIn) -> dict:
    """保存指定工艺的设备工位显示顺序。"""
    devices = dashboard_services.reorder_dashboard_devices(
        payload.process_code,
        payload.stations,
    )
    dashboard_events.notify("devices")
    return {"count": len(devices), "devices": devices}


@router.post("/api/ui/dashboard/devices/process")
def ensure_process_devices(payload: DashboardProcessDevicesIn) -> dict:
    """按当前工艺资源绑定自动补齐设备工位并立即保存。"""
    result = dashboard_services.ensure_dashboard_process_devices(payload.process_code)
    dashboard_events.notify("devices")
    dashboard_events.notify("metrics")
    return result


@router.patch("/api/ui/dashboard/devices/{device_id}/stations/{station_no}/visible")
def set_visible(
    device_id: str,
    station_no: int,
    payload: DashboardDeviceVisibleIn,
    process_code: str = Query(..., min_length=1),
) -> dict:
    """设置指定工艺、设备、工位的看板卡片显示或隐藏。"""
    result = dashboard_services.set_dashboard_device_visible(
        process_code,
        device_id,
        station_no,
        payload.visible,
    )
    dashboard_events.notify("devices")
    return result
