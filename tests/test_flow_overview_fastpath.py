"""flow_store.get_overview_by_barcode 快路径：行为等价、SQL 次数与索引迁移。"""

from __future__ import annotations

import pytest
from sqlalchemy import event, select, text

from py_server import constants, db
from py_server.repositories import active_product_repo, flow_store, schema_migration_repo
from py_server.repositories.base import with_conn


@pytest.fixture()
def overview_seeded(client):
    """演示主数据 + 多形态流转数据（有/无 active、多日志、锁定/正常）。"""
    from py_server import seed

    seed.seed(reset=True, with_demo=False)

    specs = [
        # barcode, component, flow_status, current, next, locked, traycode
        ("OV-ACT-001", "P-1001", constants.FLOW_STATUS_IN_PROCESS, "1", "2", False, "T02001"),
        ("OV-LOCK-002", "P-1001", constants.FLOW_STATUS_IN_PROCESS, "2", "3", True, "T02001"),
        ("OV-DONE-003", "P-1001", constants.FLOW_STATUS_COMPLETED, "3", None, False, None),
        ("OV-NOLOG-004", "P-1001", constants.FLOW_STATUS_NOT_ENTERED, None, None, False, None),
    ]
    with with_conn() as conn:
        component_id = conn.execute(
            text("SELECT id FROM components WHERE component_code = 'P-1001'")
        ).fetchone()[0]
        process_id = conn.execute(
            text("SELECT id FROM processes WHERE process_code = 'PROC-001'")
        ).fetchone()[0]
        device_id = conn.execute(
            text("SELECT id FROM devices WHERE device_code = 'TEST-01'")
        ).fetchone()[0]
        tray_id = conn.execute(
            text("SELECT id FROM trays WHERE traycode = 'T02001'")
        ).fetchone()[0]
        step_ids = {
            str(row[0]): int(row[1])
            for row in conn.execute(text("SELECT step_no, id FROM steps")).fetchall()
        }

        tray_slot_seq = 0
        for barcode, _component, status, current, nxt, locked, traycode in specs:
            now = "2026/01/01 00:00:00.000"
            conn.execute(db.engine.flow_workpieces.insert().values(
                barcode=barcode,
                component_id=component_id,
                component_code="P-1001",
                workpiece_status="PENDING",
                is_locked=1 if locked else 0,
                lock_reason="测试锁定" if locked else None,
                created_at=now,
                updated_at=now,
            ))
            workpiece_id = int(conn.execute(
                text("SELECT id FROM flow_workpieces WHERE barcode = :barcode"),
                {"barcode": barcode},
            ).fetchone()[0])
            conn.execute(db.engine.flow_product_overview.insert().values(
                workpiece_id=workpiece_id,
                process_id=process_id,
                process_code="PROC-001",
                flow_status=status,
                current_step_id=step_ids.get(current or ""),
                current_step=current,
                next_step_id=step_ids.get(nxt or ""),
                next_step=nxt,
                # 覆盖快照设备编号解析路径（last_test_device_code 留空，走 devices 映射）
                last_test_device_id=device_id if barcode == "OV-DONE-003" else None,
                last_test_device_code="" if barcode == "OV-DONE-003" else None,
                last_test_at="2026/01/04 12:00:00.000" if barcode == "OV-DONE-003" else None,
                updated_at=now,
            ))
            if traycode:
                tray_slot_seq += 1
                conn.execute(db.engine.flow_active_components.insert().values(
                    workpiece_id=workpiece_id,
                    tray_id=tray_id,
                    traycode=traycode,
                    tray_slot=tray_slot_seq,
                    created_at=now,
                    updated_at=now,
                ))

        logs = [
            ("OV-ACT-001", "入站", "2026/01/02 08:00:00.000", {"device_code": "TEST-01", "device_id": None}),
            ("OV-ACT-001", "过站", "2026/01/03 09:00:00.000", {"device_code": "", "device_id": device_id}),
            ("OV-LOCK-002", "测试失败", "2026/01/04 10:00:00.000", {"device_code": "TEST-01", "device_id": None}),
            ("OV-LOCK-002", "复测锁定", "2026/01/04 10:00:00.000", {"device_code": "", "device_id": None}),
            ("OV-DONE-003", "完工", "2026/01/05 11:00:00.000", {"device_code": "TEST-02", "device_id": None}),
        ]
        barcode_to_id = {
            str(row[0]): int(row[1])
            for row in conn.execute(text("SELECT barcode, id FROM flow_workpieces")).fetchall()
        }
        for barcode, event_type, occurred, extra in logs:
            conn.execute(db.engine.flow_product_route_logs.insert().values(
                workpiece_id=barcode_to_id[barcode],
                process_code="PROC-001",
                event_type=event_type,
                flow_status_after=constants.FLOW_STATUS_IN_PROCESS,
                from_step="1",
                to_step="2",
                traycode="T02001",
                tray_slot=1,
                tray_id=tray_id,
                note=f"{barcode} {event_type}",
                occurred_at=occurred,
                device_code=extra["device_code"],
                device_id=extra["device_id"],
            ))
    return client


