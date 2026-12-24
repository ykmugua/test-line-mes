"""治具测试单元启停与使用次数仓储。"""

from __future__ import annotations

from sqlalchemy import select

from .. import db, engine as eg
from .base import Conn, with_conn, with_read_conn


states = eg.fixture_testunit_states
fixtures = eg.fixtures


def _dict(row) -> dict:
    if row is None:
        return {}
    return dict(row)


def _fixture(active: Conn, fixture_code: str) -> dict | None:
    row = active.execute(
        select(
            fixtures.c.id,
            fixtures.c.fixture_code,
            fixtures.c.fixture_name,
            fixtures.c.fixture_model,
            fixtures.c.unit_count,
            fixtures.c.enabled,
        ).where(
            fixtures.c.fixture_code == fixture_code,
            fixtures.c.deleted == 0,
        )
    ).fetchone()
    return _dict(row) or None


def _non_negative_int(raw: int | str, message: str) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(message) from exc
    if value < 0:
        raise ValueError(message)
    return value


def _positive_int(raw: int | str, message: str) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(message) from exc
    if value <= 0:
        raise ValueError(message)
    return value


def _state_values(active: Conn, fixture_pk: int, fixture_unit_no: int) -> dict:
    row = active.execute(
        select(
            states.c.enabled,
            states.c.usage_count,
            states.c.max_usage_count,
        ).where(
            states.c.fixture_id == int(fixture_pk),
            states.c.fixture_unit_no == int(fixture_unit_no),
        )
    ).fetchone()
    if row is None:
        return {"enabled": True, "usage_count": 0, "max_usage_count": None}
    return {
        "enabled": bool(row[0]),
        "usage_count": int(row[1] or 0),
        "max_usage_count": int(row[2]) if row[2] is not None else None,
    }


def _limit_reached(usage_count: int, max_usage_count: int | None) -> bool:
    return max_usage_count is not None and usage_count >= max_usage_count


def testunit_state_map(conn: Conn, fixture_ids: list[int]) -> dict[int, dict[int, dict]]:
    """批量读取治具测试单元启停、使用次数和上限。"""
    ids = sorted({int(fixture_id) for fixture_id in fixture_ids if fixture_id is not None})
    if not ids:
        return {}
    rows = conn.execute(
        select(
            states.c.fixture_id,
            states.c.fixture_unit_no,
            states.c.enabled,
            states.c.usage_count,
            states.c.max_usage_count,
        )
        .where(states.c.fixture_id.in_(ids))
    ).fetchall()
    result: dict[int, dict[int, dict]] = {}
    for row in rows:
        max_usage = int(row[4]) if row[4] is not None else None
        usage_count = int(row[3] or 0)
        result.setdefault(int(row[0]), {})[int(row[1])] = {
            "enabled": bool(row[2]),
            "usage_count": usage_count,
            "max_usage_count": max_usage,
            "usage_limit_reached": _limit_reached(usage_count, max_usage),
        }
    return result


def testunit_enabled_map(conn: Conn, fixture_ids: list[int]) -> dict[int, dict[int, bool]]:
    """批量读取治具测试单元启用状态。"""
    return {
        fixture_id: {
            unit_no: values["enabled"]
            for unit_no, values in unit_states.items()
        }
        for fixture_id, unit_states in testunit_state_map(conn, fixture_ids).items()
    }


def sync_fixture_testunits(
    conn: Conn,
    fixture_pk: int,
    unit_count: int,
    *,
    updated_at: str | None = None,
) -> bool:
    """按治具测试单元数补齐 0..N-1 状态，并删除超出当前单元数的旧记录。"""
    count = _positive_int(unit_count, "治具测试单元数必须是大于 0 的整数")
    fixture_id = int(fixture_pk)
    deleted = conn.execute(
        states.delete().where(
            states.c.fixture_id == fixture_id,
            states.c.fixture_unit_no >= count,
        )
    ).rowcount or 0
    existing = {
        int(row[0])
        for row in conn.execute(
            select(states.c.fixture_unit_no).where(states.c.fixture_id == fixture_id)
        ).fetchall()
    }
    now = updated_at or db.utc_now_iso()
    inserted = 0
    for unit_no in range(0, count):
        if unit_no in existing:
            continue
        conn.execute(states.insert().values(
            fixture_id=fixture_id,
            fixture_unit_no=unit_no,
            enabled=1,
            updated_at=now,
        ))
        inserted += 1
    return bool(deleted or inserted)


