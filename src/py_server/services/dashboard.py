"""设备状态、看板汇总与统计查询。"""

from __future__ import annotations

import json

from .. import config, constants, db
from ..application import device_status as _device_status_uc
from ..repositories import (
    active_product_repo,
    dashboard_device_repo,
    dashboard_repo,
    dashboard_statistics_repo,
    device_heartbeat_repo,
    master_data_repo,
    station_repo,
    upstream_repo,
)
from datetime import date, datetime
from .common import NotFoundError, ValidationError, _clean_text


def _model_values(value) -> list[str]:
    """把工序资源中的设备型号字段解析为去重列表。"""
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        except ValueError:
            pass
    return [item.strip() for item in text.split(",") if item.strip()]


def _dashboard_device_catalog() -> dict[str, dict]:
    """按当前主数据计算设备与工艺、工序的实时归属关系。"""
    devices = [
        device for device in master_data_repo.list_devices()
        if device.get("enabled", True) and str(device.get("device_id") or "")
    ]
    process_by_code = {
        str(process.get("process_code") or ""): process
        for process in master_data_repo.list_processes()
        if str(process.get("process_code") or "")
    }
    step_names = {
        str(step.get("step_no") or ""): str(step.get("step_name") or step.get("step_no") or "")
        for step in master_data_repo.list_steps()
    }
    route_sequence = {
        (str(route.get("process_code") or ""), str(route.get("step_no") or "")): int(route.get("sequence_no") or 0)
        for route in master_data_repo.list_process_routes()
    }
    devices_by_model: dict[str, list[dict]] = {}
    for device in devices:
        model = str(device.get("device_model") or "").strip()
        if model:
            devices_by_model.setdefault(model, []).append(device)

    links_by_device: dict[str, dict[tuple[str, str], dict]] = {}
    for resource in master_data_repo.list_process_step_resources():
        process_code = str(resource.get("process_code") or "")
        step_no = str(resource.get("step_no") or "")
        process = process_by_code.get(process_code)
        if not process_code or not step_no or step_no in {"END", "LOCK"} or process is None:
            continue
        for model in _model_values(resource.get("device_models") or resource.get("device_models_json")):
            for device in devices_by_model.get(model, []):
                device_id = str(device.get("device_id") or "")
                if not device_id:
                    continue
                links_by_device.setdefault(device_id, {})[(process_code, step_no)] = {
                    "process_code": process_code,
                    "process_name": str(process.get("process_name") or process_code),
                    "step_no": step_no,
                    "step_name": step_names.get(step_no, step_no),
                    "sequence_no": route_sequence.get((process_code, step_no), 10**9),
                }

    catalog: dict[str, dict] = {}
    devices_by_id = {str(device.get("device_id") or ""): device for device in devices}
    for device_id, raw_links in links_by_device.items():
        links = sorted(
            raw_links.values(),
            key=lambda item: (
                item["process_code"],
                int(item.get("sequence_no") or 0),
                item["step_no"],
            ),
        )
        processes: list[dict] = []
        seen_processes: set[str] = set()
        for link in links:
            code = link["process_code"]
            if code in seen_processes:
                continue
            seen_processes.add(code)
            processes.append({
                "process_code": code,
                "process_name": link["process_name"],
            })
        catalog[device_id] = {
            "device": devices_by_id.get(device_id) or {},
            "links": links,
            "processes": processes,
        }
    return catalog


def dashboard_device_config() -> list[dict]:
    """返回监控设备配置，并附带实时工艺归属与休眠状态。"""
    catalog = _dashboard_device_catalog()
    rows: list[dict] = []
    for row in dashboard_device_repo.list_devices():
        device_id = str(row.get("device_id") or "")
        binding = catalog.get(device_id) or {}
        links = binding.get("links") or []
        processes = binding.get("processes") or []
        primary = links[0] if links else {}
        rows.append({
            **row,
            "active": bool(links),
            "process_codes": [item["process_code"] for item in processes],
            "process_names": [item["process_name"] for item in processes],
            "processes": processes,
            "step_no": primary.get("step_no") or "",
            "step_name": primary.get("step_name") or "",
        })
    return rows


