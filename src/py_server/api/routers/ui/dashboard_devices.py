"""测试数据看板监控设备配置接口。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from ...websocket.dashboard import dashboard_events
from ....repositories import dashboard_device_repo
from ....services import dashboard as dashboard_services

router = APIRouter(tags=["dashboard_devices"])


class DashboardDevicesIn(BaseModel):
    """看板监控设备整表配置。"""
    devices: list[dict[str, Any]] = []


class DashboardDeviceOrderIn(BaseModel):
    """看板设备拖拽顺序。"""
    device_ids: list[str] = []


class DashboardProcessDevicesIn(BaseModel):
    """按工艺自动补充监控设备。"""
    process_code: str = ""


class DashboardDeviceVisibleIn(BaseModel):
    """看板卡片显示/隐藏状态。"""
    visible: bool


@router.get("/api/ui/dashboard/devices")
def list_devices() -> list[dict]:
    """列出监控设备配置，并附带实时工艺归属和休眠状态。"""
    return dashboard_services.dashboard_device_config()


@router.put("/api/ui/dashboard/devices")
def save_devices(payload: DashboardDevicesIn) -> dict:
    """整表保存看板监控设备配置。"""
    rows = dashboard_device_repo.replace_devices(payload.devices)
    dashboard_events.notify("devices")
    dashboard_events.notify("metrics")
    return {"count": len(rows)}


@router.put("/api/ui/dashboard/devices/order")
def reorder_devices(payload: DashboardDeviceOrderIn) -> dict:
    """保存设备显示顺序，不删除休眠设备。"""
    devices = dashboard_services.reorder_dashboard_devices(payload.device_ids)
    dashboard_events.notify("devices")
    return {"count": len(devices), "devices": devices}


@router.post("/api/ui/dashboard/devices/process")
def ensure_process_devices(payload: DashboardProcessDevicesIn) -> dict:
    """按当前工艺资源绑定自动补齐设备并立即保存。"""
    result = dashboard_services.ensure_dashboard_process_devices(payload.process_code)
    dashboard_events.notify("devices")
    dashboard_events.notify("metrics")
    return result


@router.patch("/api/ui/dashboard/devices/{device_id}/enabled")
def set_enabled(device_id: str, payload: dict) -> dict:
    """设置单个设备开启状态。"""
    enabled = dashboard_device_repo.set_enabled(device_id, bool(payload.get("enabled")))
    dashboard_events.notify("devices")
    return {"device_id": device_id, "enabled": bool(payload.get("enabled")), "updated": enabled}


@router.patch("/api/ui/dashboard/devices/{device_id}/visible")
def set_visible(device_id: str, payload: DashboardDeviceVisibleIn) -> dict:
    """设置单个监控设备的看板卡片显示或隐藏。"""
    result = dashboard_services.set_dashboard_device_visible(device_id, payload.visible)
    dashboard_events.notify("devices")
    return result
