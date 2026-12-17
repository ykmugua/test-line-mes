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


def _resource_station_fixtures(resource: dict) -> list[dict]:
    """读取工序资源的设备型号 + 工位 -> 治具型号配置。"""
    rows = resource.get("station_fixtures")
    if not isinstance(rows, list):
        rows = _model_values(resource.get("station_fixtures_json"))
    result = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        device_model = str(item.get("device_model") or "").strip()
        try:
            station_no = int(item.get("station_no") or 0)
        except (TypeError, ValueError):
            station_no = 0
        if not device_model or station_no <= 0:
            continue
        result.append({
            "device_model": device_model,
            "station_no": station_no,
            "needle_bed_model": str(item.get("needle_bed_model") or "").strip(),
        })
    return result


def _dashboard_device_catalog() -> dict[tuple[str, int], dict]:
    """按当前主数据计算设备工位与工艺、工序、治具型号的实时归属。"""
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

    links_by_station: dict[tuple[str, int], dict[tuple[str, str], dict]] = {}
    for resource in master_data_repo.list_process_step_resources():
        process_code = str(resource.get("process_code") or "")
        step_no = str(resource.get("step_no") or "")
        process = process_by_code.get(process_code)
        if not process_code or not step_no or step_no in {"END", "LOCK"} or process is None:
            continue
        for assignment in _resource_station_fixtures(resource):
            model = assignment["device_model"]
            station_no = assignment["station_no"]
            for device in devices_by_model.get(model, []):
                if station_no > max(1, int(device.get("station_count") or 1)):
                    continue
                device_id = str(device.get("device_id") or "")
                if not device_id:
                    continue
                links_by_station.setdefault((device_id, station_no), {})[(process_code, step_no)] = {
                    "process_code": process_code,
                    "process_name": str(process.get("process_name") or process_code),
                    "step_no": step_no,
                    "step_name": step_names.get(step_no, step_no),
                    "sequence_no": route_sequence.get((process_code, step_no), 10**9),
                    "needle_bed_model": assignment["needle_bed_model"],
                }

    devices_by_id = {str(device.get("device_id") or ""): device for device in devices}
    catalog: dict[tuple[str, int], dict] = {}
    for station_key, raw_links in links_by_station.items():
        device_id, station_no = station_key
        links = sorted(
            raw_links.values(),
            key=lambda item: (
                item["process_code"],
                int(item.get("sequence_no") or 0),
                item["step_no"],
            ),
        )
        catalog[station_key] = {
            "device": devices_by_id.get(device_id) or {},
            "device_id": device_id,
            "station_no": station_no,
            "links": links,
        }
    return catalog


def _config_row(row: dict, catalog: dict[tuple[str, int], dict]) -> dict:
    """把单条工艺设备工位配置与当前设备、工序和治具配置合并。"""
    process_code = str(row.get("process_code") or "")
    device_id = str(row.get("device_id") or "")
    station_no = int(row.get("station_no") or 1)
    binding = catalog.get((device_id, station_no)) or {}
    device = binding.get("device") or {}
    links = [
        link for link in binding.get("links") or []
        if str(link.get("process_code") or "") == process_code
    ]
    steps: list[dict] = []
    fixture_models: list[str] = []
    seen_steps: set[str] = set()
    for link in links:
        step_no = str(link.get("step_no") or "")
        fixture_model = str(link.get("needle_bed_model") or "")
        if step_no and step_no not in seen_steps:
            seen_steps.add(step_no)
            steps.append({
                "step_no": step_no,
                "step_name": str(link.get("step_name") or step_no),
                "sequence_no": int(link.get("sequence_no") or 0),
                "needle_bed_model": fixture_model,
            })
        if fixture_model and fixture_model not in fixture_models:
            fixture_models.append(fixture_model)
    primary = links[0] if links else {}
    process_name = str(primary.get("process_name") or process_code)
    return {
        **row,
        "station_no": station_no,
        "name": str(device.get("device_name") or device_id),
        "process_name": process_name,
        "active": bool(links),
        "steps": steps,
        "fixture_models": fixture_models,
        "fixture_model": str(primary.get("needle_bed_model") or ""),
        "step_no": str(primary.get("step_no") or ""),
        "step_name": str(primary.get("step_name") or ""),
        "process_codes": [process_code] if links else [],
        "process_names": [process_name] if links else [],
        "processes": [{"process_code": process_code, "process_name": process_name}] if links else [],
    }


def dashboard_device_config(process_code: str | None = None) -> list[dict]:
    """返回工艺级设备工位监控配置，并附带当前设备和治具归属。"""
    catalog = _dashboard_device_catalog()
    code = str(process_code or "").strip() or None
    return [
        _config_row(row, catalog)
        for row in dashboard_device_repo.list_devices(code)
    ]


def dashboard_process_options() -> list[dict]:
    """返回看板可选工艺：仅启用工艺。"""
    rows = [
        {
            "process_code": str(process.get("process_code") or ""),
            "process_name": str(process.get("process_name") or process.get("process_code") or ""),
        }
        for process in master_data_repo.list_processes()
        if process.get("enabled", True) and str(process.get("process_code") or "")
    ]
    return sorted(rows, key=lambda item: item["process_code"])


