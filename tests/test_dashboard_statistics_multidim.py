"""统计页不良多维分析接口测试。"""

from __future__ import annotations

import json

from sqlalchemy import text

from py_server.repositories.base import with_conn
from tests.helpers import push_result


def _seed_report(
    client,
    barcode: str,
    *,
    device_code: str = "TEST-01",
    station_no: int | None = 0,
    component: str = "P-1001",
    fixture: str = "F1",
    fixture_unit: int | None = 0,
    program_code: str = "PROG-A",
    program_version: str = "v1",
    steps: tuple[str, ...] = ("电压异常",),
    result: str = "FAIL",
    create_time: str = "2026/12/29 10:00:00.000",
) -> None:
    push_result(
        client,
        barcode,
        device_code if device_code not in {"", "/"} else "TEST-01",
        stationunit=str(station_no if station_no is not None and station_no >= 0 else 0),
        fixtureunit="0",
        result=result,
        is_final_report=True,
        product="P-1001",
    )
    with with_conn() as conn:
        conn.execute(
            text(
                "UPDATE test_records SET create_time = :create_time, component_code = :component, "
                "device_code = :device_code, station_no = :station_no, fixture_code = :fixture, "
                "fixture_unit_no = :fixture_unit, program_code = :program_code, "
                "program_version = :program_version, fail_test_steps = :steps, fail_count = :count "
                "WHERE barcode = :barcode"
            ),
            {
                "create_time": create_time,
                "component": component,
                "device_code": device_code,
                "station_no": station_no,
                "fixture": fixture,
                "fixture_unit": fixture_unit,
                "program_code": program_code,
                "program_version": program_version,
                "steps": json.dumps(list(steps), ensure_ascii=False),
                "count": len(steps),
                "barcode": barcode,
            },
        )


def _post_multidim(client, dimensions: list[str], **extra):
    payload = {
        "start": "2026-12-29T09:00",
        "end": "2026-12-29T11:00",
        "dimensions": dimensions,
        **extra,
    }
    return client.post("/api/ui/dashboard/statistics/multidim", json=payload)


def _group_by_values(body: dict) -> dict[tuple[str, ...], dict]:
    dimensions = [item["key"] for item in body["active_dimensions"]]
    return {
        tuple(group["values"][dimension] for dimension in dimensions): group
        for group in body["groups"]
    }


def test_failure_multidim_six_dimensions_normalization_steps_and_options(client, seeded_master):
    """六维字段、缺失值、程序号/版本、工位与治具单元及多失败步骤统一归一化。"""
    _seed_report(
        client,
        "MD-01",
        device_code="TEST-01",
        station_no=0,
        component="P-1001",
        fixture="F1",
        fixture_unit=0,
        program_code="PROG-A",
        program_version="v1",
        steps=("电压异常", "温度异常"),
        create_time="2026/12/29 10:00:00.000",
    )
    _seed_report(
        client,
        "MD-02",
        device_code="TEST-01",
        station_no=1,
        component="P-1001",
        fixture="F1",
        fixture_unit=1,
        program_code="PROG-A",
        program_version="v1",
        steps=("电压异常",),
        create_time="2026/12/29 10:01:00.000",
    )
    _seed_report(
        client,
        "MD-03",
        device_code="TEST-02",
        station_no=0,
        component="P-1002",
        fixture="F2",
        fixture_unit=0,
        program_code="/",
        program_version="v2",
        steps=(),
        create_time="2026/12/29 10:02:00.000",
    )
    _seed_report(
        client,
        "MD-04",
        device_code="TEST-02",
        station_no=0,
        component="P-1002",
        fixture="/",
        fixture_unit=1,
        program_code="/",
        program_version="/",
        steps=("电压异常",),
        create_time="2026/12/29 10:03:00.000",
    )
    _seed_report(
        client,
        "MD-PASS",
        device_code="TEST-01",
        component="P-1001",
        steps=(),
        result="PASS",
        create_time="2026/12/29 10:04:00.000",
    )

    dimensions = ["component", "device", "station", "fixture", "fixture_unit", "program"]
    response = _post_multidim(client, dimensions)
    assert response.status_code == 200, response.text
    body = response.json()

    assert [item["key"] for item in body["active_dimensions"]] == dimensions
    assert body["total_failure_reports"] == 4
    assert body["total_failure_steps"] == 5
    assert body["reasons"] == [
        {"reason": "电压异常", "count": 3},
        {"reason": "未记录失败步骤", "count": 1},
        {"reason": "温度异常", "count": 1},
    ]
    assert [group["failure_steps"] for group in body["groups"]] == [2, 1, 1, 1]

    groups = _group_by_values(body)
    first = groups[("P-1001", "TEST-01", "TEST-01|0", "F1", "F1|0", "PROG-A|v1")]
    assert first["failure_reports"] == 1
    assert first["failure_steps"] == 2
    assert first["label"] == "P-1001 · 上电测试机 · 工位 1 · F1 · 单元 1 · PROG-A · v1"
    assert first["labels"]["station"] == "上电测试机 · 工位 1"
    assert first["labels"]["fixture_unit"] == "F1 · 单元 1"
    assert first["labels"]["program"] == "PROG-A · v1"
    assert first["reasons"] == {"电压异常": 1, "温度异常": 1}

    missing_program = groups[("P-1002", "TEST-02", "TEST-02|0", "F2", "F2|0", "|v2")]
    assert missing_program["labels"]["component"] == "P-1002"
    assert missing_program["labels"]["device"] == "功能测试机"
    assert missing_program["labels"]["fixture"] == "F2"
    assert missing_program["labels"]["fixture_unit"] == "F2 · 单元 1"
    assert missing_program["labels"]["program"] == "v2"
    assert missing_program["reasons"] == {"未记录失败步骤": 1}

    missing_fixture = groups[("P-1002", "TEST-02", "TEST-02|0", "", "|1", "")]
    assert missing_fixture["labels"]["fixture"] == "未记录治具"
    assert missing_fixture["labels"]["fixture_unit"] == "未记录治具 · 单元 2"
    assert missing_fixture["labels"]["program"] == "未记录程序"

    option_values = {item["key"]: item["values"] for item in body["dimensions"]}
    program_options = {item["key"]: item["label"] for item in option_values["program"]}
    assert program_options["PROG-A|v1"] == "PROG-A · v1"
    assert program_options["|v2"] == "v2"
    assert program_options[""] == "未记录程序"
    fixture_unit_options = {item["key"]: item["label"] for item in option_values["fixture_unit"]}
    assert fixture_unit_options["F1|0"] == "F1 · 单元 1"
    assert fixture_unit_options["F1|1"] == "F1 · 单元 2"
    assert fixture_unit_options["|1"] == "未记录治具 · 单元 2"


