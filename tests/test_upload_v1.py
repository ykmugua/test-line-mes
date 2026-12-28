"""MES V1.3 整单上传接口测试。"""

from __future__ import annotations

import pytest

from py_server.repositories import report_details_store, station_repo


def _payload(*, barcode="SN-V1-001", result="FAIL", step="S1", item="温度", testexecutetime="2025/4/22 13:55:35.123"):
    passed = result == "PASS"
    return {
        "barcode": barcode,
        "componentcode": "P-1001",
        "devicecode": "TEST-01",
        "stationunit": "0",
        "fixturecode": "F-NBA-1",
        "fixtureunit": "0",
        "programcode": "1",
        "programversion": "v1.2.0",
        "programplanname": "MAIN-PLAN",
        "testexecutetime": testexecutetime,
        "testlongtime": "00:00:06.300",
        "result": 1 if passed else 0,
        "isfinalreport": 1,
        "details": [
            {
                "TestItem": item,
                "TestStep": step,
                "StandardValue": "1.10",
                "UpperValue": "1.20",
                "LowerValue": "0.90",
                "MeasureValue": "1.22" if result == "FAIL" else "1.12",
                "TestResult": 1 if passed else 0,
                "TestBeginTime": "13:55:35.123",
                "TestEndTime": "13:55:41.423",
            }
        ],
    }


def test_v1_upload_success_and_envelope(client, seeded_master):
    response = client.post("/api/v1/test-results", json=_payload())
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"success", "code", "message", "data"}
    assert body["success"] is True
    assert body["code"] == "200"
    assert body["message"] == "测试报告上传成功"
    assert body["data"] is None


def test_v1_upload_without_custom_headers(client, seeded_master):
    response = client.post("/api/v1/test-results", json=_payload())
    body = response.json()
    assert body["success"] is True
    assert body["code"] == "200"


def test_v1_upload_rejects_duplicate_business_key(client, seeded_master):
    first = client.post("/api/v1/test-results", json=_payload()).json()
    second = client.post("/api/v1/test-results", json=_payload()).json()
    assert first["code"] == "200"
    assert second["success"] is False
    assert second["code"] == "400"
    assert second["message"] == "测试报告上传失败：测试报告重复"
    assert second["data"] is None


def test_v1_upload_updates_station_summary(client, seeded_master):
    client.post("/api/v1/test-results", json=_payload(result="FAIL"))
    summary = station_repo.get_by_device("TEST-01")
    assert summary is not None
    assert summary["status"] == "失败"
    assert summary["barcode"] == "SN-V1-001"
    assert summary["total"] >= 1
    assert summary["fail"] >= 1
    fails = station_repo.list_fail_details("TEST-01")
    assert any(f["test_item"] == "温度" for f in fails)


def test_v1_upload_retest_counts_as_retest_pass(client, seeded_master):
    client.post(
        "/api/v1/test-results",
        json=_payload(result="FAIL", step="S1", item="首次温度"),
    )
    response = client.post(
        "/api/v1/test-results",
        json=_payload(result="PASS", step="S2", item="复测温度", testexecutetime="2025/4/22 14:05:35.123"),
    )
    assert response.json()["success"] is True
    summary = station_repo.get_by_device("TEST-01")
    assert summary["total"] >= 2
    assert summary["retest_pass"] == 1


def test_v1_upload_master_detail_history(client, seeded_master):
    """上传后产品查询历史应返回整单结构（顶层字段 + details 列表）。"""
    response = client.post("/api/v1/test-results", json=_payload())
    assert response.json()["code"] == "200"
    history = client.get("/api/ui/product/workpiece/SN-V1-001/history").json()["tests"]
    assert history, "历史不应为空"
    report = history[0]
    assert "details" in report, "应返回 V1.3 整单格式"
    assert report["device_code"] == "TEST-01"
    assert report["componentcode"] == "P-1001"
    assert report["testexecutetime"] == "2025/4/22 13:55:35.123"
    assert report["barcode"] == "SN-V1-001"
    assert report["result"] == 0
    assert len(report["details"]) == 1
    assert report["details"][0]["LowerValue"] == "0.90"
    assert report["details"][0]["TestResult"] == 0


