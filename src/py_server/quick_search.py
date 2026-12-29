"""安全的快速搜索表达式解析：支持模糊搜索与简单布尔表达式。"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Callable, Iterable, Sequence


DisplayFormatter = Callable[[Any], str | Sequence[str] | None]


@dataclass(frozen=True)
class SearchField:
    """一个可搜索字段及其界面显示/别名配置。

    ``key`` 是结果行中的原始字段名。``aliases`` 是界面字段名；表达式使用
    这些别名时按界面语义解析，使用原始 ``key`` 时按数据库语义解析。
    """

    key: str
    aliases: tuple[str, ...] = ()
    display: DisplayFormatter | None = None
    ordinal: bool = False


@dataclass(frozen=True)
class _Condition:
    field: SearchField
    ui_alias: bool
    operator: str
    value: str


@dataclass(frozen=True)
class _And:
    parts: tuple["_Node", ...]


@dataclass(frozen=True)
class _Or:
    parts: tuple["_Node", ...]


_Node = _Condition | _And | _Or
_EXPR_MARKERS = ("=", "&&", "||")
_OPERATOR_RE = re.compile(r"!=|==|=")


def _prepare_fields(fields: Iterable[str | SearchField]) -> tuple[tuple[SearchField, ...], dict[str, tuple[SearchField, bool]]]:
    specs: list[SearchField] = []
    aliases: dict[str, tuple[SearchField, bool]] = {}
    for item in fields:
        spec = item if isinstance(item, SearchField) else SearchField(key=str(item))
        specs.append(spec)
        # 原始键按数据库语义解析；界面别名按界面语义解析。
        aliases[spec.key] = (spec, False)
        for alias in spec.aliases:
            aliases[str(alias)] = (spec, True)
    return tuple(specs), aliases


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


def _array_items(value: Any) -> list[str] | None:
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_stringify(item) for item in value if _stringify(item) != ""]
    return None


def _value_variants(field: SearchField, value: Any) -> list[str]:
    """返回原始值与界面显示值的去重文本列表。"""
    variants: list[str] = []

    items = _array_items(value)
    if items is not None:
        variants.extend(items)
        if items:
            variants.extend((
                ", ".join(items),
                ",".join(items),
                "、".join(items),
            ))
    else:
        variants.append(_stringify(value))

    if field.display is not None:
        displayed = field.display(value)
        if isinstance(displayed, str):
            variants.append(displayed)
        elif displayed is not None:
            variants.extend(_stringify(item) for item in displayed)

    result: list[str] = []
    seen: set[str] = set()
    for item in variants:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def _fuzzy_normalize(value: str) -> str:
    compact = "".join(str(value or "").split()).casefold()
    return compact.replace("、", ",").replace("，", ",")


def _strip_quotes(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        return text[1:-1]
    return text


def _validate_parentheses(text: str) -> None:
    depth = 0
    quote: str | None = None
    for ch in text:
        if quote is not None:
            if ch == quote:
                quote = None
            continue
        if ch in {"'", '"'}:
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                raise ValueError(f"搜索表达式括号不匹配：{text}")
    if quote is not None or depth != 0:
        raise ValueError(f"搜索表达式括号不匹配：{text}")


def _split_expr(text: str, sep: str) -> list[str]:
    """按分隔符切分表达式，忽略括号和引号内的分隔符。"""
    parts: list[str] = []
    depth = 0
    quote: str | None = None
    current: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if quote is not None:
            current.append(ch)
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in {"'", '"'}:
            quote = ch
            current.append(ch)
            i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if depth == 0 and text.startswith(sep, i):
            parts.append("".join(current).strip())
            current = []
            i += len(sep)
            continue
        current.append(ch)
        i += 1
    parts.append("".join(current).strip())
    return parts


def _strip_outer_parentheses(text: str) -> str:
    expr = text.strip()
    while expr.startswith("(") and expr.endswith(")"):
        depth = 0
        quote: str | None = None
        wraps_all = True
        for index, ch in enumerate(expr):
            if quote is not None:
                if ch == quote:
                    quote = None
                continue
            if ch in {"'", '"'}:
                quote = ch
                continue
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and index != len(expr) - 1:
                    wraps_all = False
                    break
        if not wraps_all or depth != 0:
            break
        expr = expr[1:-1].strip()
    return expr


def _compile_condition(
    condition: str,
    aliases: dict[str, tuple[SearchField, bool]],
) -> _Condition:
    match = _OPERATOR_RE.search(condition)
    if match is None:
        raise ValueError(f"搜索表达式不合法：{condition}")
    field_name = condition[:match.start()].strip()
    value = condition[match.end():].strip()
    if not field_name:
        raise ValueError(f"搜索表达式不合法：{condition}")
    if value.startswith("="):
        raise ValueError(f"搜索表达式不合法：{condition}")
    if any(ch in field_name for ch in "()&|!="):
        raise ValueError(f"搜索表达式不合法：{condition}")
    resolved = aliases.get(field_name)
    if resolved is None:
        raise ValueError(f"不支持的搜索字段：{field_name}")
    spec, ui_alias = resolved
    return _Condition(
        field=spec,
        ui_alias=ui_alias,
        operator="!=" if match.group(0) == "!=" else "=",
        value=_strip_quotes(value),
    )


def _compile_expr(
    text: str,
    aliases: dict[str, tuple[SearchField, bool]],
) -> _Node:
    expr = _strip_outer_parentheses(text)
    if not expr:
        raise ValueError(f"搜索表达式不合法：{text}")
    or_parts = _split_expr(expr, "||")
    if len(or_parts) > 1:
        if any(not part for part in or_parts):
            raise ValueError(f"搜索表达式不合法：{text}")
        return _Or(tuple(_compile_expr(part, aliases) for part in or_parts))
    and_parts = _split_expr(expr, "&&")
    if len(and_parts) > 1:
        if any(not part for part in and_parts):
            raise ValueError(f"搜索表达式不合法：{text}")
        return _And(tuple(_compile_expr(part, aliases) for part in and_parts))
    return _compile_condition(expr, aliases)


def _parse_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            number = float(text)
        except ValueError:
            return None
        if not number.is_integer():
            return None
        return int(number)


def _matches_condition(condition: _Condition, row: dict) -> bool:
    actual = row.get(condition.field.key)
    if condition.field.ordinal:
        actual_number = _parse_int(actual)
        expected_number = _parse_int(condition.value)
        matched = False
        if actual_number is not None and expected_number is not None:
            target = expected_number - 1 if condition.ui_alias else expected_number
            matched = actual_number == target
    else:
        expected = _fuzzy_normalize(condition.value)
        matched = any(
            _fuzzy_normalize(variant) == expected
            for variant in _value_variants(condition.field, actual)
        )
    return not matched if condition.operator == "!=" else matched


def _eval_expr(node: _Node, row: dict) -> bool:
    if isinstance(node, _Condition):
        return _matches_condition(node, row)
    if isinstance(node, _And):
        return all(_eval_expr(part, row) for part in node.parts)
    return any(_eval_expr(part, row) for part in node.parts)


def _matches_compiled(node: _Node, row: dict) -> bool:
    return _eval_expr(node, row)


def _matches_fuzzy(specs: tuple[SearchField, ...], row: dict, query: str) -> bool:
    needle = _fuzzy_normalize(query)
    if not needle:
        return True
    for spec in specs:
        for variant in _value_variants(spec, row.get(spec.key)):
            if needle in _fuzzy_normalize(variant):
                return True
    return False


def _is_expression(query: str) -> bool:
    return any(marker in query for marker in _EXPR_MARKERS)


def _compile_query(
    text: str | None,
    aliases: dict[str, tuple[SearchField, bool]],
) -> _Node | None:
    raw = str(text or "").strip()
    if not raw or not _is_expression(raw):
        return None
    _validate_parentheses(raw)
    return _compile_expr(raw, aliases)


def matches(text: str | None, row: dict, fields: Iterable[str | SearchField]) -> bool:
    """表达式按逻辑匹配；普通输入按跨字段模糊匹配。"""
    specs, aliases = _prepare_fields(fields)
    raw = str(text or "").strip()
    if not raw:
        return True
    if _is_expression(raw):
        _validate_parentheses(raw)
        return _matches_compiled(_compile_expr(raw, aliases), row)
    return _matches_fuzzy(specs, row, raw)


def filter_rows(
    rows: list[dict],
    text: str | None,
    fields: Iterable[str | SearchField],
) -> list[dict]:
    """按快速搜索条件过滤行；无匹配行时也会先校验表达式。"""
    specs, aliases = _prepare_fields(fields)
    compiled = _compile_query(text, aliases)
    raw = str(text or "").strip()
    if not raw:
        return list(rows)
    if compiled is not None:
        return [row for row in rows if _matches_compiled(compiled, row)]
    return [row for row in rows if _matches_fuzzy(specs, row, raw)]
