"""看板与设备清单路由。"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter

from ...websocket.dashboard import dashboard_events
from ....services import dashboard as services
from ....services.feature_modules import require_enabled as require_feature
from ...schemas import DashboardFailureMultidimIn, DashboardSettingsIn, StationEnabledIn

router = APIRouter(tags=["dashboard"])


@router.get("/api/ui/devices")
def ui_devices() -> list[str]:
    """执行 ui_devices。"""
    return services.list_devices()


@router.get("/api/ui/dashboard")
def ui_dashboard(device: str | None = None) -> dict:
    """执行 ui_dashboard。"""
    return services.dashboard_snapshot(device)


@router.get("/api/ui/dashboard/live")
def ui_dashboard_live() -> dict:
    """原生看板首屏：配置设备、实时状态、今日指标与工序汇总。"""
    return services.dashboard_live_snapshot()


@router.get("/api/ui/dashboard/statistics")
def ui_dashboard_statistics(
    start: str | None = None,
    end: str | None = None,
    monthly_start_year: int | None = None,
    monthly_end_year: int | None = None,
    daily_start_date: date | None = None,
    daily_end_date: date | None = None,
    hourly_date: date | None = None,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
    unit: str = "device",
    station_no: int | None = None,
) -> dict:
    """读取监控统计页数据。"""
    require_feature("test_report")
    return services.dashboard_statistics(
        start=start,
        end=end,
        monthly_start_year=monthly_start_year,
        monthly_end_year=monthly_end_year,
        daily_start_date=daily_start_date,
        daily_end_date=daily_end_date,
        hourly_date=hourly_date,
        process_code=process_code,
        component_code=component_code,
        step_no=step_no,
        device_code=device_code,
        unit=unit,
        station_no=station_no,
    )


@router.post("/api/ui/dashboard/statistics/multidim")
def ui_dashboard_statistics_multidim(payload: DashboardFailureMultidimIn) -> dict:
    """读取统计页不良多维分析数据。"""
    require_feature("test_report")
    return services.dashboard_failure_multidim(**payload.model_dump())


@router.get("/api/ui/dashboard/statistics/options")
def ui_dashboard_statistics_options() -> dict:
    """读取统计页下拉筛选选项。"""
    require_feature("test_report")
    return services.dashboard_statistics_options()


@router.get("/api/ui/dashboard/settings")
def ui_dashboard_settings() -> dict:
    """读取看板离线/空闲阈值配置。"""
    return services.dashboard_settings()


@router.put("/api/ui/dashboard/settings")
def ui_dashboard_settings_update(payload: DashboardSettingsIn) -> dict:
    """保存看板离线/空闲阈值配置。"""
    result = services.update_dashboard_settings(
        payload.heartbeat_timeout_seconds,
        payload.idle_threshold_seconds,
    )
    dashboard_events.notify("devices")
    return result


@router.get("/api/ui/stations/{device_id}/{station_no}")
def ui_station_summary(device_id: str, station_no: int) -> dict | None:
    """按设备工位读取 station_summary 汇总。"""
    return services.station_summary(device_id, station_no)


@router.get("/api/ui/stations/{device_id}/{station_no}/status")
def ui_device_status(device_id: str, station_no: int) -> dict:
    """按设备工位读取看板卡片显示状态。"""
    return services.device_status(device_id, station_no)


@router.patch("/api/ui/stations/{device_id}/{station_no}/enabled")
def ui_set_station_enabled(
    device_id: str,
    station_no: int,
    payload: StationEnabledIn,
) -> dict:
    """启用或禁用物理工位。"""
    result = services.set_station_enabled(device_id, station_no, payload.enabled)
    dashboard_events.notify("devices")
    return result


@router.get("/api/ui/stations/{device_id}/{station_no}/barcodes")
def ui_station_barcode_cards(device_id: str, station_no: int) -> list[dict]:
    """按设备工位读取最新工件所在载具的条码卡片。"""
    return services.station_barcode_cards(device_id, station_no)


@router.get("/api/ui/stations/{device_id}/{station_no}/fail-details")
def ui_station_fail_details(
    device_id: str,
    station_no: int,
    limit: int = 50,
    process_code: str | None = None,
) -> list[dict]:
    """按设备工位读取选中工艺今日的失败项明细。"""
    return services.station_fail_details(
        device_id,
        station_no,
        limit=limit,
        process_code=process_code,
    )
