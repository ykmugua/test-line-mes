"""工位治具测试单元的实时条码状态仓储。"""

from __future__ import annotations

from sqlalchemy import select

from .. import engine as eg
from .base import Conn, with_conn, with_read_conn


states = eg.station_test_states
devices = eg.devices


def _dict(row) -> dict:
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)


def _public(row: dict) -> dict:
    return {
        "device_id": str(row.get("device_code") or ""),
        "station_no": int(row.get("station_no") if row.get("station_no") is not None else 0),
        "fixture_unit_no": int(row.get("fixture_unit_no") if row.get("fixture_unit_no") is not None else 0),
        "barcode": str(row.get("barcode") or ""),
        "status": str(row.get("status") or "idle"),
        "started_at": str(row.get("started_at") or ""),
        "ended_at": str(row.get("ended_at") or ""),
        "reason": str(row.get("reason") or ""),
        "updated_at": str(row.get("updated_at") or ""),
    }


def _resolve_device(active: Conn, device_code: str, station_no: int) -> dict:
    row = active.execute(
        select(
            devices.c.id,
            devices.c.device_code,
            devices.c.station_count,
        ).where(devices.c.device_code == device_code)
    ).fetchone()
    if row is None:
        raise KeyError(device_code)
    device = _dict(row)
    station = int(station_no)
    count = max(1, int(device.get("station_count") or 1))
    if station < 0 or station >= count:
        raise ValueError(f"工位号 {station} 超出设备 {device_code} 的工位数")
    return {
        "id": int(device["id"]),
        "device_code": str(device.get("device_code") or device_code),
        "station_no": station,
        "station_count": count,
    }


def _find(active: Conn, device_pk: int, station_no: int, fixture_unit_no: int):
    return active.execute(
        select(states).where(
            states.c.device_id == device_pk,
            states.c.station_no == station_no,
            states.c.fixture_unit_no == fixture_unit_no,
        )
    ).fetchone()


def start_test(
    device_code: str,
    station_no: int,
    fixture_unit_no: int,
    barcode: str,
    started_at: str,
    *,
    conn: Conn | None = None,
) -> dict:
    """把指定测试单元置为测试中，并绑定当前条码。"""
    unit_no = int(fixture_unit_no)
    if unit_no < 0:
        raise ValueError("治具单元号必须是非负整数")
    clean_barcode = str(barcode or "").strip()
    if not clean_barcode:
        raise ValueError("条码不能为空")

    def _write(active: Conn) -> dict:
        device = _resolve_device(active, device_code, int(station_no))
        existing = _find(active, device["id"], device["station_no"], unit_no)
        values = {
            "device_code": device["device_code"],
            "barcode": clean_barcode,
            "status": "testing",
            "started_at": str(started_at or ""),
            "ended_at": "",
            "reason": "",
            "updated_at": str(started_at or ""),
        }
        if existing is None:
            active.execute(states.insert().values(
                device_id=device["id"],
                station_no=device["station_no"],
                fixture_unit_no=unit_no,
                **values,
            ))
        else:
            existing_id = _dict(existing).get("id")
            active.execute(states.update().where(states.c.id == existing_id).values(**values))
        row = _find(active, device["id"], device["station_no"], unit_no)
        return _public(_dict(row))

    if conn is not None:
        return _write(conn)
    with with_conn() as own:
        return _write(own)


def end_test(
    device_code: str,
    station_no: int,
    fixture_unit_no: int,
    barcode: str,
    result: int,
    ended_at: str,
    reason: str = "",
    *,
    conn: Conn | None = None,
) -> dict:
    """结束测试单元并写入通过/失败/取消结果；重复提交相同结果按幂等处理。"""
    result_value = int(result)
    if result_value not in (-1, 0, 1):
        raise ValueError("result 只能是 -1、0 或 1")
    status = {-1: "cancel", 0: "fail", 1: "pass"}[result_value]
    unit_no = int(fixture_unit_no)
    if unit_no < 0:
        raise ValueError("治具单元号必须是非负整数")
    clean_barcode = str(barcode or "").strip()
    if not clean_barcode:
        raise ValueError("条码不能为空")

    def _write(active: Conn) -> dict:
        device = _resolve_device(active, device_code, int(station_no))
        existing = _find(active, device["id"], device["station_no"], unit_no)
        if existing is None:
            raise ValueError("该测试单元尚未开始测试")
        current = _dict(existing)
        current_status = str(current.get("status") or "")
        current_barcode = str(current.get("barcode") or "")
        if current_status == "testing":
            if current_barcode and current_barcode != clean_barcode:
                raise ValueError("测试单元当前条码与结束上报条码不一致")
            active.execute(states.update().where(states.c.id == int(current["id"])).values(
                barcode=clean_barcode,
                status=status,
                ended_at=str(ended_at or ""),
                reason=str(reason or ""),
                updated_at=str(ended_at or ""),
            ))
        elif current_status == status and current_barcode == clean_barcode:
            return _public(current)
        else:
            raise ValueError("该测试单元已经结束，不能重复提交不同结果")
        row = _find(active, device["id"], device["station_no"], unit_no)
        return _public(_dict(row))

    if conn is not None:
        return _write(conn)
    with with_conn() as own:
        return _write(own)


def list_states(device_code: str, station_no: int, *, conn: Conn | None = None) -> dict[int, dict]:
    """读取设备工位下各治具单元的最新实时状态。"""
    def _read(active: Conn) -> dict[int, dict]:
        try:
            device = _resolve_device(active, device_code, int(station_no))
        except (KeyError, ValueError):
            return {}
        rows = active.execute(
            select(states).where(
                states.c.device_id == device["id"],
                states.c.station_no == device["station_no"],
            )
        ).fetchall()
        result: dict[int, dict] = {}
        for row in rows:
            item = _public(_dict(row))
            result[int(item["fixture_unit_no"])] = item
        return result

    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        return _read(own)