def ensure_dashboard_process_devices(process_code: str) -> dict:
    """把指定工艺下各工序配置的设备工位自动补入监控配置。"""
    code = _clean_text(process_code, "工艺号")
    process = next(
        (item for item in master_data_repo.list_processes() if str(item.get("process_code") or "") == code),
        None,
    )
    if process is None:
        raise NotFoundError(f"未找到工艺 {code}")
    catalog = _dashboard_device_catalog()
    candidates: list[tuple[int, str, int]] = []
    for (device_id, station_no), binding in catalog.items():
        links = [
            link for link in binding.get("links") or []
            if str(link.get("process_code") or "") == code
        ]
        if not links:
            continue
        candidates.append((int(links[0].get("sequence_no") or 10**9), device_id, station_no))
    ordered_candidates = [
        {"device_id": device_id, "station_no": station_no}
        for _, device_id, station_no in sorted(candidates)
    ]
    _, added = dashboard_device_repo.ensure_devices(code, ordered_candidates)
    return {
        "process_code": code,
        "process_name": str(process.get("process_name") or code),
        "added": added,
        "devices": dashboard_device_config(code),
    }


def reorder_dashboard_devices(process_code: str, stations: list[dict]) -> list[dict]:
    """保存指定工艺的设备工位显示顺序。"""
    code = _clean_text(process_code, "工艺号")
    dashboard_device_repo.reorder_devices(code, stations)
    return dashboard_device_config(code)


def set_dashboard_device_visible(
    process_code: str,
    device_id: str,
    station_no: int,
    visible: bool,
) -> dict:
    """设置指定工艺、设备、工位的看板卡片显示/隐藏。"""
    code = _clean_text(process_code, "工艺号")
    clean_id = _clean_text(device_id, "设备编号")
    try:
        clean_station = int(station_no)
    except (TypeError, ValueError) as exc:
        raise ValidationError("工位号必须是正整数") from exc
    if clean_station <= 0:
        raise ValidationError("工位号必须是正整数")
    if not dashboard_device_repo.set_visible(code, clean_id, clean_station, bool(visible)):
        raise NotFoundError(f"工艺 {code} 下不存在设备 {clean_id} 工位 {clean_station}")
    return {
        "process_code": code,
        "device_id": clean_id,
        "station_no": clean_station,
        "visible": bool(visible),
        "devices": dashboard_device_config(code),
    }


def list_devices() -> list[str]:
    """列出devices。"""
    return upstream_repo.list_devices()


def station_summary(device_id: str, station_no: int = 1) -> dict | None:
    """按设备工位读取看板汇总；供 UI 通过 HTTP 获取。"""
    return station_repo.get_by_device(device_id, station_no=station_no)


def station_barcode_cards(device_id: str, station_no: int = 1) -> list[dict]:
    """读取设备工位最新工件所在载具的全部在制工件，作为看板条码卡片。"""
    device_id = _clean_text(device_id, "设备标识")
    summary = station_repo.get_by_device(device_id, station_no=station_no)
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


def device_status(device_id: str, station_no: int = 1) -> dict:
    """按设备工位读取看板卡片显示状态；UI 通过 HTTP 获取。"""
    device_id = _clean_text(device_id, "设备标识")
    try:
        station = int(station_no)
    except (TypeError, ValueError) as exc:
        raise ValidationError("工位号必须是正整数") from exc
    if station <= 0:
        raise ValidationError("工位号必须是正整数")
    summary = station_repo.get_by_device(device_id, station_no=station)
    summary = dict(summary or {})
    summary.setdefault("device_id", device_id)
    summary.setdefault("station_no", station)
    status = _device_status_uc.resolve_display_status(
        summary=summary,
        enabled=True,
        station_no=station,
    )
    from ..repositories import runtime_state

    if runtime_state.testing_since(device_id, station) is not None:
        status["status"] = constants.DEVICE_STATUS_TESTING
        status["show_timer"] = True
    return status


def record_device_heartbeat(device_id: str) -> dict:
    """记录设备心跳。"""
    device_id = _clean_text(device_id, "设备标识")
    ts = device_heartbeat_repo.touch(device_id)
    return {"device_id": device_id, "last_seen_at": ts}


def record_test_start(*, device_id: str, station_no: int, workpiece: str | None = None) -> dict:
    """记录设备工位测试开始，将该工位看板状态切换为测试中。"""
    device_id = _clean_text(device_id, "设备标识")
    try:
        station = int(station_no)
    except (TypeError, ValueError) as exc:
        raise ValidationError("工位号必须是正整数") from exc
    device = next(
        (item for item in master_data_repo.list_devices() if str(item.get("device_id") or "") == device_id),
        None,
    )
    if device is None:
        raise NotFoundError(f"设备 {device_id} 未注册")
    if station <= 0 or station > max(1, int(device.get("station_count") or 1)):
        raise ValidationError(f"工位号 {station} 超出设备 {device_id} 的工位数")
    from ..repositories import runtime_state

    device_heartbeat_repo.touch(device_id)
    now_ts = runtime_state.mark_testing(device_id, station)
    return {
        "device_id": device_id,
        "station_no": station,
        "workpiece": (workpiece or "").strip() or None,
        "status": constants.DEVICE_STATUS_TESTING,
        "status_since": now_ts,
    }