def test_v1_upload_writes_overview(client, seeded_master):
    response = client.post("/api/v1/test-results", json=_payload())
    assert response.json()["code"] == "200"
    overview = report_details_store.list_reports("SN-V1-001")
    assert overview
    row = overview[0]
    assert row["IsFinalReport"] == 1
    assert row["FailCount"] == 1
    assert row["FailTestSteps"] == '["S1"]'
    assert len(row["details"]) == 1
    assert row["details"][0]["TestStep"] == "S1"
def test_v1_upload_not_blocked_by_disabled_device_station_fixture_and_testunit(client, seeded_master):
    disabled_device = client.patch(
        "/api/ui/master/devices/enabled",
        json={"record_id": "TEST-01", "enabled": False},
    )
    assert disabled_device.status_code == 200, disabled_device.text
    disabled_station = client.patch(
        "/api/ui/stations/TEST-01/0/enabled",
        json={"enabled": False},
    )
    assert disabled_station.status_code == 200, disabled_station.text
    disabled_fixture = client.patch(
        "/api/ui/master/fixtures/enabled",
        json={"record_id": "F-NBA-1", "enabled": False},
    )
    assert disabled_fixture.status_code == 200, disabled_fixture.text
    disabled_testunit = client.patch(
        "/api/ui/fixtures/F-NBA-1/testunits/0/enabled",
        json={"enabled": False},
    )
    assert disabled_testunit.status_code == 200, disabled_testunit.text

    response = client.post("/api/v1/test-results", json=_payload())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True, body

def test_v1_upload_increments_fixture_testunit_usage_once(client, seeded_master):
    first = _payload(result="FAIL")
    first["isfinalreport"] = 0
    first_response = client.post("/api/v1/test-results", json=first)
    assert first_response.status_code == 200, first_response.text
    assert first_response.json()["success"] is True

    duplicate_response = client.post("/api/v1/test-results", json=first)
    assert duplicate_response.status_code == 200
    assert duplicate_response.json()["success"] is False

    second = _payload(result="PASS", testexecutetime="2025/4/22 13:55:36.123")
    second["isfinalreport"] = 0
    second["details"][0]["TestResult"] = 1
    second_response = client.post("/api/v1/test-results", json=second)
    assert second_response.status_code == 200, second_response.text
    assert second_response.json()["success"] is True

    master = client.get("/api/ui/master").json()
    fixture = next(item for item in master["fixtures"] if item["fixture_code"] == "F-NBA-1")
    unit1 = next(item for item in fixture["testunit_states"] if item["fixture_unit_no"] == 0)
    unit2 = next(item for item in fixture["testunit_states"] if item["fixture_unit_no"] == 1)
    assert unit1["usage_count"] == 2
    assert unit1["max_usage_count"] is None
    assert unit2["usage_count"] == 0


@pytest.mark.parametrize(
    "target,legacy_value",
    [
        ("result", "PASS"),
        ("isfinalreport", "true"),
        ("detail", "true"),
    ],
)
def test_v1_upload_rejects_legacy_text_result_values(client, seeded_master, target, legacy_value):
    payload = _payload()
    if target == "detail":
        payload["details"][0]["TestResult"] = legacy_value
    else:
        payload[target] = legacy_value

    response = client.post("/api/v1/test-results", json=payload)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "target,value",
    [
        ("result", 2),
        ("isfinalreport", 2),
        ("detail", 2),
    ],
)
def test_v1_upload_rejects_out_of_range_integer_result_values(client, seeded_master, target, value):
    payload = _payload()
    if target == "detail":
        payload["details"][0]["TestResult"] = value
    else:
        payload[target] = value

    response = client.post("/api/v1/test-results", json=payload)

    assert response.status_code == 200
    assert response.json()["success"] is False
    assert response.json()["code"] == "400"


def _record_by_barcode(barcode):
    records = report_details_store.list_records(barcode=barcode)
    assert records
    return records[0]