def _reference_first(barcode: str, conn) -> dict | None:
    return next((
        row for row in flow_store.list_overview(barcode=barcode, limit=1, conn=conn)
        if row.get("barcode") == barcode
    ), None)


def test_fast_path_matches_list_overview_for_all_shapes(overview_seeded):
    barcodes = ["OV-ACT-001", "OV-LOCK-002", "OV-DONE-003", "OV-NOLOG-004"]
    for barcode in barcodes:
        expected = _with_read_reference(barcode)
        actual = flow_store.get_overview_by_barcode(barcode)
        assert actual == expected, barcode
    # 覆盖派生字段确实存在
    locked = flow_store.get_overview_by_barcode("OV-LOCK-002")
    assert locked["board_status"] == constants.BOARD_LOCK
    assert locked["lock_status"] == "LOCKED"
    assert locked["last_event_type"] == "复测锁定"
    assert locked["latest_event_device_code"] == ""
    active = flow_store.get_overview_by_barcode("OV-ACT-001")
    assert active["tray_code"] == "T02001"
    assert active["latest_event_device_code"] == "TEST-01"
    assert active["last_event_note"] == "OV-ACT-001 过站"
    # 未知条码 / 无快照
    assert flow_store.get_overview_by_barcode("OV-MISSING") is None


def _with_read_reference(barcode: str) -> dict | None:
    from py_server.repositories.base import with_read_conn

    with with_read_conn() as conn:
        return _reference_first(barcode, conn)


def test_fast_path_workpiece_without_overview_returns_none(overview_seeded):
    from py_server import db

    with with_conn() as conn:
        flow_store.get_or_create_workpiece(conn, "OV-NO-OVERVIEW", "P-1001", "2026/01/01 00:00:00.000")
    assert flow_store.get_overview_by_barcode("OV-NO-OVERVIEW") is None
    # 行为等价：旧路径同样返回 None
    from py_server.repositories.base import with_read_conn

    with with_read_conn() as conn:
        assert _reference_first("OV-NO-OVERVIEW", conn) is None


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


def test_fast_path_query_count_is_constant(overview_seeded):
    _, count = _count_queries(lambda: flow_store.get_overview_by_barcode("OV-ACT-001"))
    # workpieces + overview + active + route_logs + devices(仅用到的 id)
    assert count <= 6, f"get_overview_by_barcode 发出了 {count} 条 SQL（疑似全库加载）"
    # 不随全库行数增长：再查一个无日志、无 active 的条码
    _, count2 = _count_queries(lambda: flow_store.get_overview_by_barcode("OV-NOLOG-004"))
    assert count2 <= 6


def test_route_logs_workpiece_index_created_and_idempotent(client, isolated):
    db.init_db()
    with db.engine.get_engine().connect() as conn:
        names = {
            str(row[0])
            for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='index'")).fetchall()
        }
    assert "idx_flow_product_route_logs_workpiece" in names
    assert schema_migration_repo.ensure_flow_query_indexes() == 0
