"""active_product_repo.list_active 优化：行为等价、查询次数与索引迁移。"""

from __future__ import annotations

import pytest
from sqlalchemy import event, select, text

from py_server import constants, db
from py_server.repositories import active_product_repo, schema_migration_repo
from py_server.repositories.base import resolve_device_code, rows_to_dicts


@pytest.fixture()
def active_seeded(client):
    """演示主数据 + 通过工位入站制造 flow_active_components 行。"""
    from py_server import seed

    seed.seed(reset=True, with_demo=False)
    prepared = client.post(
        "/api/ui/workbench/tray-unbind",
        json={"traycode": "T02001", "operator": "性能测试员", "confirmed": True},
    )
    assert prepared.status_code in {200, 404}, prepared.text

    barcodes = [f"ACT-{index:03d}" for index in range(1, 7)]
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": barcodes,
            "operator": "性能测试员",
        },
    )
    assert inbound.status_code == 200, inbound.text

    # 给 active 行补上最近上报设备，覆盖设备编号解析路径（不改 tray 字段，避开仓位唯一约束）
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        device_id = conn.execute(
            text("SELECT id FROM devices WHERE device_code = 'TEST-01'")
        ).fetchone()[0]
        assert device_id is not None
        conn.execute(
            text(
                "UPDATE flow_active_components SET current_device_id = :device_id, "
                "current_device_code = 'TEST-01' WHERE traycode = 'T02001'"
            ),
            {"device_id": device_id},
        )
    return client


def _reference_list_active(conn, *, barcode=None, traycode=None):
    """旧实现的纯 Python 直译版，作为行为等价基准。"""
    wp_ids = {row["id"]: row for row in rows_to_dicts(conn.execute(select(db.engine.flow_workpieces)).fetchall())}
    overviews = {
        row["workpiece_id"]: row
        for row in rows_to_dicts(conn.execute(select(db.engine.flow_product_overview)).fetchall())
    }
    rows = rows_to_dicts(conn.execute(select(db.engine.flow_active_components)).fetchall())
    result = []
    for row in rows:
        wp = wp_ids.get(row.get("workpiece_id"), {})
        overview = overviews.get(row.get("workpiece_id"), {})
        item = {
            "barcode": wp.get("barcode") or "",
            "componentcode": wp.get("component_code") or "",
            "process_code": overview.get("process_code") or "",
            "traycode": row.get("traycode") or constants.MISSING_VALUE,
            "tray_slot": "" if row.get("tray_slot") is None else str(row.get("tray_slot")),
            "board_status": constants.BOARD_LOCK if wp.get("is_locked") else constants.BOARD_NORMAL,
            "current_step": overview.get("current_step") or "",
            "next_step": overview.get("next_step") or "",
            "last_report_device": (
                resolve_device_code(conn, row.get("current_device_id"))
                if row.get("current_device_id") else ""
            ),
            "last_report_note": overview.get("last_event_note") or "",
            "created_at": row.get("created_at") or "",
            "updated_at": row.get("updated_at") or "",
        }
        if barcode and barcode not in item["barcode"]:
            continue
        if traycode and item["traycode"] != traycode:
            continue
        result.append(item)
    return result


def _with_read(fn):
    from py_server.repositories.base import with_read_conn

    with with_read_conn() as conn:
        return fn(conn)


def test_list_active_matches_reference_semantics(client, active_seeded):
    reference = _with_read(lambda conn: _reference_list_active(conn))
    assert reference
    assert active_product_repo.list_active() == reference

    sample_barcode = reference[0]["barcode"]
    substring = sample_barcode[: max(1, len(sample_barcode) // 2)]
    expected = [item for item in reference if substring in item["barcode"]]
    assert expected
    assert active_product_repo.list_active(barcode=substring) == expected

    traycodes = {item["traycode"] for item in reference}
    sample_tray = next((code for code in traycodes if code != constants.MISSING_VALUE), None)
    if sample_tray is not None:
        expected = [item for item in reference if item["traycode"] == sample_tray]
        assert expected
        assert active_product_repo.list_active(traycode=sample_tray) == expected


def test_list_active_null_traycode_treated_as_missing_value(client, active_seeded):
    reference = _with_read(lambda conn: _reference_list_active(conn))
    barcode = next(item["barcode"] for item in reference if item["traycode"] != constants.MISSING_VALUE)

    active_product_repo.upsert({
        "barcode": barcode,
        "traycode": None,
        "tray_slot": None,
        "last_report_device": None,
        "updated_at": "2026/01/01 00:00:00.000",
    })

    rows = active_product_repo.list_active(traycode=constants.MISSING_VALUE)
    assert [row for row in rows if row["barcode"] == barcode]
    assert rows == [item for item in active_product_repo.list_active() if item["traycode"] == constants.MISSING_VALUE]


def _count_queries(fn):
    engine = db.engine.get_engine()
    statements = []

    def before_execute(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", before_execute)
    try:
        result = fn()
    finally:
        event.remove(engine, "before_cursor_execute", before_execute)
    return result, len(statements)


def test_list_active_has_no_per_row_device_queries(client, active_seeded):
    rows, count = _count_queries(lambda: active_product_repo.list_active())
    assert rows
    # flow_active_components + flow_workpieces + flow_product_overview + devices 映射
    assert count <= 4, f"list_active 发出了 {count} 条 SQL（疑似 N+1）"

    reference = _with_read(lambda conn: _reference_list_active(conn))
    assert rows == reference


def test_list_active_filtered_pushes_filters_down(client, active_seeded):
    reference = _with_read(lambda conn: _reference_list_active(conn))
    barcode = reference[0]["barcode"]
    substring = barcode[: max(1, len(barcode) // 2)]

    rows, count = _count_queries(lambda: active_product_repo.list_active(barcode=substring))
    assert rows
    # active(IN join 过滤) + workpieces IN + overview IN + devices = 4 条，不随行数增长
    assert count <= 4, f"filtered list_active 发出了 {count} 条 SQL"
    assert rows == [item for item in reference if substring in item["barcode"]]


def test_flow_query_indexes_created_and_idempotent(client, isolated):
    db.init_db()
    with db.engine.get_engine().connect() as conn:
        names = {
            str(row[0])
            for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='index'")).fetchall()
        }
    expected = {
        "idx_flow_workpieces_barcode",
        "idx_flow_active_components_workpiece",
        "idx_flow_product_overview_workpiece",
    }
    assert expected <= names
    assert schema_migration_repo.ensure_flow_query_indexes() == 0