def sync_all_fixture_testunits(conn: Conn) -> bool:
    """为全部未删除治具补齐当前测试单元状态，并清理越界单元记录。"""
    rows = conn.execute(
        select(fixtures.c.id, fixtures.c.unit_count)
        .where(fixtures.c.deleted == 0)
    ).fetchall()
    now = db.utc_now_iso()
    changed = False
    for row in rows:
        unit_count = max(1, int(row[1] or 1))
        if sync_fixture_testunits(conn, int(row[0]), unit_count, updated_at=now):
            changed = True
    return changed


def increment_usage(
    conn: Conn,
    fixture_pk: int,
    fixture_unit_no: int | str,
    *,
    delta: int = 1,
) -> None:
    """给治具测试单元使用次数增加指定次数；无状态行时自动补建。"""
    increment = _positive_int(delta, "使用次数增量必须是正整数")
    fixture_id = int(fixture_pk)
    unit_no = _non_negative_int(fixture_unit_no, "治具测试单元号必须是非负整数")
    now = db.utc_now_iso()
    row = conn.execute(
        select(states.c.id).where(
            states.c.fixture_id == fixture_id,
            states.c.fixture_unit_no == unit_no,
        )
    ).fetchone()
    if row is None:
        conn.execute(states.insert().values(
            fixture_id=fixture_id,
            fixture_unit_no=unit_no,
            enabled=1,
            usage_count=increment,
            max_usage_count=None,
            updated_at=now,
        ))
        return
    conn.execute(
        states.update()
        .where(states.c.id == int(row[0]))
        .values(
            usage_count=states.c.usage_count + increment,
            updated_at=now,
        )
    )


def is_testunit_enabled(conn: Conn, fixture_pk: int, fixture_unit_no: int | str) -> bool:
    """读取指定治具测试单元的启用状态；缺失记录按启用兜底。"""
    unit_no = _non_negative_int(fixture_unit_no, "治具测试单元号必须是非负整数")
    return bool(_state_values(conn, int(fixture_pk), unit_no)["enabled"])


def get_fixture_testunit_state(
    fixture_code: str,
    fixture_unit_no: int | str,
    *,
    conn: Conn | None = None,
) -> dict | None:
    """读取治具测试单元状态、使用次数及上限。"""
    def _read(active: Conn) -> dict | None:
        fixture = _fixture(active, fixture_code)
        if fixture is None:
            return None
        unit_no = _non_negative_int(fixture_unit_no, "治具测试单元号必须是非负整数")
        count = max(1, int(fixture.get("unit_count") or 1))
        if unit_no >= count:
            return None
        values = _state_values(active, int(fixture["id"]), unit_no)
        fixture_enabled = bool(fixture.get("enabled"))
        testunit_enabled = bool(values["enabled"])
        usage_count = int(values["usage_count"])
        max_usage_count = values["max_usage_count"]
        limit_reached = _limit_reached(usage_count, max_usage_count)
        manual_enabled = fixture_enabled and testunit_enabled
        return {
            "fixture_code": str(fixture.get("fixture_code") or fixture_code),
            "fixture_unit_no": unit_no,
            "unit_count": count,
            "testunit_enabled": testunit_enabled,
            "fixture_enabled": fixture_enabled,
            "usage_count": usage_count,
            "max_usage_count": max_usage_count,
            "usage_limit_reached": limit_reached,
            "enabled": manual_enabled,
            "available": manual_enabled and not limit_reached,
        }

    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        return _read(own)