def ensure_dashboard_process_devices(process_code: str) -> dict:
    """把指定工艺当前绑定的启用设备自动补入监控配置。"""
    code = _clean_text(process_code, "工艺号")
    process = next(
        (item for item in master_data_repo.list_processes() if str(item.get("process_code") or "") == code),
        None,
    )
    if process is None:
        raise NotFoundError(f"未找到工艺 {code}")
    catalog = _dashboard_device_catalog()
    candidates = []
    for device_id, binding in catalog.items():
        if not any(link.get("process_code") == code for link in binding.get("links") or []):
            continue
        device = binding.get("device") or {}
        candidates.append({
            "device_id": device_id,
            "name": str(device.get("device_name") or device_id),
        })
    _, added = dashboard_device_repo.ensure_devices(candidates)
    return {
        "process_code": code,
        "process_name": str(process.get("process_name") or code),
        "added": added,
        "devices": dashboard_device_config(),
    }


def reorder_dashboard_devices(device_ids: list[str]) -> list[dict]:
    """保存设备显示顺序，不删除休眠或未传入的设备。"""
    dashboard_device_repo.reorder_devices([str(item or "") for item in device_ids])
    return dashboard_device_config()


def set_dashboard_device_visible(device_id: str, visible: bool) -> dict:
    """设置看板卡片显示/隐藏，不改变设备开启状态。"""
    clean_id = _clean_text(device_id, "设备编号")
    if not dashboard_device_repo.set_visible(clean_id, bool(visible)):
        raise NotFoundError(f"监控设备 {clean_id} 不存在")
    return {
        "device_id": clean_id,
        "visible": bool(visible),
        "devices": dashboard_device_config(),
    }


def device_enabled(device_id: str) -> dict:
    """查询设备开启状态；设备端只读取，不直接访问配置文件。"""
    device_id = _clean_text(device_id, "设备标识")
    from ..repositories import dashboard_device_repo

    enabled = dashboard_device_repo.is_enabled(device_id)
    if enabled is None:
        raise NotFoundError(f"设备 {device_id} 不在设备配置中")
    return {"device_id": device_id, "enabled": enabled}


def list_devices() -> list[str]:
    """列出devices。"""
    return upstream_repo.list_devices()


def station_summary(device_id: str) -> dict | None:
    """按设备读取看板汇总；供 UI 通过 HTTP 获取。"""
    return station_repo.get_by_device(device_id)


def station_barcode_cards(device_id: str) -> list[dict]:
    """读取设备最新工件所在载具的全部在制工件，作为看板条码卡片。"""
    device_id = _clean_text(device_id, "设备标识")
    summary = station_repo.get_by_device(device_id)
    if not summary:
        return []
    latest_barcode = str(summary.get("barcode") or "").strip()
    if not latest_barcode or latest_barcode == "无条码":
        return []
    latest_active = active_product_repo.get_active(latest_barcode)
    rows: list[dict] = []
    traycode = str((latest_active or {}).get("traycode") or "").strip()
    if traycode and traycode != constants.MISSING_VALUE:
        rows = active_product_repo.list_active(traycode=traycode)
    if not rows:
        rows = [latest_active] if latest_active else [{
            "barcode": latest_barcode,
            "traycode": constants.MISSING_VALUE,
            "tray_slot": "",
            "board_status": "",
            "current_step": "",
        }]
    if all(str(row.get("barcode") or "") != latest_barcode for row in rows):
        rows.insert(0, {
            "barcode": latest_barcode,
            "traycode": traycode or constants.MISSING_VALUE,
            "tray_slot": "",
            "board_status": "",
            "current_step": "",
        })

    def _sort_key(row: dict) -> tuple[int, str]:
        raw_slot = str(row.get("tray_slot") or "")
        slot = int(raw_slot) if raw_slot.isdigit() else 10**9
        return slot, str(row.get("barcode") or "")

    return [
        {
            "barcode": str(row.get("barcode") or ""),
            "traycode": str(row.get("traycode") or constants.MISSING_VALUE),
            "tray_slot": str(row.get("tray_slot") or ""),
            "board_status": str(row.get("board_status") or ""),
            "current_step": str(row.get("current_step") or ""),
        }
        for row in sorted(rows, key=_sort_key)
        if str(row.get("barcode") or "").strip()
    ]


