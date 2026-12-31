"""统计页设备级 / 工位级聚合与筛选测试。"""

from __future__ import annotations

import json

from sqlalchemy import text

from py_server.repositories.base import with_conn
from tests.helpers import push_result


def _seed_record(
    client,
    barcode: str,
    *,
    device_code: str = "TEST-01",
    station_no: int = 0,
    result: str = "PASS",
    product: str = "P-1001",
    create_time: str = "2026/12/29 10:00:00.000",
) -> None:
    push_result(
        client,
        barcode,
        device_code,
        stationunit=str(station_no),
        result=result,
        is_final_report=True,
        product=product,
    )
    with with_conn() as conn:
        conn.execute(
            text("UPDATE test_records SET create_time = :create_time WHERE barcode = :barcode"),
            {"create_time": create_time, "barcode": barcode},
        )


def _range_params(**extra) -> dict:
    return {"start": "2026-12-29T09:00", "end": "2026-12-29T11:00", **extra}


def _seed_failure_record(
    client,
    barcode: str,
    *,
    device_code: str,
    station_no: int,
    steps: list[str],
    product: str,
) -> None:
    _seed_record(
        client,
        barcode,
        device_code=device_code,
        station_no=station_no,
        result="FAIL",
        product=product,
    )
    with with_conn() as conn:
        conn.execute(
            text(
                "UPDATE test_records SET fail_test_steps = :steps, fail_count = :count "
                "WHERE barcode = :barcode"
            ),
            {
                "steps": json.dumps(steps, ensure_ascii=False),
                "count": len(steps),
                "barcode": barcode,
            },
        )


def _seed_station_records(client) -> None:
    _seed_record(client, "ST-010-A", device_code="TEST-01", station_no=0, result="PASS", product="P-1001")
    _seed_record(client, "ST-010-B", device_code="TEST-01", station_no=0, result="FAIL", product="P-1001")
    _seed_record(client, "ST-011-A", device_code="TEST-01", station_no=1, result="PASS", product="P-1002")
    _seed_record(client, "ST-011-B", device_code="TEST-01", station_no=1, result="FAIL", product="P-1002")
    _seed_record(client, "ST-020-A", device_code="TEST-02", station_no=0, result="PASS", product="P-1001")
    _seed_record(client, "ST-020-B", device_code="TEST-02", station_no=0, result="PASS", product="P-1001")


def test_dashboard_statistics_station_aggregations(client, seeded_master):
    """stations / failure_by_station / station_production_rows 按设备工位口径聚合。"""
    _seed_station_records(client)

    response = client.get("/api/ui/dashboard/statistics", params=_range_params())
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["filters"]["unit"] == "device"
    assert "station_no" not in body["filters"]

    stations = body["stations"]
    assert [(row["device_code"], row["station_no"]) for row in stations] == [
        ("TEST-01", 0),
        ("TEST-01", 1),
        ("TEST-02", 0),
    ]
    assert [row["station_label"] for row in stations] == [
        "上电测试机 · 工位 1",
        "上电测试机 · 工位 2",
        "功能测试机 · 工位 1",
    ]
    by_key = {(row["device_code"], row["station_no"]): row for row in stations}
    assert by_key[("TEST-01", 0)]["range"] == {
        "production": 2,
        "pass_count": 1,
        "fail_count": 1,
        "yield_rate": 50.0,
    }
    assert by_key[("TEST-01", 1)]["range"]["yield_rate"] == 50.0
    assert by_key[("TEST-02", 0)]["range"]["production"] == 2
    assert by_key[("TEST-02", 0)]["range"]["yield_rate"] == 100.0
    for row in stations:
        for key in ("device_code", "station_no", "station_label", "range", "today", "month", "cumulative", "daily", "hourly"):
            assert key in row

    failure_by_station = body["failure_by_station"]
    assert [(row["device_code"], row["station_no"]) for row in failure_by_station] == [
        ("TEST-01", 0),
        ("TEST-01", 1),
    ]
    assert failure_by_station[0]["station_label"] == "上电测试机 · 工位 1"
    assert failure_by_station[0]["fail_count"] == 1
    assert failure_by_station[1]["station_no"] == 1

    station_rows = body["station_production_rows"]
    assert [
        (row["device_code"], row["station_no"], row["component_code"], row["production"])
        for row in station_rows
    ] == [
        ("TEST-01", 0, "P-1001", 2),
        ("TEST-01", 1, "P-1002", 2),
        ("TEST-02", 0, "P-1001", 2),
    ]
    assert station_rows[0]["station_label"] == "上电测试机 · 工位 1"
    assert station_rows[0]["device_name"] == "上电测试机"

    failure_stations = {row["barcode"]: row["station_no"] for row in body["failure_records"]}
    assert failure_stations == {"ST-010-B": 0, "ST-011-B": 1}

    # 设备级原有字段保持兼容，且始终返回工位级字段。
    assert body["devices"]
    assert body["failure_by_device"]
    assert body["production_rows"]


