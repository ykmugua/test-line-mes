"""把指定资源表从软删除迁移回物理删除。"""

from __future__ import annotations

from sqlalchemy import text

from .. import constants
from .base import Conn, with_conn

TABLE_SQL = {
    "users": """
        CREATE TABLE users_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            display_name TEXT NOT NULL DEFAULT '',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT '',
            CHECK (role IN (" + constants.ROLE_SQL_VALUES + ")),
            CHECK (enabled IN (0, 1))
        )
    """,
    "variables": """
        CREATE TABLE variables_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key1 TEXT NOT NULL,
            key2 TEXT NOT NULL DEFAULT '',
            key3 TEXT NOT NULL DEFAULT '',
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT '',
            UNIQUE(key1, key2, key3)
        )
    """,
}


def rebuild_without_deleted(*, conn: Conn | None = None) -> int:
    """重建 users / variables，删除 deleted 列和 deleted=1 数据。"""
    def _run(active: Conn) -> int:
        changed = 0
        for table, create_sql in TABLE_SQL.items():
            exists = active.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": table},
            ).fetchone()
            if exists is None:
                continue
            cols = {str(row[1]) for row in active.execute(text(f"PRAGMA table_info({table})")).fetchall()}
            if "deleted" not in cols:
                continue
            columns = [c for c in cols if c != "deleted"]
            column_list = ", ".join(columns)
            active.execute(text(create_sql))
            active.execute(text(
                f"INSERT INTO {table}_new ({column_list}) SELECT {column_list} FROM {table} WHERE deleted = 0"
            ))
            active.execute(text(f"DROP TABLE {table}"))
            active.execute(text(f"ALTER TABLE {table}_new RENAME TO {table}"))
            changed += 1
        return changed

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)
