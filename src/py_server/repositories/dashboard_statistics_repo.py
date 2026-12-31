"""监控统计页聚合：最终测试报告按工件条码去重，时间以 create_time 为准。"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Iterable

from sqlalchemy import select

from .. import config, db, engine
from ..constants import FINAL_REPORT_TRUE, INTERNAL_FLOW_STEP_NOS, TEST_RESULT_PASS
from .base import Conn, rows_to_dicts, with_read_conn


TARGET_YIELD = 98.0


def _final_records(conn: Conn) -> list[dict]:
    rows = rows_to_dicts(
        conn.execute(
            select(engine.test_records).where(
                engine.test_records.c.is_final_report == FINAL_REPORT_TRUE
            )
        ).fetchall()
    )
    result = []
    for row in rows:
        ts = db.parse_ts(row.get("create_time"))
        barcode = str(row.get("barcode") or "").strip()
        if ts is None or not barcode:
            continue
        result.append({**row, "barcode": barcode, "ts": ts})
    return result


def _filter_records(
    records: Iterable[dict],
    *,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
    station_no: int | None = None,
) -> list[dict]:
    filters = {
        "process_code": process_code,
        "component_code": component_code,
        "step_no": step_no,
        "device_code": device_code,
    }
    active = {key: value for key, value in filters.items() if value}
    return [
        row for row in records
        if all(str(row.get(key) or "") == value for key, value in active.items())
        and (station_no is None or int(row.get("station_no") or 0) == station_no)
    ]


def _latest_per_barcode(records: Iterable[dict]) -> list[dict]:
    latest: dict[str, dict] = {}
    for row in records:
        current = latest.get(row["barcode"])
        if current is None or row["ts"] >= current["ts"]:
            latest[row["barcode"]] = row
    return list(latest.values())


def _metrics(records: Iterable[dict]) -> dict:
    rows = list(records)
    production = len(rows)
    pass_count = sum(1 for row in rows if row.get("result") == TEST_RESULT_PASS)
    return {
        "production": production,
        "pass_count": pass_count,
        "fail_count": production - pass_count,
        "yield_rate": round(pass_count / production * 100, 2) if production else 0.0,
    }


def _fail_steps(row: dict) -> list[str]:
    """把 fail_test_steps JSON 转成失败步骤列表。"""
    value = row.get("fail_test_steps")
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return [text]
    if isinstance(parsed, list):
        return [str(item) for item in parsed if str(item).strip()]
    return [str(parsed)] if str(parsed).strip() else []


def _group_metrics(records: Iterable[dict], key_fn) -> dict:
    groups: dict = {}
    for row in records:
        key = key_fn(row)
        if key not in (None, ""):
            groups.setdefault(key, []).append(row)
    return {key: _metrics(rows) for key, rows in groups.items()}


def _day_start(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), tzinfo=config.timezone())


def _month_start(day: date) -> datetime:
    return _day_start(day.replace(day=1))


_MINUTE_INPUT_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}$")
_DATE_INPUT_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _parse_range_boundary(value: str | date | datetime, *, end_of_range: bool) -> datetime:
    """把统计区间端点解析为业务时区的分钟精度时间。"""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, datetime.min.time())
        if end_of_range:
            parsed = parsed.replace(hour=23, minute=59)
    else:
        text = str(value or "").strip()
        if _DATE_INPUT_RE.fullmatch(text):
            parsed = datetime.strptime(text, "%Y-%m-%d")
            if end_of_range:
                parsed = parsed.replace(hour=23, minute=59)
        elif _MINUTE_INPUT_RE.fullmatch(text):
            parsed = datetime.strptime(text, "%Y-%m-%dT%H:%M")
        else:
            raise ValueError("时间格式应为 YYYY-MM-DDTHH:mm 或 YYYY-MM-DD")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=config.timezone())
    else:
        parsed = parsed.astimezone(config.timezone())
    return parsed.replace(second=0, microsecond=0)


def _coerce_date(value: str | date | datetime) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not _DATE_INPUT_RE.fullmatch(text):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    return datetime.strptime(text, "%Y-%m-%d").date()


def _resolve_time_range(
    *,
    start: str | date | datetime | None,
    end: str | date | datetime | None,
    daily_start_date: date | None,
    daily_end_date: date | None,
) -> tuple[datetime, datetime]:
    """解析新区间参数或旧日期参数，返回闭区间分钟端点。"""
    if start is not None or end is not None:
        if start is None or end is None:
            raise ValueError("开始时间和结束时间必须同时提供")
        range_start = _parse_range_boundary(start, end_of_range=False)
        range_end = _parse_range_boundary(end, end_of_range=True)
    elif daily_start_date is not None or daily_end_date is not None:
        if daily_start_date is None or daily_end_date is None:
            raise ValueError("开始日期和结束日期必须同时提供")
        start_day = _coerce_date(daily_start_date)
        end_day = _coerce_date(daily_end_date)
        if end_day < start_day:
            raise ValueError("结束日期不能早于开始日期")
        range_start = _day_start(start_day)
        range_end = _day_start(end_day).replace(hour=23, minute=59)
    else:
        raise ValueError("请提供统计开始和结束时间")
    if range_end < range_start:
        raise ValueError("结束时间不能早于开始时间")
    return range_start, range_end


def _hour_buckets(start: datetime, end: datetime) -> tuple[str, list[datetime]]:
    """按自然整点小时桶数量决定趋势粒度；超过 24 桶时不生成小时桶。"""
    first_hour = start.replace(minute=0, second=0, microsecond=0)
    last_hour = end.replace(minute=0, second=0, microsecond=0)
    wall_clock_hours = int(
        (last_hour.replace(tzinfo=None) - first_hour.replace(tzinfo=None)).total_seconds()
        // 3600
    ) + 1
    if wall_clock_hours > 24:
        return "day", []
    return "hour", [first_hour + timedelta(hours=index) for index in range(wall_clock_hours)]


def _hourly_series(records: Iterable[dict], hours: list[datetime]) -> list[dict]:
    """按覆盖的自然整点小时聚合，空小时补零；区间无数据时返回空数组。"""
    rows = list(records)
    if not rows or not hours:
        return []
    buckets: dict[datetime, list[dict]] = {hour: [] for hour in hours}
    for row in rows:
        hour = row["ts"].replace(minute=0, second=0, microsecond=0)
        if hour in buckets:
            buckets[hour].append(row)
    cross_day = hours[0].date() != hours[-1].date()
    label_format = "%m-%d %H:00" if cross_day else "%H:00"
    return [
        {"label": hour.strftime(label_format), **_metrics(buckets[hour])}
        for hour in hours
    ]


def _series(records: Iterable[dict], label_fn) -> list[dict]:
    buckets: dict[str, list[dict]] = {}
    for row in records:
        buckets.setdefault(label_fn(row["ts"]), []).append(row)
    return [
        {"label": label, **_metrics(rows)}
        for label, rows in sorted(buckets.items(), key=lambda item: item[0])
    ]


def _device_names(conn: Conn) -> dict[str, str]:
    return {
        str(row.get("device_code") or ""): str(
            row.get("device_name") or row.get("device_code") or ""
        )
        for row in rows_to_dicts(conn.execute(select(engine.devices)).fetchall())
    }


def _station_label(device_code: str, station_no: int, device_names: dict[str, str]) -> str:
    """生成工位显示标签：设备名（缺省设备编码） · 工位 N（1 基显示）。"""
    return f"{device_names.get(device_code, device_code)} · 工位 {station_no + 1}"


def _station_options(conn: Conn) -> list[dict]:
    """从设备主数据的未删除设备展开 0 基工位选项，station_count 缺省按 1。"""
    stations: list[dict] = []
    for row in rows_to_dicts(conn.execute(select(engine.devices)).fetchall()):
        if int(row.get("deleted") or 0):
            continue
        device_code = str(row.get("device_code") or "")
        if not device_code:
            continue
        device_name = str(row.get("device_name") or device_code)
        raw_count = row.get("station_count")
        station_count = max(1, int(raw_count)) if raw_count is not None else 1
        for station_no in range(station_count):
            stations.append(
                {
                    "device_code": device_code,
                    "device_name": device_name,
                    "station_no": station_no,
                    "station_label": f"{device_name} · 工位 {station_no + 1}",
                }
            )
    stations.sort(key=lambda item: (item["device_code"], item["station_no"]))
    return stations


def statistics_options(conn: Conn | None = None) -> dict:
    """返回统计页筛选选项，选项来自主数据与最终报告快照。"""
    if conn is None:
        with with_read_conn() as own:
            return statistics_options(own)
    records = _final_records(conn)
    processes = {str(row.get("process_code") or "") for row in records}
    components = {str(row.get("component_code") or "") for row in records}
    steps = {
        str(row.get("step_no") or "")
        for row in records
        if str(row.get("step_no") or "") not in INTERNAL_FLOW_STEP_NOS
    }
    devices = {str(row.get("device_code") or "") for row in records}
    processes.update(
        str(row.get("process_code") or "")
        for row in rows_to_dicts(conn.execute(select(engine.processes)).fetchall())
    )
    components.update(
        str(row.get("component_code") or "")
        for row in rows_to_dicts(conn.execute(select(engine.components)).fetchall())
    )
    steps.update(
        str(row.get("step_no") or "")
        for row in rows_to_dicts(conn.execute(select(engine.steps)).fetchall())
        if str(row.get("step_no") or "") not in INTERNAL_FLOW_STEP_NOS
    )
    devices.update(
        str(row.get("device_code") or "")
        for row in rows_to_dicts(conn.execute(select(engine.devices)).fetchall())
    )
    step_names = {
        str(row.get("step_no") or ""): str(row.get("step_name") or "")
        for row in rows_to_dicts(conn.execute(select(engine.steps)).fetchall())
    }
    device_names = _device_names(conn)
    years = sorted({row["ts"].year for row in records}, reverse=True)
    return {
        "process_codes": sorted(value for value in processes if value),
        "component_codes": sorted(value for value in components if value),
        "steps": [
            {"step_no": value, "step_name": step_names.get(value, "")}
            for value in sorted(value for value in steps if value)
        ],
        "devices": [
            {"device_code": value, "device_name": device_names.get(value, value)}
            for value in sorted(value for value in devices if value)
        ],
        "stations": _station_options(conn),
        "years": years,
    }


def device_today_metrics(conn: Conn | None = None) -> dict[tuple[str, str, int], dict]:
    """按工艺、设备工位统计业务时区“今天”的看板卡片指标。"""
    if conn is None:
        with with_read_conn() as own:
            return device_today_metrics(own)
    now = datetime.now(config.timezone())
    start = _day_start(now.date())
    end = start + timedelta(days=1)
    records = [row for row in _final_records(conn) if start <= row["ts"] < end]
    by_station: dict[tuple[str, str, int], list[dict]] = {}
    for row in records:
        device_code = str(row.get("device_code") or "")
        process_code = str(row.get("process_code") or "")
        station_no = int(row.get("station_no") or 0)
        if device_code:
            by_station.setdefault((process_code, device_code, station_no), []).append(row)

    result: dict[tuple[str, str, int], dict] = {}
    for station_key, rows in by_station.items():
        total = len(rows)
        pass_rows = [row for row in rows if row.get("result") == TEST_RESULT_PASS]
        by_barcode: dict[str, int] = {}
        for row in pass_rows:
            barcode = str(row.get("barcode") or "")
            if barcode:
                by_barcode[barcode] = by_barcode.get(barcode, 0) + 1
        first_pass = len(by_barcode)
        retest_pass = len(pass_rows) - first_pass
        result[station_key] = {
            "total": total,
            "first_pass": first_pass,
            "retest_pass": retest_pass,
            "fail": total - len(pass_rows),
            "yield_rate": round(len(pass_rows) / total * 100, 2) if total else 0.0,
        }
    return result


_FAILURE_MULTIDIM_DIMENSIONS = (
    ("component", "组件/产品型号"),
    ("device", "设备"),
    ("station", "工位"),
    ("fixture", "治具"),
    ("fixture_unit", "治具测试单元"),
    ("program", "程序"),
)
_FAILURE_MULTIDIM_LABELS = dict(_FAILURE_MULTIDIM_DIMENSIONS)


def _normalize_dimension_text(value) -> str:
    text = str(value or "").strip()
    if not text or text == "/":
        return ""
    return text


def _normalize_dimension_index(value) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        index = int(text)
    except (TypeError, ValueError):
        return None
    return index if index >= 0 else None


def _failure_dimension_value(
    row: dict,
    dimension: str,
    device_names: dict[str, str],
) -> tuple[str, str]:
    """返回多维失败分析的规范化键与可读标签。"""
    if dimension == "component":
        component = _normalize_dimension_text(row.get("component_code"))
        return component, component or "未记录型号"

    if dimension == "device":
        device = _normalize_dimension_text(row.get("device_code"))
        return device, (device_names.get(device, device) if device else "未记录设备")

    if dimension == "station":
        device = _normalize_dimension_text(row.get("device_code"))
        station_no = _normalize_dimension_index(row.get("station_no"))
        if device and station_no is not None:
            return f"{device}|{station_no}", _station_label(device, station_no, device_names)
        if device:
            return f"{device}|", f"{device_names.get(device, device)} · 未记录工位"
        if station_no is not None:
            return f"|{station_no}", f"未记录设备 · 工位 {station_no + 1}"
        return "", "未记录工位"

    if dimension == "fixture":
        fixture = _normalize_dimension_text(row.get("fixture_code"))
        return fixture, fixture or "未记录治具"

    if dimension == "fixture_unit":
        fixture = _normalize_dimension_text(row.get("fixture_code"))
        unit_no = _normalize_dimension_index(row.get("fixture_unit_no"))
        if fixture and unit_no is not None:
            return f"{fixture}|{unit_no}", f"{fixture} · 单元 {unit_no + 1}"
        if fixture:
            return f"{fixture}|", f"{fixture} · 未记录单元"
        if unit_no is not None:
            return f"|{unit_no}", f"未记录治具 · 单元 {unit_no + 1}"
        return "", "未记录单元"

    if dimension == "program":
        program_code = _normalize_dimension_text(row.get("program_code"))
        program_version = _normalize_dimension_text(row.get("program_version"))
        if program_code and program_version:
            return f"{program_code}|{program_version}", f"{program_code} · {program_version}"
        if program_code:
            return f"{program_code}|", program_code
        if program_version:
            return f"|{program_version}", program_version
        return "", "未记录程序"

    raise ValueError(f"不支持的分析维度：{dimension}")


def failure_multidim_snapshot(
    *,
    start: str | date | datetime | None = None,
    end: str | date | datetime | None = None,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
    unit: str = "device",
    station_no: int | None = None,
    dimensions: list[str] | None = None,
    values: dict[str, list[str]] | None = None,
    conn: Conn | None = None,
) -> dict:
    """按所选维度组合分析失败最终报告；失败原因按失败步骤计数。"""
    if unit not in {"device", "station"}:
        raise ValueError("统计单位仅支持 device 或 station")
    if station_no is not None and station_no < 0:
        raise ValueError("工位号不能小于 0")
    range_start, range_end = _resolve_time_range(
        start=start,
        end=end,
        daily_start_date=None,
        daily_end_date=None,
    )
    if conn is None:
        with with_read_conn() as own:
            return failure_multidim_snapshot(
                start=range_start,
                end=range_end,
                process_code=process_code,
                component_code=component_code,
                step_no=step_no,
                device_code=device_code,
                unit=unit,
                station_no=station_no,
                dimensions=dimensions,
                values=values,
                conn=own,
            )

    selected_dimensions = [str(item) for item in (dimensions or [])]
    if not selected_dimensions:
        raise ValueError("请至少选择一个分析维度")
    unknown_dimensions = [item for item in selected_dimensions if item not in _FAILURE_MULTIDIM_LABELS]
    if unknown_dimensions:
        raise ValueError(f"不支持的分析维度：{', '.join(unknown_dimensions)}")
    if len(set(selected_dimensions)) != len(selected_dimensions):
        raise ValueError("分析维度不能重复")

    value_filters = values or {}
    for key, selected_values in value_filters.items():
        if key not in _FAILURE_MULTIDIM_LABELS:
            raise ValueError(f"不支持的分析维度：{key}")
        if key not in selected_dimensions:
            raise ValueError(f"维度值筛选必须对应已选分析维度：{key}")
        if not isinstance(selected_values, list) or any(not isinstance(item, str) for item in selected_values):
            raise ValueError(f"{_FAILURE_MULTIDIM_LABELS[key]}筛选值格式不正确")

    station_filter = station_no if unit == "station" else None
    records = _filter_records(
        _final_records(conn),
        process_code=process_code,
        component_code=component_code,
        step_no=step_no,
        device_code=device_code,
        station_no=station_filter,
    )
    canonical = _latest_per_barcode(records)
    range_end_exclusive = range_end + timedelta(minutes=1)
    failure_rows = [
        row
        for row in canonical
        if range_start <= row["ts"] < range_end_exclusive and row.get("result") != TEST_RESULT_PASS
    ]
    device_names = _device_names(conn)
    decorated_rows = [
        (
            row,
            {
                dimension: _failure_dimension_value(row, dimension, device_names)
                for dimension, _ in _FAILURE_MULTIDIM_DIMENSIONS
            },
        )
        for row in failure_rows
    ]

    options_by_dimension: dict[str, list[dict]] = {}
    for dimension, _ in _FAILURE_MULTIDIM_DIMENSIONS:
        options: dict[str, str] = {}
        for _, dimension_values in decorated_rows:
            key, label = dimension_values[dimension]
            options.setdefault(key, label)
        options_by_dimension[dimension] = [
            {"key": key, "value": key, "label": label}
            for key, label in sorted(options.items(), key=lambda item: (item[1], item[0]))
        ]

    allowed_values: dict[str, set[str]] = {}
    for dimension in selected_dimensions:
        requested = value_filters.get(dimension)
        if requested is None or not requested:
            continue
        known_keys = {item["key"] for item in options_by_dimension[dimension]}
        invalid_values = [item for item in requested if item not in known_keys]
        if invalid_values:
            raise ValueError(
                f"{_FAILURE_MULTIDIM_LABELS[dimension]}筛选值不存在：{', '.join(invalid_values)}"
            )
        allowed_values[dimension] = set(requested)

    analysis_rows = [
        (row, dimension_values)
        for row, dimension_values in decorated_rows
        if all(
            dimension not in allowed_values
            or dimension_values[dimension][0] in allowed_values[dimension]
            for dimension in selected_dimensions
        )
    ]

    grouped: dict[str, dict] = {}
    overall_reason_counts: dict[str, int] = {}
    total_failure_steps = 0
    for row, dimension_values in analysis_rows:
        identity = [dimension_values[dimension][0] for dimension in selected_dimensions]
        group_key = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
        labels = {dimension: dimension_values[dimension][1] for dimension in selected_dimensions}
        normalized_values = {dimension: dimension_values[dimension][0] for dimension in selected_dimensions}
        covered_dimensions = {
            dimension
            for dimension, covering_dimension in (
                ("device", "station"),
                ("fixture", "fixture_unit"),
            )
            if covering_dimension in labels
        }
        display_label = " · ".join(
            label
            for dimension, label in labels.items()
            if dimension not in covered_dimensions
        )
        steps = _fail_steps(row) or ["未记录失败步骤"]
        group = grouped.get(group_key)
        if group is None:
            group = {
                "key": group_key,
                "values": normalized_values,
                "labels": labels,
                "label": display_label,
                "failure_reports": 0,
                "failure_steps": 0,
                "reasons": {},
            }
            grouped[group_key] = group
        group["failure_reports"] += 1
        group["failure_steps"] += len(steps)
        reason_counts = dict(group["reasons"])
        for step in steps:
            overall_reason_counts[step] = overall_reason_counts.get(step, 0) + 1
            reason_counts[step] = reason_counts.get(step, 0) + 1
        group["reasons"] = reason_counts
        total_failure_steps += len(steps)

    groups = list(grouped.values())
    for group in groups:
        group["reasons"] = {
            reason: count
            for reason, count in sorted(
                group["reasons"].items(),
                key=lambda item: (-int(item[1]), item[0]),
            )
        }
    groups.sort(
        key=lambda group: (
            -int(group["failure_steps"]),
            -int(group["failure_reports"]),
            group["label"],
            group["key"],
        )
    )

    return {
        "filters": {
            "start": range_start.strftime("%Y-%m-%dT%H:%M"),
            "end": range_end.strftime("%Y-%m-%dT%H:%M"),
            "process_code": process_code or "",
            "component_code": component_code or "",
            "step_no": step_no or "",
            "device_code": device_code or "",
            "unit": unit,
            **({"station_no": station_no} if station_no is not None else {}),
        },
        "active_dimensions": [
            {"key": dimension, "label": _FAILURE_MULTIDIM_LABELS[dimension]}
            for dimension in selected_dimensions
        ],
        "dimensions": [
            {
                "key": dimension,
                "label": label,
                "active": dimension in selected_dimensions,
                "values": options_by_dimension[dimension],
            }
            for dimension, label in _FAILURE_MULTIDIM_DIMENSIONS
        ],
        "groups": groups,
        "reasons": [
            {"reason": reason, "count": count}
            for reason, count in sorted(
                overall_reason_counts.items(),
                key=lambda item: (-int(item[1]), item[0]),
            )
        ],
        "total_failure_reports": len(analysis_rows),
        "total_failure_steps": total_failure_steps,
    }


def statistics_snapshot(
    *,
    start: str | date | datetime | None = None,
    end: str | date | datetime | None = None,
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
    conn: Conn | None = None,
) -> dict:
    """返回固定 KPI、区间趋势与明细；区间端点按分钟闭区间解释。"""
    if unit not in {"device", "station"}:
        raise ValueError("统计单位仅支持 device 或 station")
    if station_no is not None and station_no < 0:
        raise ValueError("工位号不能小于 0")
    range_start, range_end = _resolve_time_range(
        start=start,
        end=end,
        daily_start_date=daily_start_date,
        daily_end_date=daily_end_date,
    )
    if monthly_start_year is None:
        monthly_start_year = range_start.year
    if monthly_end_year is None:
        monthly_end_year = range_end.year
    if monthly_end_year < monthly_start_year:
        raise ValueError("结束年份不能早于开始年份")
    if conn is None:
        with with_read_conn() as own:
            return statistics_snapshot(
                start=range_start,
                end=range_end,
                monthly_start_year=monthly_start_year,
                monthly_end_year=monthly_end_year,
                hourly_date=hourly_date,
                process_code=process_code,
                component_code=component_code,
                step_no=step_no,
                device_code=device_code,
                unit=unit,
                station_no=station_no,
                conn=own,
            )

    station_filter = station_no if unit == "station" else None
    records = _filter_records(
        _final_records(conn),
        process_code=process_code,
        component_code=component_code,
        step_no=step_no,
        device_code=device_code,
        station_no=station_filter,
    )
    canonical = _latest_per_barcode(records)
    now = datetime.now(config.timezone())
    today = now.date()
    month_start = _month_start(today)
    tomorrow_start = _day_start(today + timedelta(days=1))
    kpis = {
        "cumulative": _metrics(canonical),
        "month": _metrics(row for row in canonical if month_start <= row["ts"] < tomorrow_start),
        "today": _metrics(row for row in canonical if _day_start(today) <= row["ts"] < tomorrow_start),
    }

    monthly_start = _day_start(date(monthly_start_year, 1, 1))
    monthly_end = _day_start(date(monthly_end_year + 1, 1, 1))
    range_end_exclusive = range_end + timedelta(minutes=1)
    trend_granularity, hour_starts = _hour_buckets(range_start, range_end)
    monthly_records = [row for row in canonical if monthly_start <= row["ts"] < monthly_end]
    range_records = [row for row in canonical if range_start <= row["ts"] < range_end_exclusive]
    hourly_records = (
        _hourly_series(range_records, hour_starts)
        if trend_granularity == "hour"
        else []
    )

    device_names = _device_names(conn)
    detail_rows = []
    for code in sorted({str(row.get("device_code") or "") for row in records if row.get("device_code")}):
        device_all = _latest_per_barcode(row for row in records if row.get("device_code") == code)
        device_range = [row for row in device_all if range_start <= row["ts"] < range_end_exclusive]
        device_today = [row for row in device_range if _day_start(today) <= row["ts"] < tomorrow_start]
        device_month = [row for row in device_range if month_start <= row["ts"] < tomorrow_start]
        detail_rows.append(
            {
                "device_code": code,
                "device_name": device_names.get(code, code),
                "range": _metrics(device_range),
                "today": _metrics(device_today),
                "month": _metrics(device_month),
                "cumulative": _metrics(device_all),
                "daily": _series(device_range, lambda ts: ts.strftime("%m-%d")),
                "hourly": (
                    _hourly_series(device_range, hour_starts)
                    if trend_granularity == "hour"
                    else []
                ),
            }
        )

    station_rows = []
    station_keys = sorted(
        {
            (str(row.get("device_code") or ""), int(row.get("station_no") or 0))
            for row in records
            if row.get("device_code")
        }
    )
    for code, station_index in station_keys:
        station_all = _latest_per_barcode(
            row
            for row in records
            if str(row.get("device_code") or "") == code
            and int(row.get("station_no") or 0) == station_index
        )
        station_range = [
            row for row in station_all if range_start <= row["ts"] < range_end_exclusive
        ]
        station_rows.append(
            {
                "device_code": code,
                "device_name": device_names.get(code, code),
                "station_no": station_index,
                "station_label": _station_label(code, station_index, device_names),
                "range": _metrics(station_range),
                "today": _metrics(
                    row for row in station_range if _day_start(today) <= row["ts"] < tomorrow_start
                ),
                "month": _metrics(
                    row for row in station_range if month_start <= row["ts"] < tomorrow_start
                ),
                "cumulative": _metrics(station_all),
                "daily": _series(station_range, lambda ts: ts.strftime("%m-%d")),
                "hourly": (
                    _hourly_series(station_range, hour_starts)
                    if trend_granularity == "hour"
                    else []
                ),
            }
        )

    product_rows = []
    for code in sorted(
        {str(row.get("component_code") or "") for row in records if row.get("component_code")}
    ):
        product_all = _latest_per_barcode(
            row for row in records if row.get("component_code") == code
        )
        product_range = [row for row in product_all if range_start <= row["ts"] < range_end_exclusive]
        product_rows.append(
            {
                "component_code": code,
                "range": _metrics(product_range),
                "today": _metrics(
                    row for row in product_range if _day_start(today) <= row["ts"] < tomorrow_start
                ),
                "month": _metrics(
                    row for row in product_range if month_start <= row["ts"] < tomorrow_start
                ),
                "cumulative": _metrics(product_all),
                "daily": _series(product_range, lambda ts: ts.strftime("%m-%d")),
                "devices": [
                    {"device_code": device_code, **metrics}
                    for device_code, metrics in _group_metrics(
                        product_range, lambda row: str(row.get("device_code") or "")
                    ).items()
                ],
            }
        )

    failure_counts: dict[str, int] = {}
    failure_reason_by_device_counts: dict[tuple[str, str], int] = {}
    failure_reason_by_station_counts: dict[tuple[str, int, str], int] = {}
    failure_records = []
    for row in range_records:
        if row.get("result") != TEST_RESULT_PASS:
            steps = _fail_steps(row) or ["未记录失败步骤"]
            failure_device_code = str(row.get("device_code") or "")
            failure_station_no = int(row.get("station_no") or 0)
            for step in steps:
                failure_counts[step] = failure_counts.get(step, 0) + 1
                if failure_device_code:
                    device_key = (failure_device_code, step)
                    failure_reason_by_device_counts[device_key] = (
                        failure_reason_by_device_counts.get(device_key, 0) + 1
                    )
                    station_key = (failure_device_code, failure_station_no, step)
                    failure_reason_by_station_counts[station_key] = (
                        failure_reason_by_station_counts.get(station_key, 0) + 1
                    )
            failure_records.append(
                {
                    "time": row["ts"].strftime("%Y/%m/%d %H:%M:%S"),
                    "device_code": failure_device_code,
                    "device_name": device_names.get(failure_device_code, ""),
                    "station_no": failure_station_no,
                    "component_code": str(row.get("component_code") or ""),
                    "barcode": str(row.get("barcode") or ""),
                    "test_item": "、".join(steps),
                    "test_record_id": int(row.get("id") or 0),
                }
            )

    production_rows = []
    for key, metrics in _group_metrics(
        range_records,
        lambda row: (str(row.get("device_code") or ""), str(row.get("component_code") or "")),
    ).items():
        device_code, component_code = key
        production_rows.append(
            {
                "device_code": device_code,
                "device_name": device_names.get(device_code, device_code),
                "component_code": component_code,
                **metrics,
            }
        )
    production_rows.sort(key=lambda row: (-int(row["production"]), row["device_code"], row["component_code"]))
    failure_by_device = [
        {"device_code": code, **metrics}
        for code, metrics in _group_metrics(
            (row for row in range_records if row.get("result") != TEST_RESULT_PASS),
            lambda row: str(row.get("device_code") or ""),
        ).items()
    ]
    failure_by_device.sort(key=lambda row: (-int(row["fail_count"]), row["device_code"]))
    failure_by_station = []
    for (code, station_index), metrics in _group_metrics(
        (row for row in range_records if row.get("result") != TEST_RESULT_PASS),
        lambda row: (str(row.get("device_code") or ""), int(row.get("station_no") or 0)),
    ).items():
        failure_by_station.append(
            {
                "device_code": code,
                "station_no": station_index,
                "station_label": _station_label(code, station_index, device_names),
                **metrics,
            }
        )
    failure_by_station.sort(
        key=lambda row: (-int(row["fail_count"]), row["device_code"], row["station_no"])
    )
    failure_reason_by_device = [
        {
            "device_code": code,
            "device_name": device_names.get(code, code),
            "reason": reason,
            "count": count,
        }
        for (code, reason), count in failure_reason_by_device_counts.items()
    ]
    failure_reason_by_device.sort(
        key=lambda row: (row["device_code"], -int(row["count"]), row["reason"])
    )
    failure_reason_by_station = [
        {
            "device_code": code,
            "device_name": device_names.get(code, code),
            "station_no": station_index,
            "station_label": _station_label(code, station_index, device_names),
            "reason": reason,
            "count": count,
        }
        for (code, station_index, reason), count in failure_reason_by_station_counts.items()
    ]
    failure_reason_by_station.sort(
        key=lambda row: (
            row["device_code"],
            row["station_no"],
            -int(row["count"]),
            row["reason"],
        )
    )
    station_production_rows = []
    for key, metrics in _group_metrics(
        range_records,
        lambda row: (
            str(row.get("device_code") or ""),
            int(row.get("station_no") or 0),
            str(row.get("component_code") or ""),
        ),
    ).items():
        code, station_index, component_code = key
        station_production_rows.append(
            {
                "device_code": code,
                "device_name": device_names.get(code, code),
                "station_no": station_index,
                "station_label": _station_label(code, station_index, device_names),
                "component_code": component_code,
                **metrics,
            }
        )
    station_production_rows.sort(
        key=lambda row: (
            -int(row["production"]),
            row["device_code"],
            row["station_no"],
            row["component_code"],
        )
    )

    return {
        "line_name": "当前产线",
        "filters": {
            "process_code": process_code or "",
            "component_code": component_code or "",
            "step_no": step_no or "",
            "device_code": device_code or "",
            "unit": unit,
            **({"station_no": station_no} if station_no is not None else {}),
        },
        "windows": {
            "monthly": {"start_year": monthly_start_year, "end_year": monthly_end_year},
            "range": {
                "start": range_start.strftime("%Y-%m-%dT%H:%M"),
                "end": range_end.strftime("%Y-%m-%dT%H:%M"),
            },
            "daily": {"start": range_start.date().isoformat(), "end": range_end.date().isoformat()},
            "hourly": {
                "date": _coerce_date(hourly_date).isoformat()
                if hourly_date is not None
                else range_end.date().isoformat()
            },
        },
        "target_yield": TARGET_YIELD,
        "kpis": kpis,
        "range_metrics": _metrics(range_records),
        "monthly": _series(monthly_records, lambda ts: ts.strftime("%Y-%m")),
        "daily": _series(range_records, lambda ts: ts.strftime("%m-%d")),
        "trend_granularity": trend_granularity,
        "hourly": hourly_records,
        "devices": detail_rows,
        "stations": station_rows,
        "products": product_rows,
        "failures": [
            {"reason": reason, "count": count}
            for reason, count in sorted(failure_counts.items(), key=lambda item: (-item[1], item[0]))
        ],
        "failure_records": failure_records,
        "failure_by_device": failure_by_device,
        "failure_by_station": failure_by_station,
        "failure_reason_by_device": failure_reason_by_device,
        "failure_reason_by_station": failure_reason_by_station,
        "production_rows": production_rows,
        "station_production_rows": station_production_rows,
    }
