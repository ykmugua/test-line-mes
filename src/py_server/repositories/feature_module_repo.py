"""功能模块覆盖配置与审计日志仓储。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select

from .. import engine as eg
from .base import Conn, rows_to_dicts, with_conn, with_read_conn


def _dict(row) -> dict[str, Any]:
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)


def list_settings(conn: Conn | None = None) -> list[dict]:
    """读取全部模块覆盖配置。"""

    def _query(active: Conn) -> list[dict]:
        rows = active.execute(
            select(eg.feature_module_settings).order_by(
                eg.feature_module_settings.c.module_key,
                eg.feature_module_settings.c.scope_type,
                eg.feature_module_settings.c.scope_id,
            )
        ).fetchall()
        return rows_to_dicts(rows)

    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def get_setting(
    conn: Conn,
    module_key: str,
    scope_type: str,
    scope_id: str,
) -> dict | None:
    """读取单条覆盖配置；不存在返回 None。"""

    row = conn.execute(
        select(eg.feature_module_settings).where(
            eg.feature_module_settings.c.module_key == module_key,
            eg.feature_module_settings.c.scope_type == scope_type,
            eg.feature_module_settings.c.scope_id == scope_id,
        )
    ).fetchone()
    return _dict(row) or None


def upsert_setting(
    conn: Conn,
    *,
    module_key: str,
    scope_type: str,
    scope_id: str,
    enabled: bool,
    updated_by: str,
    updated_at: str,
) -> dict:
    """写入或覆盖单条配置，返回写入后的配置行。"""

    existing = get_setting(conn, module_key, scope_type, scope_id)
    values = {
        "enabled": 1 if enabled else 0,
        "updated_at": updated_at,
        "updated_by": updated_by,
    }
    if existing is None:
        conn.execute(
            eg.feature_module_settings.insert().values(
                module_key=module_key,
                scope_type=scope_type,
                scope_id=scope_id,
                **values,
            )
        )
    else:
        conn.execute(
            eg.feature_module_settings.update()
            .where(eg.feature_module_settings.c.id == int(existing["id"]))
            .values(**values)
        )
    return get_setting(conn, module_key, scope_type, scope_id) or {
        "module_key": module_key,
        "scope_type": scope_type,
        "scope_id": scope_id,
        **values,
    }


def delete_setting(
    conn: Conn,
    module_key: str,
    scope_type: str,
    scope_id: str,
) -> dict | None:
    """删除单条覆盖配置，返回删除前的配置行。"""

    existing = get_setting(conn, module_key, scope_type, scope_id)
    if existing is None:
        return None
    conn.execute(
        delete(eg.feature_module_settings).where(
            eg.feature_module_settings.c.id == int(existing["id"])
        )
    )
    return existing


def insert_audit_log(
    conn: Conn,
    *,
    module_key: str,
    scope_type: str,
    scope_id: str,
    old_value: bool | None,
    new_value: bool | None,
    changed_by: str,
    changed_at: str,
) -> int:
    """写入配置修改审计日志。"""

    conn.execute(
        eg.feature_module_audit_logs.insert().values(
            module_key=module_key,
            scope_type=scope_type,
            scope_id=scope_id,
            old_value=None if old_value is None else int(bool(old_value)),
            new_value=None if new_value is None else int(bool(new_value)),
            changed_by=changed_by,
            changed_at=changed_at,
        )
    )
    pk = conn.inserted_primary_key
    if pk and pk[0] is not None:
        return int(pk[0])
    if conn.lastrowid is not None:
        return int(conn.lastrowid)
    row = conn.execute(
        select(eg.feature_module_audit_logs.c.id)
        .where(eg.feature_module_audit_logs.c.module_key == module_key)
        .order_by(eg.feature_module_audit_logs.c.id.desc())
        .limit(1)
    ).fetchone()
    return int(row[0]) if row is not None else 0


def list_audit_logs(
    conn: Conn | None = None,
    *,
    module_key: str | None = None,
    scope_type: str | None = None,
    scope_id: str | None = None,
    limit: int = 100,
) -> list[dict]:
    """按新到旧返回配置审计日志。"""

    def _query(active: Conn) -> list[dict]:
        stmt = select(eg.feature_module_audit_logs)
        if module_key:
            stmt = stmt.where(eg.feature_module_audit_logs.c.module_key == module_key)
        if scope_type:
            stmt = stmt.where(eg.feature_module_audit_logs.c.scope_type == scope_type)
        if scope_id is not None and scope_id != "":
            stmt = stmt.where(eg.feature_module_audit_logs.c.scope_id == scope_id)
        stmt = stmt.order_by(
            eg.feature_module_audit_logs.c.id.desc()
        ).limit(max(1, min(int(limit), 500)))
        return rows_to_dicts(active.execute(stmt).fetchall())

    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def process_exists(conn: Conn, process_code: str) -> bool:
    """判断未删除工艺是否存在。"""

    row = conn.execute(
        select(eg.processes.c.id).where(
            eg.processes.c.process_code == process_code,
            eg.processes.c.deleted == 0,
        )
    ).fetchone()
    return row is not None


def step_exists(conn: Conn, step_no: str) -> bool:
    """判断未删除工序是否存在。"""

    row = conn.execute(
        select(eg.steps.c.id).where(
            eg.steps.c.step_no == step_no,
            eg.steps.c.deleted == 0,
        )
    ).fetchone()
    return row is not None


def list_audit(conn: Conn | None = None, **kwargs) -> list[dict]:
    """兼容短名称，委托 list_audit_logs。"""

    return list_audit_logs(conn, **kwargs)
