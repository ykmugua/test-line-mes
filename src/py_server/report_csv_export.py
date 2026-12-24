"""按可配置 CSV 模板导出单条测试记录及其明细。"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from . import config, constants


TOKEN_RE = re.compile(r"<([^<>]+)>")
EXPRESSION_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*([+\-*/])\s*([A-Za-z_][A-Za-z0-9_]*)\s*$")
DETAIL_FIELDS = frozenset(constants.TEST_RECORD_DETAIL_COLUMNS)
EMPTY_VALUES = {None, ""}
TRUE_VALUES = {"true", "1", "yes", "on", "pass", "y"}
FALSE_VALUES = {"false", "0", "no", "off", "fail", "n"}
TIME_ANCHOR_DATE = date(2000, 1, 1)


def list_templates(directory: Path | None = None) -> list[Path]:
    """返回目录下按文件名排序的 CSV 模板。"""
    root = directory or config.test_report_csv_template_dir()
    if not root.exists():
        return []
    return sorted(
        (path for path in root.glob("*.csv") if path.is_file()),
        key=lambda path: path.name.casefold(),
    )


def _text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "、".join(str(item) for item in value if str(item).strip())
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value).strip()


def _is_empty(value: Any) -> bool:
    return value is None or _text(value) in {"", constants.MISSING_VALUE}


def _format_number(value: float) -> str:
    return f"{value:.15g}"


def _parse_datetime(value: Any) -> datetime | None:
    text = _text(value)
    if not text:
        return None
    if re.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}", text) is None:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        pass
    for fmt in (
        "%Y/%m/%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M",
        "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
        "%Y/%m/%d", "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _parse_time(value: Any) -> datetime | None:
    """把纯时间解析为固定日期上的 datetime，便于计算时长。"""
    text = _text(value)
    if not text or ":" not in text:
        return None
    try:
        parsed = time.fromisoformat(text.replace("Z", "+00:00"))
        return datetime.combine(TIME_ANCHOR_DATE, parsed)
    except ValueError:
        pass
    for fmt in ("%H:%M:%S.%f", "%H:%M:%S", "%H:%M"):
        try:
            return datetime.combine(TIME_ANCHOR_DATE, datetime.strptime(text, fmt).time())
        except ValueError:
            continue
    return None


def _parse_temporal(value: Any) -> tuple[datetime, str] | None:
    """解析完整日期时间或纯时间，并返回类型标记。"""
    parsed_datetime = _parse_datetime(value)
    if parsed_datetime is not None:
        return parsed_datetime, "datetime"
    parsed_time = _parse_time(value)
    if parsed_time is not None:
        return parsed_time, "time"
    return None


def _parse_duration(value: Any) -> timedelta | None:
    """解析时长，支持 HH:MM:SS、1d2h30m、毫秒和纯秒数。"""
    text = _text(value).replace(" ", "")
    if not text:
        return None
    sign = -1 if text.startswith("-") else 1
    body = text[1:] if text[:1] in "+-" else text
    clock = re.fullmatch(r"(\d+):([0-5]\d):([0-5]\d(?:\.\d{1,6})?)", body)
    if clock:
        hours, minutes, seconds_text = clock.groups()
        seconds_text = seconds_text if "." in seconds_text else f"{seconds_text}.0"
        whole_seconds, fraction = seconds_text.split(".", 1)
        microseconds = int((fraction + "000000")[:6])
        return sign * timedelta(
            hours=int(hours),
            minutes=int(minutes),
            seconds=int(whole_seconds),
            microseconds=microseconds,
        )
    if re.fullmatch(r"\d+(?:\.\d+)?", body):
        return sign * timedelta(seconds=float(body))
    units = {"d": "days", "h": "hours", "m": "minutes", "s": "seconds", "ms": "milliseconds"}
    position = 0
    values = {"days": 0.0, "hours": 0.0, "minutes": 0.0, "seconds": 0.0, "milliseconds": 0.0}
    for match in re.finditer(r"(\d+(?:\.\d+)?)(ms|d|h|m|s)", body.lower()):
        if match.start() != position:
            return None
        values[units[match.group(2)]] += float(match.group(1))
        position = match.end()
    if position != len(body) or position == 0:
        return None
    return sign * timedelta(**values)


def _format_fraction(microsecond: int) -> str:
    """按原始精度输出毫秒或微秒。"""
    if microsecond == 0:
        return ""
    if microsecond % 1000 == 0:
        return f".{microsecond // 1000:03d}"
    return f".{microsecond:06d}"


def _format_temporal(value: datetime, kind: str) -> str:
    """输出完整时间或纯时间，保留非零小数秒。"""
    clock = f"{value.hour:02d}:{value.minute:02d}:{value.second:02d}{_format_fraction(value.microsecond)}"
    if kind == "time":
        return clock
    return f"{value.year:04d}-{value.month:02d}-{value.day:02d} {clock}"


def _format_duration(value: timedelta) -> str:
    """把时长格式化为可跨 24 小时的总小时格式。"""
    negative = value < timedelta(0)
    value = abs(value)
    total_seconds = value.days * 86400 + value.seconds
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    sign = "-" if negative else ""
    return f"{sign}{hours:02d}:{minutes:02d}:{seconds:02d}{_format_fraction(value.microseconds)}"


def _shift_temporal(value: Any, operation: str) -> str | None:
    """按 +1h、-30m 等偏移移动完整时间或纯时间。"""
    parsed = _parse_temporal(value)
    operation = operation.strip()
    duration = _parse_duration(operation)
    if parsed is None or duration is None or operation[:1] not in {"+", "-"}:
        return None
    shifted, kind = parsed
    try:
        return _format_temporal(shifted + duration, kind)
    except OverflowError:
        return None


def _format_datetime(value: Any, output_format: str) -> str | None:
    parsed = _parse_datetime(value)
    if parsed is None:
        return None
    tokens = {
        "YYYY": f"{parsed.year:04d}",
        "MM": f"{parsed.month:02d}",
        "DD": f"{parsed.day:02d}",
        "HH": f"{parsed.hour:02d}",
        "mm": f"{parsed.minute:02d}",
        "ss": f"{parsed.second:02d}",
    }
    result = output_format
    for token, replacement in tokens.items():
        result = result.replace(token, replacement)
    return result


def _apply_transform(value: Any, transform: str, default: str) -> str:
    if not transform:
        return _text(value) if not _is_empty(value) else default
    if transform.startswith("bool:"):
        mapping = transform[5:]
        true_text, _, false_text = mapping.partition("/")
        normalized = _text(value).casefold()
        if normalized in TRUE_VALUES:
            return true_text or "true"
        if normalized in FALSE_VALUES:
            return false_text or "false"
        return default
    if transform.startswith("date:"):
        formatted = _format_datetime(value, transform[5:])
        return formatted if formatted is not None else default
    if transform.startswith("datetime:"):
        shifted = _shift_temporal(value, transform[9:])
        return shifted if shifted is not None else default
    if transform.startswith("math:"):
        operation = transform[5:].strip()
        if not operation:
            return default
        try:
            number = float(_text(value))
            operand = float(operation[1:])
            operators = {
                "+": lambda a, b: a + b,
                "-": lambda a, b: a - b,
                "*": lambda a, b: a * b,
                "/": lambda a, b: a / b,
            }
            return _format_number(operators[operation[0]](number, operand))
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            return default
    return default


def _resolve_temporal_expression(
    left_value: Any,
    operator: str,
    right_value: Any,
) -> str | None:
    """解析时间差与时间平移；非时间表达式返回 None 交给数值解析。"""
    left = _parse_temporal(left_value)
    if left is None:
        return None
    left_datetime, left_kind = left
    right = _parse_temporal(right_value)
    if right is not None:
        right_datetime, right_kind = right
        if left_kind == right_kind:
            if operator == "-":
                return _format_duration(left_datetime - right_datetime)
            if operator == "+" and left_kind == "time":
                shifted = left_datetime + (right_datetime - datetime.combine(TIME_ANCHOR_DATE, time()))
                return _format_temporal(shifted, left_kind)
            return constants.MISSING_VALUE
        if left_kind == "datetime" and right_kind == "time" and operator in {"+", "-"}:
            duration = right_datetime - datetime.combine(TIME_ANCHOR_DATE, time())
            shifted = left_datetime + duration if operator == "+" else left_datetime - duration
            return _format_temporal(shifted, left_kind)
        return constants.MISSING_VALUE
    duration = _parse_duration(right_value)
    if duration is not None and operator in {"+", "-"}:
        shifted = left_datetime + duration if operator == "+" else left_datetime - duration
        return _format_temporal(shifted, left_kind)
    return constants.MISSING_VALUE


def _resolve_expression(content: str, context: dict[str, Any]) -> str | None:
    match = EXPRESSION_RE.match(content)
    if match is None:
        return None
    left_name, operator, right_name = match.groups()
    if _is_empty(context.get(left_name)) or _is_empty(context.get(right_name)):
        return constants.MISSING_VALUE
    temporal = _resolve_temporal_expression(
        context.get(left_name),
        operator,
        context.get(right_name),
    )
    if temporal is not None:
        return temporal
    try:
        left = float(_text(context.get(left_name)))
        right = float(_text(context.get(right_name)))
        operators = {
            "+": lambda a, b: a + b,
            "-": lambda a, b: a - b,
            "*": lambda a, b: a * b,
            "/": lambda a, b: a / b,
        }
        return _format_number(operators[operator](left, right))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return constants.MISSING_VALUE


DISPLAY_ORDINAL_FIELDS = frozenset({"station_no", "fixture_unit_no"})


def _display_field_value(field_name: str, value: Any) -> Any:
    """CSV 模板中的人读序号字段按 1 基展示；协议内部值保持 0 基。"""
    if field_name not in DISPLAY_ORDINAL_FIELDS or _is_empty(value):
        return value
    try:
        number = int(value)
    except (TypeError, ValueError):
        return value
    return number + 1 if number >= 0 else value


def _resolve_token(content: str, context: dict[str, Any]) -> str:
    parts = content.split("|")
    field_name = parts[0].strip()
    expression = _resolve_expression(content, context)
    if expression is not None:
        return expression
    default = parts[1] if len(parts) > 1 else constants.MISSING_VALUE
    transform = parts[2].strip() if len(parts) > 2 else ""
    return _apply_transform(_display_field_value(field_name, context.get(field_name)), transform, default)


def render_value(template: str, context: dict[str, Any]) -> str:
    """替换模板单元格中的占位符；普通文字原样保留。"""
    return TOKEN_RE.sub(lambda match: _resolve_token(match.group(1), context), template)


def _contains_detail_placeholder(row: list[str]) -> bool:
    for cell in row:
        for match in TOKEN_RE.finditer(cell):
            content = match.group(1).split("|", 1)[0].strip()
            expression = EXPRESSION_RE.match(content)
            names = expression.groups()[::2] if expression else (content,)
            if any(name in DETAIL_FIELDS for name in names):
                return True
    return False


def _detect_delimiter(lines: list[str]) -> str:
    meaningful = [line for line in lines if line.strip()]
    if not meaningful:
        return ","
    sample = "\n".join(meaningful[:5])
    return "\t" if sample.count("\t") > sample.count(",") else ","


def render_csv(
    report: dict[str, Any],
    details: list[dict[str, Any]],
    template_path: str | Path,
) -> str:
    """按模板生成单条测试记录 CSV 文本。"""
    path = Path(template_path)
    raw = path.read_text(encoding="utf-8-sig")
    delimiter = _detect_delimiter(raw.splitlines())
    rows = list(csv.reader(io.StringIO(raw), delimiter=delimiter))
    output_rows: list[list[str]] = []
    for row in rows:
        if not any(str(cell).strip() for cell in row):
            output_rows.append([])
            continue
        if _contains_detail_placeholder(row):
            for detail in details:
                context = {**report, **detail}
                output_rows.append([render_value(cell, context) for cell in row])
        else:
            output_rows.append([render_value(cell, report) for cell in row])
    out = io.StringIO(newline="")
    writer = csv.writer(out, delimiter=",", lineterminator="\r\n")
    writer.writerows(output_rows)
    return out.getvalue()


def csv_download_name(report: dict[str, Any]) -> str:
    """使用产品条码作为测试报告下载文件名。"""
    barcode = re.sub(r'[<>:"/\\|?*]+', "_", _text(report.get("barcode"))) or "report"
    return f"{barcode}.csv"