def test_dashboard_statistics_station_filter_and_device_ignores_station(client, seeded_master):
    """unit=station + device_code + station_no 过滤全部聚合；unit=device 忽略 station_no。"""
    _seed_station_records(client)

    filtered = client.get(
        "/api/ui/dashboard/statistics",
        params=_range_params(unit="station", device_code="TEST-01", station_no=1),
    )
    assert filtered.status_code == 200, filtered.text
    body = filtered.json()

    assert body["filters"]["unit"] == "station"
    assert body["filters"]["station_no"] == 1
    assert body["filters"]["device_code"] == "TEST-01"
    assert body["range_metrics"]["production"] == 2
    assert body["range_metrics"]["pass_count"] == 1
    assert body["range_metrics"]["fail_count"] == 1
    assert [(row["device_code"], row["station_no"]) for row in body["stations"]] == [("TEST-01", 1)]
    assert [row["device_code"] for row in body["devices"]] == ["TEST-01"]
    assert [(row["device_code"], row["station_no"]) for row in body["failure_by_station"]] == [("TEST-01", 1)]
    assert [
        (row["device_code"], row["station_no"], row["component_code"])
        for row in body["station_production_rows"]
    ] == [("TEST-01", 1, "P-1002")]
    assert {row["barcode"] for row in body["failure_records"]} == {"ST-011-B"}
    assert {row["station_no"] for row in body["failure_records"]} == {1}
    assert all(row["station_no"] == 1 for row in body["stations"])
    assert all(row["component_code"] == "P-1002" for row in body["products"])
    assert all(row["component_code"] == "P-1002" for row in body["production_rows"])

    device_mode = client.get(
        "/api/ui/dashboard/statistics",
        params=_range_params(unit="device", device_code="TEST-01", station_no=1),
    )
    assert device_mode.status_code == 200, device_mode.text
    device_body = device_mode.json()
    assert device_body["filters"]["unit"] == "device"
    assert device_body["range_metrics"]["production"] == 4
    assert {(row["device_code"], row["station_no"]) for row in device_body["stations"]} == {
        ("TEST-01", 0),
        ("TEST-01", 1),
    }
    assert {row["barcode"] for row in device_body["failure_records"]} == {"ST-010-B", "ST-011-B"}


