"""设备卡片聚合：新版 test_records。"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from .. import config, db, engine
from ..constants import DETAIL_RESULT_FAIL, STATUS_FAIL_TEXT, STATUS_PASS_TEXT, TEST_RESULT_FAIL, TEST_RESULT_PASS
from .base import Conn, with_read_conn


def _as_dict(row) -> dict:
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)


def _duration_seconds(value: object) -> int:
    """把 HH:mm:ss.SSS 文本或旧整数秒统一转换为秒。"""
    if value in (None, ""):
        return 0
    if isinstance(value, (int, float)):
        return max(0, int(value))
    try:
        parts = str(value).split(":")
        if len(parts) == 3:
            return max(0, int(int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])))
        return max(0, int(float(parts[0])))
    except (TypeError, ValueError):
        return 0


def get_by_device(device_id: str, station_no: int | None = None, conn: Conn | None = None) -> dict | None:
    def _query(active: Conn) -> dict | None:
        statement = select(engine.test_records).where(engine.test_records.c.device_code == device_id)
        if station_no is not None:
            statement = statement.where(engine.test_records.c.station_no == int(station_no))
        rows = active.execute(statement.order_by(engine.test_records.c.id.desc())).fetchall()
        if not rows:
            return None
        records = [_as_dict(row) for row in rows]
        latest = records[0]
        first_seen: dict[str, int] = {}
        for record in records:
            barcode = str(record.get("barcode") or "")
            first_seen[barcode] = min(first_seen.get(barcode, int(record["id"])), int(record["id"]))
        retest_pass = sum(
            1 for r in records
            if r.get("result") == TEST_RESULT_PASS and first_seen.get(str(r.get("barcode") or ""), 0) != int(r["id"])
        )
        passed = sum(1 for r in records if r.get("result") == TEST_RESULT_PASS)
        executed = db.parse_ts(latest.get("test_execute_time"))
        return {
            "device_id": device_id,
            "station_no": int(station_no) if station_no is not None else latest.get("station_no"),
            "name": device_id,
            "status": STATUS_FAIL_TEXT if latest.get("result") == TEST_RESULT_FAIL else STATUS_PASS_TEXT,
            "barcode": latest.get("barcode") or "无条码",
            "total": len(records),
            "first_pass": max(0, passed - retest_pass),
            "retest_pass": retest_pass,
            "fail": sum(1 for r in records if r.get("result") == TEST_RESULT_FAIL),
            "status_since": int(executed.timestamp()) if executed else 0,
            "test_duration": _duration_seconds(latest.get("test_long_time")),
        }
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def latest_results_by_barcode(
    device_id: str,
    station_no: int,
    barcodes: list[str],
    *,
    conn: Conn | None = None,
) -> dict[str, dict]:
    """读取一组条码在该设备工位的最新测试结果与测试时间。"""
    codes = sorted({
        str(barcode or "").strip()
        for barcode in barcodes
        if str(barcode or "").strip()
    })
    if not codes:
        return {}

    def _query(active: Conn) -> dict[str, dict]:
        rows = active.execute(
            select(
                engine.test_records.c.barcode,
                engine.test_records.c.result,
                engine.test_records.c.test_execute_time,
                engine.test_records.c.fixture_unit_no,
            )
            .where(
                engine.test_records.c.device_code == device_id,
                engine.test_records.c.station_no == int(station_no),
                engine.test_records.c.barcode.in_(codes),
            )
            .order_by(engine.test_records.c.id.desc())
        ).fetchall()
        result: dict[str, dict] = {}
        for row in rows:
            barcode = str(row[0] or "").strip()
            if not barcode or barcode in result:
                continue
            result[barcode] = {
                "result": int(row[1]) if row[1] is not None else None,
                "test_execute_time": str(row[2] or ""),
                "fixture_unit_no": int(row[3]) if row[3] is not None else None,
            }
        return result

    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def get_all(conn: Conn | None = None) -> list[dict]:
    with with_read_conn() as own:
        rows = own.execute(
            select(engine.test_records.c.device_code, engine.test_records.c.station_no).distinct()
        ).fetchall()
    return [
        item
        for row in rows
        if row[0] and (item := get_by_device(str(row[0]), row[1], conn))
    ]


def _today_bounds() -> tuple[datetime, datetime]:
    now = datetime.now(config.timezone())
    start = datetime.combine(now.date(), datetime.min.time(), tzinfo=config.timezone())
    return start, start + timedelta(days=1)


def list_fail_details(
    device_id: str,
    *,
    station_no: int | None = None,
    process_code: str | None = None,
    today_only: bool = False,
    conn: Conn | None = None,
    limit: int = 50,
) -> list[dict]:
    """按设备工位读取失败明细；可按工艺与业务时区“今天”过滤。"""
    with with_read_conn() as own:
        statement = (
            select(engine.test_records, engine.test_record_details)
            .join(engine.test_record_details, engine.test_records.c.id == engine.test_record_details.c.record_id)
            .where(
                engine.test_records.c.device_code == device_id,
                engine.test_record_details.c.test_result == DETAIL_RESULT_FAIL,
            )
        )
        if station_no is not None:
            statement = statement.where(engine.test_records.c.station_no == int(station_no))
        if process_code:
            statement = statement.where(engine.test_records.c.process_code == str(process_code))
        rows = own.execute(
            statement.order_by(engine.test_records.c.id.desc())
        ).fetchall()

    start, end = _today_bounds() if today_only else (None, None)
    result: list[dict] = []
    for row in rows:
        data = _as_dict(row)
        if today_only:
            created = db.parse_ts(data.get("create_time"))
            if created is None or not (start <= created < end):
                continue
        test_step = str(data.get("test_step") or "")
        test_item = str(data.get("test_item") or "")
        result.append({
            "barcode": data.get("barcode") or "",
            "test_item": test_item,
            "test_step": test_step,
            "failed_step": test_step or test_item,
            "failed_at": data.get("test_execute_time") or "",
        })
        if limit > 0 and len(result) >= limit:
            break
    return result


def apply_result(conn: Conn, **kwargs) -> None:
    return None


def apply_test_start(conn: Conn, **kwargs) -> None:
    return None