def station_fail_details(device_id: str, station_no: int = 1, limit: int = 50) -> list[dict]:
    """按设备工位读取失败项明细；供 UI 通过 HTTP 获取。"""
    return station_repo.list_fail_details(device_id, station_no=station_no, limit=limit)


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


def _station_key(row: dict) -> tuple[str, int]:
    return str(row.get("device_id") or ""), int(row.get("station_no") or 1)


def dashboard_device_snapshot() -> dict:
    """返回全部工艺监控设备工位的实时状态与载具条码卡片。"""
    devices = []
    status_cache: dict[tuple[str, int], dict] = {}
    barcode_cache: dict[tuple[str, int], list[dict]] = {}
    for item in dashboard_device_config():
        if not item.get("active"):
            continue
        device_id = str(item.get("device_id") or "")
        station_no = int(item.get("station_no") or 1)
        key = (device_id, station_no)
        status = status_cache.get(key)
        if status is None:
            status = device_status(device_id, station_no)
            status_cache[key] = status
        barcode_cards = barcode_cache.get(key)
        if barcode_cards is None:
            barcode_cards = station_barcode_cards(device_id, station_no)
            barcode_cache[key] = barcode_cards
        devices.append({
            **item,
            "status": status.get("status"),
            "elapsed": status.get("elapsed"),
            "show_timer": bool(status.get("show_timer")),
            "barcode_cards": barcode_cards,
        })
    return {"generated_at": db.utc_now_iso(), "devices": devices}


def dashboard_metrics_snapshot() -> dict:
    """返回全部工艺设备工位的今日卡片指标与按工艺、工序汇总的指标。"""
    configured = [item for item in dashboard_device_config() if item.get("active")]
    metrics_by_station = dashboard_statistics_repo.device_today_metrics()
    device_rows: list[dict] = []
    groups: dict[tuple[str, str], dict] = {}
    for item in configured:
        process_code = str(item.get("process_code") or "")
        process_name = str(item.get("process_name") or process_code)
        device_id = str(item.get("device_id") or "")
        station_no = int(item.get("station_no") or 1)
        metrics = dict(metrics_by_station.get((device_id, station_no)) or _zero_device_metrics())
        step_no = str(item.get("step_no") or "")
        step_name = str(item.get("step_name") or "")
        device_rows.append({
            "process_code": process_code,
            "device_id": device_id,
            "station_no": station_no,
            "step_no": step_no,
            "step_name": step_name,
            "metrics": metrics,
        })
        group = groups.setdefault((process_code, step_no), {
            "process_code": process_code,
            "process_name": process_name,
            "step_no": step_no,
            "step_name": step_name or step_no or "未分配工序",
            "device_count": 0,
            "total": 0,
            "first_pass": 0,
            "retest_pass": 0,
            "fail": 0,
        })
        group["device_count"] += 1
        for field in ("total", "first_pass", "retest_pass", "fail"):
            group[field] += int(metrics.get(field) or 0)

    steps = []
    for group in groups.values():
        total = int(group["total"])
        passed = int(group["first_pass"]) + int(group["retest_pass"])
        steps.append({
            **group,
            "pass_count": passed,
            "yield_rate": round(passed / total * 100, 2) if total else 0.0,
        })
    steps.sort(key=lambda row: (
        str(row.get("process_code") or ""),
        not str(row.get("step_no") or "").isdigit(),
        int(row["step_no"]) if str(row.get("step_no") or "").isdigit() else str(row.get("step_no") or ""),
    ))
    day = datetime.now(config.timezone()).date().isoformat()
    return {"generated_at": db.utc_now_iso(), "day": day, "devices": device_rows, "steps": steps}


def dashboard_live_snapshot() -> dict:
    """合并工艺设备工位状态、今日指标与工序汇总，供看板首屏加载。"""
    device_data = dashboard_device_snapshot()
    metric_data = dashboard_metrics_snapshot()
    metrics_by_key = {
        (
            str(row.get("process_code") or ""),
            str(row.get("device_id") or ""),
            int(row.get("station_no") or 1),
        ): row.get("metrics") or _zero_device_metrics()
        for row in metric_data["devices"]
    }
    devices = []
    for row in device_data["devices"]:
        key = (
            str(row.get("process_code") or ""),
            str(row.get("device_id") or ""),
            int(row.get("station_no") or 1),
        )
        devices.append({
            **row,
            "metrics": dict(metrics_by_key.get(key) or _zero_device_metrics()),
        })
    return {
        "generated_at": db.utc_now_iso(),
        "day": metric_data["day"],
        "processes": dashboard_process_options(),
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