def test_v1_upload_writes_six_program_fields_with_plan(client, seeded_master):
    response = client.post("/api/v1/test-results", json=_payload())
    assert response.status_code == 200, response.text
    assert response.json()["code"] == "200"
    record = _record_by_barcode("SN-V1-001")
    assert record["program_code"] == "1"
    assert record["program_version"] == "v1.2.0"
    assert record["program_plan_name"] == "MAIN-PLAN"
    assert record["program_id"] is not None
    assert record["program_version_id"] is not None
    assert record["program_plan_id"] is not None
    assert record.get("program_name") in (None, "")


def test_v1_upload_program_without_plan(client, seeded_master):
    payload = _payload(barcode="SN-V1-PLAN-0")
    payload["programplanname"] = "/"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["code"] == "200"
    record = _record_by_barcode("SN-V1-PLAN-0")
    assert record["program_code"] == "1"
    assert record["program_plan_id"] is None
    assert record["program_plan_name"] == "/"


def test_v1_upload_no_program_writes_slash_snapshots(client, seeded_master):
    payload = _payload(barcode="SN-V1-NOPROG")
    payload["programcode"] = "/"
    payload["programversion"] = "/"
    payload["programplanname"] = "/"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["code"] == "200"
    record = _record_by_barcode("SN-V1-NOPROG")
    assert record["program_id"] is None
    assert record["program_version_id"] is None
    assert record["program_plan_id"] is None
    assert record["program_code"] == "/"
    assert record["program_version"] == "/"
    assert record["program_plan_name"] == "/"


def test_v1_upload_unknown_program_code_returns_400(client, seeded_master):
    payload = _payload()
    payload["programcode"] = "NO_SUCH_PROGRAM"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200
    assert response.json()["code"] == "400"


def test_v1_upload_unknown_program_version_returns_400(client, seeded_master):
    payload = _payload()
    payload["programversion"] = "v9.9.9"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200
    assert response.json()["code"] == "400"


def test_v1_upload_unknown_program_plan_returns_400(client, seeded_master):
    payload = _payload()
    payload["programplanname"] = "NO_SUCH_PLAN"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200
    assert response.json()["code"] == "400"


def test_v1_upload_mixed_slash_combination_rejected(client, seeded_master):
    payload = _payload()
    payload["programcode"] = "/"
    payload["programversion"] = "/"
    payload["programplanname"] = "MAIN-PLAN"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200
    assert response.json()["code"] == "400"


def test_v1_upload_no_program_requires_slash_version(client, seeded_master):
    payload = _payload()
    payload["programcode"] = "/"
    payload["programversion"] = "v1.2.0"
    payload["programplanname"] = "/"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200
    assert response.json()["code"] == "400"


def test_v1_upload_missing_program_field_returns_422(client, seeded_master):
    payload = _payload()
    payload.pop("programplanname")
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 422


def test_v1_upload_empty_program_field_returns_422(client, seeded_master):
    for field in ("programcode", "programversion", "programplanname"):
        payload = _payload()
        payload[field] = ""
        response = client.post("/api/v1/test-results", json=payload)
        assert response.status_code == 422, field


def test_v1_upload_unknown_extra_field_returns_422(client, seeded_master):
    payload = _payload()
    payload["unknownfield"] = "x"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 422


def test_v1_upload_legacy_programname_rejected(client, seeded_master):
    payload = _payload()
    payload.pop("programcode")
    payload["programname"] = "TEST_MAIN"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 422


def test_v1_upload_program_not_validated_against_step_binding(client, seeded_master):
    """上报程序与工序组件绑定不一致也应入库成功。"""
    payload = _payload(barcode="SN-V1-UNBIND")
    payload["programcode"] = "2"
    payload["programversion"] = "v2.0.1"
    payload["programplanname"] = "FUNC-PLAN"
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["code"] == "200"
    record = _record_by_barcode("SN-V1-UNBIND")
    assert record["program_code"] == "2"
    assert record["program_plan_name"] == "FUNC-PLAN"


def _raw_test_no(barcode):
    from sqlalchemy import text
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        row = conn.execute(
            text("SELECT test_no FROM test_records WHERE barcode = :b ORDER BY id DESC LIMIT 1"),
            {"b": barcode},
        ).fetchone()
    return None if row is None else row["test_no"]


