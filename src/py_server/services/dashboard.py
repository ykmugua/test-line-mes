"""设备状态、看板汇总与统计查询。"""

from __future__ import annotations

from .. import config, constants, db
from ..application import device_status as _device_status_uc
from ..repositories import (
    active_product_repo,
    dashboard_device_repo,
    dashboard_repo,
    dashboard_settings_repo,
    dashboard_statistics_repo,
    device_heartbeat_repo,
    device_station_repo,
    master_data_repo,
    process_resource_repo,
    station_repo,
    station_test_state_repo,
    upstream_repo,
)
from datetime import date, datetime
from .common import NotFoundError, ValidationError, _clean_text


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
    fixture_unit_counts: dict[str, int] = {}
    for fixture in master_data_repo.list_fixtures():
        model = str(fixture.get("fixture_model") or "").strip()
        if not model:
            continue
        unit_count = max(1, int(fixture.get("unit_count") or 1))
        fixture_unit_counts[model] = max(fixture_unit_counts.get(model, 1), unit_count)

    links_by_station: dict[tuple[str, int], dict[tuple[str, str], dict]] = {}
    stations_by_model_id: dict[int, list[dict]] = {}
    for fixture_row in process_resource_repo.list_process_step_station_fixtures():
        model_id = int(fixture_row.get("step_device_model_id") or 0)
        stations_by_model_id.setdefault(model_id, []).append(fixture_row)
    for model_row in process_resource_repo.list_process_step_device_models():
        process_code = str(model_row.get("process_code") or "")
        step_no = str(model_row.get("step_no") or "")
        model = str(model_row.get("device_model") or "").strip()
        process = process_by_code.get(process_code)
        if not process_code or not step_no or step_no in {"END", "LOCK"} or process is None or not model:
            continue
        for assignment in stations_by_model_id.get(int(model_row["id"]), []):
            station_no = int(assignment.get("station_no") or 0)
            fixture_model = str(assignment.get("fixture_model") or "").strip()
            for device in devices_by_model.get(model, []):
                if station_no < 0 or station_no >= max(1, int(device.get("station_count") or 1)):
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
                    "fixture_model": fixture_model,
                    "fixture_unit_count": fixture_unit_counts.get(fixture_model, 1),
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
    station_no = int(row.get("station_no") or 0)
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
        fixture_model = str(link.get("fixture_model") or "")
        if step_no and step_no not in seen_steps:
            seen_steps.add(step_no)
            steps.append({
                "step_no": step_no,
                "step_name": str(link.get("step_name") or step_no),
                "sequence_no": int(link.get("sequence_no") or 0),
                "fixture_model": fixture_model,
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
        "fixture_model": str(primary.get("fixture_model") or ""),
        "fixture_unit_count": max(1, int(primary.get("fixture_unit_count") or 1)),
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
        raise ValidationError("工位号必须是非负整数") from exc
    if clean_station < 0:
        raise ValidationError("工位号必须是非负整数")
    if not dashboard_device_repo.set_visible(code, clean_id, clean_station, bool(visible)):
        raise NotFoundError(f"工艺 {code} 下不存在设备 {clean_id} 工位 {clean_station + 1}")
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


def station_summary(device_id: str, station_no: int = 0) -> dict | None:
    """按设备工位读取看板汇总；供 UI 通过 HTTP 获取。"""
    return station_repo.get_by_device(device_id, station_no=station_no)


def station_barcode_cards(device_id: str, station_no: int = 0) -> list[dict]:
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

    cards = [
        {
            "barcode": str(row.get("barcode") or ""),
            "traycode": str(row.get("traycode") or constants.MISSING_VALUE),
            "tray_slot": str(row.get("tray_slot") or ""),
            "board_status": str(row.get("board_status") or ""),
            "current_step": str(row.get("current_step") or ""),
            "test_status": "idle",
            "test_time": "",
        }
        for row in sorted(rows, key=_sort_key)
        if str(row.get("barcode") or "").strip()
    ]
    latest_results = station_repo.latest_results_by_barcode(
        device_id,
        int(station_no),
        [card["barcode"] for card in cards],
    )
    for card in cards:
        detail = latest_results.get(card["barcode"]) or {}
        result = detail.get("result")
        card["test_status"] = (
            "pass" if result == constants.TEST_RESULT_PASS
            else "fail" if result == constants.TEST_RESULT_FAIL
            else "idle"
        )
        card["test_time"] = str(detail.get("test_execute_time") or "")
    return cards


def _time_to_epoch_ms(value: object) -> int | None:
    parsed = db.parse_ts(str(value or "").strip())
    return int(parsed.timestamp() * 1000) if parsed is not None else None


def _empty_barcode_slot(unit_no: int, *, last_ended_at: str = "") -> dict:
    last_ended_text = str(last_ended_at or "").strip()
    return {
        "unit_no": unit_no,
        "barcode": "",
        "traycode": "",
        "tray_slot": "",
        "test_status": constants.SLOT_STATUS_IDLE,
        "test_time": "",
        "started_at": "",
        "ended_at": "",
        "last_ended_at": last_ended_text,
        "started_at_ms": None,
        "ended_at_ms": None,
        "last_ended_at_ms": _time_to_epoch_ms(last_ended_text),
    }


def _build_station_barcode_slots(
    states: dict[int, dict],
    unit_count: int,
    *,
    idle_threshold_seconds: int,
    now_ts: int,
) -> list[dict]:
    """按治具测试单元数生成条码槽位；状态只来自 test-start / test-end。"""
    limit = max(1, int(unit_count or 1))
    slots: list[dict] = []
    ended_statuses = {
        constants.SLOT_STATUS_PASS,
        constants.SLOT_STATUS_FAIL,
        constants.SLOT_STATUS_CANCEL,
    }
    valid_statuses = {constants.SLOT_STATUS_TESTING, *ended_statuses}
    for unit_no in range(0, limit):
        state = (states or {}).get(unit_no) or {}
        barcode = str(state.get("barcode") or "").strip()
        raw_status = str(state.get("status") or constants.SLOT_STATUS_IDLE)
        started_text = str(state.get("started_at") or "").strip()
        ended_text = str(state.get("ended_at") or "").strip()
        if not barcode or raw_status not in valid_statuses:
            slots.append(_empty_barcode_slot(unit_no, last_ended_at=ended_text))
            continue
        if raw_status in ended_statuses:
            ended = db.parse_ts(ended_text)
            if ended is not None and now_ts - int(ended.timestamp()) > int(idle_threshold_seconds or 0):
                slots.append(_empty_barcode_slot(unit_no, last_ended_at=ended_text))
                continue
        is_testing = raw_status == constants.SLOT_STATUS_TESTING
        test_time = started_text if is_testing else ended_text
        slots.append({
            "unit_no": unit_no,
            "barcode": barcode,
            "traycode": "",
            "tray_slot": "",
            "test_status": raw_status,
            "test_time": test_time,
            "started_at": started_text,
            "ended_at": "" if is_testing else ended_text,
            "last_ended_at": "" if is_testing else ended_text,
            "started_at_ms": _time_to_epoch_ms(started_text),
            "ended_at_ms": None if is_testing else _time_to_epoch_ms(ended_text),
            "last_ended_at_ms": None if is_testing else _time_to_epoch_ms(ended_text),
        })
    return slots


def _station_fixture_unit_limit(device_id: str, station_no: int) -> int:
    catalog = _dashboard_device_catalog()
    binding = catalog.get((device_id, int(station_no))) or {}
    counts = [
        max(1, int(link.get("fixture_unit_count") or 1))
        for link in binding.get("links") or []
    ]
    return max(counts) if counts else 0


def device_status(device_id: str, station_no: int = 0) -> dict:
    """读取工位状态：禁用 / 离线 / 在线，由工位启用状态和心跳计算。"""
    device_id = _clean_text(device_id, "设备标识")
    try:
        station = int(station_no)
    except (TypeError, ValueError) as exc:
        raise ValidationError("工位号必须是非负整数") from exc
    if station < 0:
        raise ValidationError("工位号必须是非负整数")
    state = device_station_repo.get_station_state(device_id, station)
    if state is None:
        raise NotFoundError(f"设备 {device_id} 工位 {station + 1} 不存在")
    settings = dashboard_settings_repo.get_settings()
    timeout = int(settings["heartbeat_timeout_seconds"])
    last_seen_ts, last_seen_text = device_heartbeat_repo.last_seen_info(device_id, station)
    resolved = _device_status_uc.resolve_station_status(
        enabled=bool(state["enabled"]),
        last_seen_at=last_seen_ts,
        heartbeat_timeout=timeout,
    )
    return {
        "device_id": state["device_id"],
        "station_no": state["station_no"],
        "enabled": bool(resolved["enabled"]),
        "online": bool(resolved["online"]),
        "status": resolved["status"],
        "last_seen_at": last_seen_text,
        "heartbeat_timeout_seconds": timeout,
    }


def record_device_heartbeat(device_id: str, station_no: int | None = None) -> dict:
    """记录设备工位心跳，并返回工位在线/禁用状态。"""
    device_id = _clean_text(device_id, "设备标识")
    station = None
    if station_no is not None:
        try:
            station = int(station_no)
        except (TypeError, ValueError) as exc:
            raise ValidationError("工位号必须是非负整数") from exc
        if station < 0:
            raise ValidationError("工位号必须是非负整数")
    try:
        device_heartbeat_repo.touch(device_id, station)
    except KeyError as exc:
        raise NotFoundError(f"设备 {device_id} 未注册") from exc
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return device_status(device_id, 0 if station is None else station)


def record_test_start(
    *,
    device_id: str,
    station_no: int,
    fixture_unit_no: int,
    barcode: str,
) -> dict:
    """记录单个治具测试单元的测试开始，将对应条码槽位置为测试中。"""
    device_id = _clean_text(device_id, "设备标识")
    clean_barcode = _clean_text(barcode, "条码")
    try:
        station = int(station_no)
        unit_no = int(fixture_unit_no)
    except (TypeError, ValueError) as exc:
        raise ValidationError("工位号和治具单元号必须是整数（协议值从 0 开始）") from exc
    if station < 0 or unit_no < 0:
        raise ValidationError("工位号和治具单元号必须是非负整数")
    state = device_station_repo.get_station_state(device_id, station)
    if state is None:
        raise NotFoundError(f"设备 {device_id} 工位 {station + 1} 不存在")
    limit = _station_fixture_unit_limit(device_id, station)
    if limit and unit_no >= limit:
        raise ValidationError(f"治具测试单元 {unit_no + 1} 超出工位配置的最大单元数 {limit}")
    started_at = db.utc_now_iso()
    try:
        saved = station_test_state_repo.start_test(
            device_id, station, unit_no, clean_barcode, started_at
        )
    except KeyError as exc:
        raise NotFoundError(f"设备 {device_id} 未注册") from exc
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return {
        **saved,
        "status_key": constants.SLOT_STATUS_TESTING,
        "status": constants.DEVICE_STATUS_TESTING,
    }


def record_test_end(
    *,
    device_id: str,
    station_no: int,
    fixture_unit_no: int,
    barcode: str,
    result: int,
) -> dict:
    """结束单个治具测试单元：1=通过、0=失败、-1=取消。"""
    device_id = _clean_text(device_id, "设备标识")
    clean_barcode = _clean_text(barcode, "条码")
    try:
        station = int(station_no)
        unit_no = int(fixture_unit_no)
        result_value = int(result)
    except (TypeError, ValueError) as exc:
        raise ValidationError("工位号、治具单元号和结果必须是整数") from exc
    if station < 0 or unit_no < 0:
        raise ValidationError("工位号和治具单元号必须是非负整数")
    if result_value not in (-1, 0, 1):
        raise ValidationError("result 只能是 -1、0 或 1")
    state = device_station_repo.get_station_state(device_id, station)
    if state is None:
        raise NotFoundError(f"设备 {device_id} 工位 {station + 1} 不存在")
    limit = _station_fixture_unit_limit(device_id, station)
    if limit and unit_no >= limit:
        raise ValidationError(f"治具测试单元 {unit_no + 1} 超出工位配置的最大单元数 {limit}")
    ended_text = db.utc_now_iso()
    try:
        saved = station_test_state_repo.end_test(
            device_id, station, unit_no, clean_barcode, result_value, ended_text, ""
        )
    except KeyError as exc:
        raise NotFoundError(f"设备 {device_id} 未注册") from exc
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    status_labels = {
        constants.SLOT_STATUS_PASS: constants.STATUS_PASS_TEXT,
        constants.SLOT_STATUS_FAIL: constants.STATUS_FAIL_TEXT,
        constants.SLOT_STATUS_CANCEL: "取消",
    }
    return {
        **saved,
        "result": result_value,
        "status_key": saved["status"],
        "status": status_labels.get(saved["status"], constants.DEVICE_STATUS_IDLE),
    }


def set_station_enabled(device_id: str, station_no: int, enabled: bool) -> dict:
    """禁用或启用物理工位；禁用优先于在线/离线状态。"""
    device_id = _clean_text(device_id, "设备标识")
    try:
        station = int(station_no)
    except (TypeError, ValueError) as exc:
        raise ValidationError("工位号必须是非负整数") from exc
    if station < 0:
        raise ValidationError("工位号必须是非负整数")
    try:
        state = device_station_repo.set_station_enabled(device_id, station, bool(enabled))
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    if state is None:
        raise NotFoundError(f"设备 {device_id} 工位 {station + 1} 不存在")
    return device_status(device_id, station)


def dashboard_settings() -> dict:
    """读取看板阈值配置。"""
    return dashboard_settings_repo.get_settings()


def update_dashboard_settings(heartbeat_timeout_seconds: int, idle_threshold_seconds: int) -> dict:
    """保存看板阈值配置。"""
    try:
        return dashboard_settings_repo.update_settings(
            heartbeat_timeout_seconds,
            idle_threshold_seconds,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def station_fail_details(
    device_id: str,
    station_no: int = 0,
    limit: int = 50,
    process_code: str | None = None,
) -> list[dict]:
    """按设备工位读取选中工艺今日的失败项明细；供看板失败详情列表使用。"""
    return station_repo.list_fail_details(
        device_id,
        station_no=station_no,
        process_code=process_code,
        today_only=True,
        limit=limit,
    )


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
    return str(row.get("device_id") or ""), int(row.get("station_no") or 0)


def dashboard_device_snapshot() -> dict:
    """返回全部工艺监控设备工位的工位状态与测试单元条码槽位。"""
    devices = []
    status_cache: dict[tuple[str, int], dict] = {}
    state_cache: dict[tuple[str, int], dict[int, dict]] = {}
    settings = dashboard_settings_repo.get_settings()
    idle_threshold = int(settings["idle_threshold_seconds"])
    now = db.utc_now()
    now_ts = int(now.timestamp())
    for item in dashboard_device_config():
        if not item.get("active"):
            continue
        device_id = str(item.get("device_id") or "")
        station_no = int(item.get("station_no") or 0)
        key = (device_id, station_no)
        status = status_cache.get(key)
        if status is None:
            status = device_status(device_id, station_no)
            status_cache[key] = status
        states = state_cache.get(key)
        if states is None:
            states = station_test_state_repo.list_states(device_id, station_no)
            state_cache[key] = states
        barcode_slots = _build_station_barcode_slots(
            states,
            int(item.get("fixture_unit_count") or 1),
            idle_threshold_seconds=idle_threshold,
            now_ts=now_ts,
        )
        devices.append({
            **item,
            "status": status.get("status"),
            "enabled": bool(status.get("enabled")),
            "online": bool(status.get("online")),
            "last_seen_at": status.get("last_seen_at") or "",
            "heartbeat_timeout_seconds": int(status.get("heartbeat_timeout_seconds") or 0),
            "barcode_slots": barcode_slots,
        })
    return {
        "generated_at": db.format_time(now),
        "generated_at_ms": int(now.timestamp() * 1000),
        "devices": devices,
    }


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
        station_no = int(item.get("station_no") or 0)
        metrics = dict(metrics_by_station.get((process_code, device_id, station_no)) or _zero_device_metrics())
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
            int(row.get("station_no") or 0),
        ): row.get("metrics") or _zero_device_metrics()
        for row in metric_data["devices"]
    }
    devices = []
    for row in device_data["devices"]:
        key = (
            str(row.get("process_code") or ""),
            str(row.get("device_id") or ""),
            int(row.get("station_no") or 0),
        )
        devices.append({
            **row,
            "metrics": dict(metrics_by_key.get(key) or _zero_device_metrics()),
        })
    now = db.utc_now()
    return {
        "generated_at": db.format_time(now),
        "generated_at_ms": int(now.timestamp() * 1000),
        "day": metric_data["day"],
        "processes": dashboard_process_options(),
        "devices": devices,
        "steps": metric_data["steps"],
    }

def dashboard_statistics(
    *,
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
    try:
        return dashboard_statistics_repo.statistics_snapshot(
            start=start,
            end=end,
            monthly_start_year=monthly_start_year,
            monthly_end_year=monthly_end_year,
            daily_start_date=daily_start_date,
            daily_end_date=daily_end_date,
            hourly_date=hourly_date,
            process_code=(process_code or "").strip() or None,
            component_code=(component_code or "").strip() or None,
            step_no=(step_no or "").strip() or None,
            device_code=(device_code or "").strip() or None,
            unit=(unit or "device").strip() or "device",
            station_no=station_no,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def dashboard_failure_multidim(
    *,
    start: str | None = None,
    end: str | None = None,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
    unit: str = "device",
    station_no: int | None = None,
    dimensions: list[str] | None = None,
    values: dict[str, list[str]] | None = None,
) -> dict:
    """读取统计页不良多维分析数据。"""
    try:
        return dashboard_statistics_repo.failure_multidim_snapshot(
            start=start,
            end=end,
            process_code=(process_code or "").strip() or None,
            component_code=(component_code or "").strip() or None,
            step_no=(step_no or "").strip() or None,
            device_code=(device_code or "").strip() or None,
            unit=(unit or "device").strip() or "device",
            station_no=station_no,
            dimensions=dimensions,
            values=values,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def dashboard_statistics_options() -> dict:
    """读取统计页下拉筛选选项。"""
    return dashboard_statistics_repo.statistics_options()