def device_status(device_id: str) -> dict:
    """按设备读取看板卡片显示状态；UI 通过 HTTP 获取。"""
    device_id = _clean_text(device_id, "设备标识")
    enabled = bool(device_enabled(device_id)["enabled"])
    summary = station_repo.get_by_device(device_id)
    summary = dict(summary or {})
    summary.setdefault("device_id", device_id)
    status = _device_status_uc.resolve_display_status(summary=summary, enabled=enabled)
    from ..repositories import runtime_state

    if runtime_state.testing_since(device_id) is not None:
        status["status"] = constants.DEVICE_STATUS_TESTING
        status["show_timer"] = True
    return status


def record_device_heartbeat(device_id: str) -> dict:
    """记录设备心跳。"""
    device_id = _clean_text(device_id, "设备标识")
    ts = device_heartbeat_repo.touch(device_id)
    return {"device_id": device_id, "last_seen_at": ts}


def record_test_start(*, device_id: str, workpiece: str | None = None) -> dict:
    """记录测试开始，将设备看板状态切换为测试中。"""
    device_id = _clean_text(device_id, "设备标识")
    from ..repositories import runtime_state

    device_heartbeat_repo.touch(device_id)
    now_ts = runtime_state.mark_testing(device_id)
    return {
        "device_id": device_id,
        "workpiece": (workpiece or "").strip() or None,
        "status": constants.DEVICE_STATUS_TESTING,
        "status_since": now_ts,
    }


def station_fail_details(device_id: str, limit: int = 50) -> list[dict]:
    """按设备读取失败项明细；供 UI 通过 HTTP 获取。"""
    return station_repo.list_fail_details(device_id, limit=limit)


def dashboard_snapshot(device_filter: str | None = None) -> dict:
    """执行 dashboard_snapshot。"""
    start, end = db.today_bounds_utc()
    device = (device_filter or "").strip() or None
    snap = dashboard_repo.snapshot(None, start=start, end=end, device=device)
    totals = snap["totals"]
    trusted = snap["trusted"]
    total = int(totals["total"])
    pass_count = int(totals["pass_count"])
    fail_count = int(totals["fail_count"])
    trusted_total = int(trusted["total"])
    trusted_pass = int(trusted["pass_count"])
    trusted_fail = int(trusted["fail_count"])
    tested = trusted_pass + trusted_fail
    by_device_rows: list[dict] = []
    for row in snap["by_device"]:
        passed = int(row["pass_count"] or 0)
        failed = int(row["fail_count"] or 0)
        count = passed + failed
        by_device_rows.append(
            {
                "device_id": row["device_id"],
                "total": count,
                "pass": passed,
                "fail": failed,
                "yield": (passed / count) if count else None,
            }
        )
    tz = config.timezone()
    now_local = db.utc_now().astimezone(tz)
    return {
        "date": db.format_time(now_local)[:10].replace("/", "/"),
        "window": snap["window"],
        "total": total,
        "pass": pass_count,
        "fail": fail_count,
        "trusted_total": trusted_total,
        "trusted_pass": trusted_pass,
        "trusted_fail": trusted_fail,
        "untrusted": int(snap["untrusted"]),
        "yield": (trusted_pass / tested) if tested else None,
        "by_device": by_device_rows,
        "fail_by_item": [
            {"label": row["label"], "count": int(row["count"])}
            for row in snap["fail_by_item"]
        ],
        "fail_by_device": [
            {"label": row["label"], "count": int(row["count"])}
            for row in snap["fail_by_device"]
        ],
        "latest": snap["latest"],
    }


def _zero_device_metrics() -> dict:
    """返回设备卡片指标的零值。"""
    return {"total": 0, "first_pass": 0, "retest_pass": 0, "fail": 0, "yield_rate": 0.0}