def test_v1_upload_test_no_new_format(client, seeded_master):
    client.post("/api/v1/test-results", json=_payload())
    assert _raw_test_no("SN-V1-001") == "SN-V1-001|TEST-01|2025/4/22 13:55:35.123"


def test_v1_upload_rejects_same_key_different_testlongtime(client, seeded_master):
    first = client.post("/api/v1/test-results", json=_payload()).json()
    assert first["code"] == "200"
    payload = _payload()
    payload["testlongtime"] = "00:01:30.000"
    second = client.post("/api/v1/test-results", json=payload).json()
    assert second["success"] is False
    assert second["code"] == "400"
    assert second["message"] == "测试报告上传失败：测试报告重复"
    assert second["data"] is None
    assert _raw_test_no("SN-V1-001") is not None


def test_v1_upload_rejects_same_key_different_details_and_program(client, seeded_master):
    client.post("/api/v1/test-results", json=_payload())
    payload = _payload(result="PASS", step="S9", item="别的项目")
    payload["programcode"] = "2"
    payload["programversion"] = "v2.0.1"
    payload["programplanname"] = "FUNC-PLAN"
    payload["isfinalreport"] = 0
    response = client.post("/api/v1/test-results", json=payload).json()
    assert response["success"] is False
    assert response["code"] == "400"
    assert response["message"] == "测试报告上传失败：测试报告重复"


def test_v1_upload_different_barcode_device_or_time_succeed(client, seeded_master):
    assert client.post("/api/v1/test-results", json=_payload()).json()["success"] is True
    assert client.post("/api/v1/test-results", json=_payload(barcode="SN-V1-002")).json()["success"] is True
    # TEST-01B 与 TEST-01 同工艺、同治具模型（NB-A），构成不同 devicecode 的成功用例。
    other_device = _payload(barcode="SN-V1-003")
    other_device["devicecode"] = "TEST-01B"
    assert client.post("/api/v1/test-results", json=other_device).json()["success"] is True
    assert client.post(
        "/api/v1/test-results",
        json=_payload(barcode="SN-V1-004", testexecutetime="2025/4/22 15:00:00.000"),
    ).json()["success"] is True
    from sqlalchemy import text
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        count = conn.execute(text("SELECT COUNT(*) AS c FROM test_records WHERE barcode LIKE 'SN-V1-0%'")).fetchone()["c"]
    assert count == 4


def test_v1_upload_rejects_same_key_different_stationunit(client, seeded_master):
    """新幂等键不含 stationunit：同条码同设备同时间不同工位号也判重复。"""
    client.post("/api/v1/test-results", json=_payload())
    payload = _payload()
    payload["stationunit"] = "1"
    response = client.post("/api/v1/test-results", json=payload).json()
    assert response["success"] is False
    assert response["code"] == "400"
    assert response["message"] == "测试报告上传失败：测试报告重复"


def test_v1_upload_legacy_test_no_not_rewritten(client, seeded_master):
    """旧格式 test_no 不回填：新上传不受旧记录影响，旧记录保持原样。"""
    from sqlalchemy import text
    from py_server.repositories.base import with_conn

    # 先造一条旧格式 test_no（模拟旧数据），其字段与新上传键不同。
    client.post("/api/v1/test-results", json=_payload())
    old_no = _raw_test_no("SN-V1-001")
    with with_conn() as conn:
        conn.execute(text("UPDATE test_records SET test_no = 'OLD-FORMAT-0001' WHERE barcode = 'SN-V1-001'"))
    # 同条码同设备同时间再上传：新语义下新键不存在，应成功写入第二条。
    response = client.post("/api/v1/test-results", json=_payload()).json()
    assert response["success"] is True
    with with_conn() as conn:
        rows = conn.execute(
            text("SELECT test_no FROM test_records WHERE barcode = 'SN-V1-001' ORDER BY id"),
        ).fetchall()
    assert [r["test_no"] for r in rows] == ["OLD-FORMAT-0001", "SN-V1-001|TEST-01|2025/4/22 13:55:35.123"]