def test_dashboard_statistics_failure_reason_cross_aggregations(client, seeded_master):
    """失败步骤按原因 × 设备/工位交叉计数，并沿用区间与工位过滤。"""
    _seed_failure_record(
        client,
        "CROSS-01",
        device_code="TEST-01",
        station_no=0,
        steps=["电压异常", "温度异常"],
        product="P-1001",
    )
    _seed_failure_record(
        client,
        "CROSS-02",
        device_code="TEST-01",
        station_no=1,
        steps=["电压异常"],
        product="P-1002",
    )
    _seed_failure_record(
        client,
        "CROSS-03",
        device_code="TEST-02",
        station_no=0,
        steps=[],
        product="P-1001",
    )
    _seed_record(
        client,
        "CROSS-04",
        device_code="TEST-02",
        station_no=0,
        result="PASS",
        product="P-1001",
    )

    response = client.get("/api/ui/dashboard/statistics", params=_range_params())
    assert response.status_code == 200, response.text
    body = response.json()

    assert [
        (row["device_code"], row["device_name"], row["reason"], row["count"])
        for row in body["failure_reason_by_device"]
    ] == [
        ("TEST-01", "上电测试机", "电压异常", 2),
        ("TEST-01", "上电测试机", "温度异常", 1),
        ("TEST-02", "功能测试机", "未记录失败步骤", 1),
    ]
    assert [
        (
            row["device_code"],
            row["device_name"],
            row["station_no"],
            row["station_label"],
            row["reason"],
            row["count"],
        )
        for row in body["failure_reason_by_station"]
    ] == [
        ("TEST-01", "上电测试机", 0, "上电测试机 · 工位 1", "温度异常", 1),
        ("TEST-01", "上电测试机", 0, "上电测试机 · 工位 1", "电压异常", 1),
        ("TEST-01", "上电测试机", 1, "上电测试机 · 工位 2", "电压异常", 1),
        ("TEST-02", "功能测试机", 0, "功能测试机 · 工位 1", "未记录失败步骤", 1),
    ]

    # 原有失败字段口径保持不变：记录与设备计数不按失败步骤数放大。
    assert body["failures"] == [
        {"reason": "电压异常", "count": 2},
        {"reason": "未记录失败步骤", "count": 1},
        {"reason": "温度异常", "count": 1},
    ]
    assert [
        (row["device_code"], row["fail_count"])
        for row in body["failure_by_device"]
    ] == [("TEST-01", 2), ("TEST-02", 1)]
    assert [
        (row["device_code"], row["station_no"], row["fail_count"])
        for row in body["failure_by_station"]
    ] == [("TEST-01", 0, 1), ("TEST-01", 1, 1), ("TEST-02", 0, 1)]
    records_by_barcode = {row["barcode"]: row for row in body["failure_records"]}
    assert set(records_by_barcode) == {"CROSS-01", "CROSS-02", "CROSS-03"}
    assert records_by_barcode["CROSS-01"]["test_item"] == "电压异常、温度异常"
    assert records_by_barcode["CROSS-01"]["device_name"] == "上电测试机"
    assert records_by_barcode["CROSS-03"]["test_item"] == "未记录失败步骤"

    filtered = client.get(
        "/api/ui/dashboard/statistics",
        params=_range_params(unit="station", device_code="TEST-01", station_no=1),
    )
    assert filtered.status_code == 200, filtered.text
    filtered_body = filtered.json()
    assert filtered_body["failure_reason_by_device"] == [
        {
            "device_code": "TEST-01",
            "device_name": "上电测试机",
            "reason": "电压异常",
            "count": 1,
        }
    ]
    assert filtered_body["failure_reason_by_station"] == [
        {
            "device_code": "TEST-01",
            "device_name": "上电测试机",
            "station_no": 1,
            "station_label": "上电测试机 · 工位 2",
            "reason": "电压异常",
            "count": 1,
        }
    ]
    assert filtered_body["failures"] == [{"reason": "电压异常", "count": 1}]
    assert {
        (row["device_code"], row["station_no"])
        for row in filtered_body["failure_by_station"]
    } == {("TEST-01", 1)}
    assert {row["barcode"] for row in filtered_body["failure_records"]} == {"CROSS-02"}

    empty = client.get(
        "/api/ui/dashboard/statistics",
        params={"start": "2026-12-30T09:00", "end": "2026-12-30T11:00"},
    )
    assert empty.status_code == 200, empty.text
    assert empty.json()["failure_reason_by_device"] == []
    assert empty.json()["failure_reason_by_station"] == []


def test_dashboard_statistics_unit_and_station_validation(client, seeded_master):
    """非法 unit 与负工位号返回 400。"""
    bad_unit = client.get("/api/ui/dashboard/statistics", params=_range_params(unit="line"))
    assert bad_unit.status_code == 400
    assert "统计单位" in bad_unit.json()["detail"]

    negative = client.get(
        "/api/ui/dashboard/statistics",
        params=_range_params(unit="station", device_code="TEST-01", station_no=-1),
    )
    assert negative.status_code == 400
    assert "工位" in negative.json()["detail"]

    negative_device = client.get(
        "/api/ui/dashboard/statistics",
        params=_range_params(unit="device", station_no=-1),
    )
    assert negative_device.status_code == 400


def test_dashboard_statistics_options_include_stations(client, seeded_master):
    """options 的 stations 由未删除设备按 station_count 展开，默认 1，并按设备/工位排序。"""
    with with_conn() as conn:
        conn.execute(
            text(
                "INSERT INTO devices (device_code, device_name) VALUES ('TEST-09', '默认工位机')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO devices (device_code, device_name, station_count, deleted) "
                "VALUES ('TEST-99', '已删设备', 2, 1)"
            )
        )

    response = client.get("/api/ui/dashboard/statistics/options")
    assert response.status_code == 200, response.text
    stations = response.json()["stations"]

    assert [(row["device_code"], row["station_no"]) for row in stations] == sorted(
        (row["device_code"], row["station_no"]) for row in stations
    )
    by_code: dict[str, list[dict]] = {}
    for row in stations:
        by_code.setdefault(row["device_code"], []).append(row)

    assert [row["station_no"] for row in by_code["TEST-01"]] == [0, 1]
    assert [row["station_label"] for row in by_code["TEST-01"]] == [
        "上电测试机 · 工位 1",
        "上电测试机 · 工位 2",
    ]
    assert [row["station_no"] for row in by_code["TEST-09"]] == [0]
    assert by_code["TEST-09"][0]["station_label"] == "默认工位机 · 工位 1"
    assert "TEST-99" not in by_code
    assert all(
        set(row) == {"device_code", "device_name", "station_no", "station_label"}
        for row in stations
    )