def test_failure_multidim_combinations_or_and_filters_and_global_scope(client, seeded_master):
    """同维度多值 OR、跨维度 AND、全局过滤、去重与不补齐未出现组合。"""
    _seed_report(client, "CMB-00", device_code="TEST-01", station_no=0, fixture="F1", create_time="2026/12/29 10:00:00.000")
    _seed_report(client, "CMB-01", device_code="TEST-01", station_no=0, fixture="F2", create_time="2026/12/29 10:01:00.000")
    _seed_report(client, "CMB-02", device_code="TEST-01", station_no=1, fixture="F1", create_time="2026/12/29 10:02:00.000")
    _seed_report(client, "CMB-03", device_code="TEST-02", station_no=1, fixture="F3", component="P-1002", create_time="2026/12/29 10:03:00.000")

    # 同一 barcode 最新最终报告为 PASS，旧失败报告不参与分析。
    _seed_report(client, "CMB-DUP", device_code="TEST-01", station_no=0, fixture="F1", create_time="2026/12/29 10:04:00.000")
    _seed_report(
        client,
        "CMB-DUP",
        device_code="TEST-01",
        station_no=0,
        fixture="F1",
        component="P-1002",
        steps=(),
        result="PASS",
        create_time="2026/12/29 10:05:00.000",
    )

    response = _post_multidim(
        client,
        ["station", "fixture"],
        values={
            "station": ["TEST-01|0", "TEST-01|1"],
            "fixture": ["F1", "F2"],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    combinations = set(_group_by_values(body))
    assert combinations == {
        ("TEST-01|0", "F1"),
        ("TEST-01|0", "F2"),
        ("TEST-01|1", "F1"),
    }
    assert ("TEST-01|1", "F2") not in combinations
    assert body["total_failure_reports"] == 3
    assert body["total_failure_steps"] == 3

    station_only = _post_multidim(client, ["station"], values={"station": ["TEST-01|0"]})
    assert station_only.status_code == 200, station_only.text
    station_body = station_only.json()
    assert {entry["values"]["station"] for entry in station_body["groups"]} == {"TEST-01|0"}
    assert station_body["total_failure_reports"] == 2

    global_component = _post_multidim(
        client,
        ["station"],
        component_code="P-1002",
        values={"station": ["TEST-02|1"]},
    )
    assert global_component.status_code == 200, global_component.text
    global_body = global_component.json()
    assert len(global_body["groups"]) == 1
    assert global_body["groups"][0]["values"]["station"] == "TEST-02|1"

    station_filter = _post_multidim(
        client,
        ["station"],
        device_code="TEST-01",
        unit="station",
        station_no=1,
    )
    assert station_filter.status_code == 200, station_filter.text
    station_filter_body = station_filter.json()
    assert len(station_filter_body["groups"]) == 1
    assert station_filter_body["groups"][0]["values"]["station"] == "TEST-01|1"

    empty_range = client.post(
        "/api/ui/dashboard/statistics/multidim",
        json={
            "start": "2026-12-30T09:00",
            "end": "2026-12-30T11:00",
            "dimensions": ["device"],
        },
    )
    assert empty_range.status_code == 200, empty_range.text
    empty_body = empty_range.json()
    assert empty_body["groups"] == []
    assert empty_body["reasons"] == []
    assert empty_body["total_failure_reports"] == 0
    assert empty_body["total_failure_steps"] == 0
    assert all(not item["values"] for item in empty_body["dimensions"])


def test_failure_multidim_more_than_ten_groups_keeps_all_rows_sorted(client, seeded_master):
    """后端返回全部实际组合，供前端图表取 TOP 10 + 其他、表格保留全量。"""
    for index in range(1, 13):
        _seed_report(
            client,
            f"MULTI-{index:02d}",
            component=f"P-{index:02d}",
            steps=("电压异常",),
            create_time=f"2026/12/29 10:{index:02d}:00.000",
        )

    response = _post_multidim(client, ["component"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["groups"]) == 12
    assert [group["label"] for group in body["groups"]] == [
        f"P-{index:02d}" for index in range(1, 13)
    ]


def test_failure_multidim_missing_values_are_grouped_not_dropped(client, seeded_master):
    """六个维度全部缺失时仍保留失败记录并生成可读缺失标签。"""
    _seed_report(
        client,
        "MISSING-01",
        device_code="",
        station_no=None,
        component="/",
        fixture="/",
        fixture_unit=None,
        program_code="/",
        program_version="/",
        steps=(),
    )

    response = _post_multidim(
        client,
        ["component", "device", "station", "fixture", "fixture_unit", "program"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_failure_reports"] == 1
    assert body["total_failure_steps"] == 1
    assert len(body["groups"]) == 1
    group = body["groups"][0]
    assert tuple(group["values"].values()) == ("", "", "", "", "", "")
    assert group["labels"] == {
        "component": "未记录型号",
        "device": "未记录设备",
        "station": "未记录工位",
        "fixture": "未记录治具",
        "fixture_unit": "未记录单元",
        "program": "未记录程序",
    }
    assert group["label"] == "未记录型号 · 未记录工位 · 未记录单元 · 未记录程序"
    assert group["reasons"] == {"未记录失败步骤": 1}


def test_failure_multidim_validation_errors(client, seeded_master):
    """非法维度、空维度、非法值、非法时间与全局单位参数均返回 400。"""
    _seed_report(client, "VAL-01", device_code="TEST-01")

    no_dimensions = _post_multidim(client, [])
    assert no_dimensions.status_code == 400
    assert "至少选择一个分析维度" in no_dimensions.json()["detail"]

    invalid_dimension = _post_multidim(client, ["component", "tray"])
    assert invalid_dimension.status_code == 400
    assert "不支持的分析维度" in invalid_dimension.json()["detail"]

    duplicate_dimension = _post_multidim(client, ["device", "device"])
    assert duplicate_dimension.status_code == 400
    assert "不能重复" in duplicate_dimension.json()["detail"]

    invalid_value = _post_multidim(client, ["device"], values={"device": ["NO-DEVICE"]})
    assert invalid_value.status_code == 400
    assert "筛选值不存在" in invalid_value.json()["detail"]

    unselected_value_dimension = _post_multidim(
        client,
        ["device"],
        values={"fixture": ["F1"]},
    )
    assert unselected_value_dimension.status_code == 400
    assert "已选分析维度" in unselected_value_dimension.json()["detail"]

    invalid_time = client.post(
        "/api/ui/dashboard/statistics/multidim",
        json={
            "start": "2026-12-29T11:00",
            "end": "2026-12-29T09:00",
            "dimensions": ["device"],
        },
    )
    assert invalid_time.status_code == 400
    assert "结束时间不能早于开始时间" in invalid_time.json()["detail"]

    invalid_unit = _post_multidim(client, ["device"], unit="line")
    assert invalid_unit.status_code == 400
    assert "统计单位" in invalid_unit.json()["detail"]
