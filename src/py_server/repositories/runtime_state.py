"""进程内设备工位运行时状态；不落业务数据库。"""

from __future__ import annotations

import time

_testing_since: dict[str, int] = {}


def _key(device_id: str, station_no: int = 0) -> str:
    return f"{device_id}::{int(station_no)}"


def mark_testing(device_id: str, station_no: int = 0) -> int:
    """标记设备工位开始测试，返回状态起始时间。"""
    now = int(time.time())
    _testing_since[_key(device_id, station_no)] = now
    return now


def testing_since(device_id: str, station_no: int = 0) -> int | None:
    """读取设备工位测试开始时间。"""
    return _testing_since.get(_key(device_id, station_no))


def clear_testing(device_id: str, station_no: int = 0) -> None:
    """清除设备工位测试开始标记。"""
    _testing_since.pop(_key(device_id, station_no), None)


def clear_all_testing() -> None:
    """清空全部运行中标记，供测试复位。"""
    _testing_since.clear()
