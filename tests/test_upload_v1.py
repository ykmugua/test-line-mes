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
        "programname": "TEST_MAIN",
        "programversion": "v1.2.0",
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