def dashboard_device_snapshot() -> dict:
    """返回监控设备的实时状态与载具条码卡片，不承担统计聚合。"""
    devices = []
    for item in dashboard_device_config():
        if not item.get("active"):
            continue
        device_id = str(item.get("device_id") or "")
        status = device_status(device_id)
        devices.append({
            **item,
            "status": status.get("status"),
            "elapsed": status.get("elapsed"),
            "show_timer": bool(status.get("show_timer")),
            "barcode_cards": station_barcode_cards(device_id),
        })
    return {"generated_at": db.utc_now_iso(), "devices": devices}


def dashboard_metrics_snapshot() -> dict:
    """返回今日设备卡片指标与按工序汇总指标。"""
    configured = [item for item in dashboard_device_config() if item.get("active")]
    metrics_by_device = dashboard_statistics_repo.device_today_metrics()
    device_rows: list[dict] = []
    groups: dict[str, dict] = {}
    for item in configured:
        device_id = str(item.get("device_id") or "")
        metrics = dict(metrics_by_device.get(device_id) or _zero_device_metrics())
        step_no = str(item.get("step_no") or "")
        step_name = str(item.get("step_name") or "")
        device_rows.append({
            "device_id": device_id,
            "step_no": step_no,
            "step_name": step_name,
            "metrics": metrics,
        })
        group = groups.setdefault(step_no, {
            "step_no": step_no,
            "step_name": step_name or step_no or "未分配工序",
            "device_count": 0,
            "total": 0,
            "first_pass": 0,
            "retest_pass": 0,
            "fail": 0,
        })
        group["device_count"] += 1
        for key in ("total", "first_pass", "retest_pass", "fail"):
            group[key] += int(metrics.get(key) or 0)

    steps = []
    for group in groups.values():
        total = int(group["total"])
        passed = int(group["first_pass"]) + int(group["retest_pass"])
        steps.append({
            **group,
            "pass_count": passed,
            "yield_rate": round(passed / total * 100, 2) if total else 0.0,
        })
    steps.sort(key=lambda row: (not row["step_no"].isdigit(), int(row["step_no"]) if row["step_no"].isdigit() else row["step_no"]))
    day = datetime.now(config.timezone()).date().isoformat()
    return {"generated_at": db.utc_now_iso(), "day": day, "devices": device_rows, "steps": steps}


def dashboard_live_snapshot() -> dict:
    """合并设备状态与今日指标，供原生看板首屏一次性加载。"""
    device_data = dashboard_device_snapshot()
    metric_data = dashboard_metrics_snapshot()
    metrics_by_device = {
        str(row.get("device_id") or ""): row.get("metrics") or _zero_device_metrics()
        for row in metric_data["devices"]
    }
    devices = []
    for row in device_data["devices"]:
        device_id = str(row.get("device_id") or "")
        devices.append({
            **row,
            "metrics": dict(metrics_by_device.get(device_id) or _zero_device_metrics()),
        })
    return {
        "generated_at": db.utc_now_iso(),
        "day": metric_data["day"],
        "devices": devices,
        "steps": metric_data["steps"],
    }


def dashboard_statistics(
    *,
    monthly_start_year: int,
    monthly_end_year: int,
    daily_start_date: date,
    daily_end_date: date,
    hourly_date: date,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
) -> dict:
    """读取监控统计页数据。"""
    try:
        return dashboard_statistics_repo.statistics_snapshot(
            monthly_start_year=monthly_start_year,
            monthly_end_year=monthly_end_year,
            daily_start_date=daily_start_date,
            daily_end_date=daily_end_date,
            hourly_date=hourly_date,
            process_code=(process_code or "").strip() or None,
            component_code=(component_code or "").strip() or None,
            step_no=(step_no or "").strip() or None,
            device_code=(device_code or "").strip() or None,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def dashboard_statistics_options() -> dict:
    """读取统计页下拉筛选选项。"""
    return dashboard_statistics_repo.statistics_options()