def set_fixture_testunit_enabled(
    fixture_code: str,
    fixture_unit_no: int | str,
    enabled: bool,
    *,
    conn: Conn | None = None,
) -> dict | None:
    """设置治具测试单元启用/停用状态；治具或单元不存在时返回 None。"""
    def _write(active: Conn) -> dict | None:
        fixture = _fixture(active, fixture_code)
        if fixture is None:
            return None
        unit_no = _non_negative_int(fixture_unit_no, "治具测试单元号必须是非负整数")
        count = max(1, int(fixture.get("unit_count") or 1))
        if unit_no >= count:
            return None
        now = db.utc_now_iso()
        row = active.execute(
            select(states.c.id).where(
                states.c.fixture_id == int(fixture["id"]),
                states.c.fixture_unit_no == unit_no,
            )
        ).fetchone()
        if row is None:
            active.execute(states.insert().values(
                fixture_id=int(fixture["id"]),
                fixture_unit_no=unit_no,
                enabled=1 if enabled else 0,
                updated_at=now,
            ))
        else:
            active.execute(states.update().where(states.c.id == int(row[0])).values(
                enabled=1 if enabled else 0,
                updated_at=now,
            ))
        return get_fixture_testunit_state(fixture_code, unit_no, conn=active)

    if conn is not None:
        return _write(conn)
    with with_conn() as own:
        return _write(own)


def set_fixture_testunit_usage_limit(
    fixture_code: str,
    fixture_unit_no: int | str,
    max_usage_count: int | None,
    *,
    conn: Conn | None = None,
) -> dict | None:
    """设置单个治具测试单元的使用次数上限；None 表示不限次数。"""
    limit = (
        None
        if max_usage_count is None
        else _positive_int(max_usage_count, "使用次数上限必须是大于 0 的整数")
    )

    def _write(active: Conn) -> dict | None:
        fixture = _fixture(active, fixture_code)
        if fixture is None:
            return None
        unit_no = _non_negative_int(fixture_unit_no, "治具测试单元号必须是非负整数")
        count = max(1, int(fixture.get("unit_count") or 1))
        if unit_no >= count:
            return None
        now = db.utc_now_iso()
        row = active.execute(
            select(states.c.id).where(
                states.c.fixture_id == int(fixture["id"]),
                states.c.fixture_unit_no == unit_no,
            )
        ).fetchone()
        if row is None:
            active.execute(states.insert().values(
                fixture_id=int(fixture["id"]),
                fixture_unit_no=unit_no,
                enabled=1,
                usage_count=0,
                max_usage_count=limit,
                updated_at=now,
            ))
        else:
            active.execute(states.update().where(states.c.id == int(row[0])).values(
                max_usage_count=limit,
                updated_at=now,
            ))
        return get_fixture_testunit_state(fixture_code, unit_no, conn=active)

    if conn is not None:
        return _write(conn)
    with with_conn() as own:
        return _write(own)


def reset_fixture_testunit_usage(
    fixture_code: str,
    fixture_unit_no: int | str,
    *,
    conn: Conn | None = None,
) -> dict | None:
    """将单个治具测试单元使用次数重置为 0，保留启用状态和次数上限。"""
    def _write(active: Conn) -> dict | None:
        fixture = _fixture(active, fixture_code)
        if fixture is None:
            return None
        unit_no = _non_negative_int(fixture_unit_no, "治具测试单元号必须是非负整数")
        count = max(1, int(fixture.get("unit_count") or 1))
        if unit_no >= count:
            return None
        now = db.utc_now_iso()
        row = active.execute(
            select(states.c.id).where(
                states.c.fixture_id == int(fixture["id"]),
                states.c.fixture_unit_no == unit_no,
            )
        ).fetchone()
        if row is None:
            active.execute(states.insert().values(
                fixture_id=int(fixture["id"]),
                fixture_unit_no=unit_no,
                enabled=1,
                usage_count=0,
                max_usage_count=None,
                updated_at=now,
            ))
        else:
            active.execute(states.update().where(states.c.id == int(row[0])).values(
                usage_count=0,
                updated_at=now,
            ))
        return get_fixture_testunit_state(fixture_code, unit_no, conn=active)

    if conn is not None:
        return _write(conn)
    with with_conn() as own:
        return _write(own)
