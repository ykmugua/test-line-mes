"""工位操作台：产品倒查工艺、批量入站、载具解绑。"""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import text

from py_server import seed, services
from tests.helpers import push_result
from py_server.repositories import active_product_repo, product_flow_store



@pytest.fixture()
def workbench_seeded(isolated):
    seed.seed(reset=True, with_demo=False)
    return isolated


def _v1_result_payload(
    *,
    barcode: str,
    traycode: str,
    result: str,
    is_final: bool,
    station: str = "TEST-03",
    step_no: str = "3",
) -> dict:
    fixture_by_station = {
        "TEST-01": "F-NBA-1",
        "TEST-01B": "F-NBA-1",
        "TEST-02": "F-NBB-1",
        "TEST-03": "F-NBC-1",
    }
    return {
        "barcode": barcode,
        "componentcode": "P-1001",
        "devicecode": station,
        "stationunit": "0",
        "fixturecode": fixture_by_station[station],
        "fixtureunit": "0",
        "programcode": "1",
        "programversion": "v1.2.0",
        "programplanname": "MAIN-PLAN",
        "testexecutetime": "2026/11/21 16:20:00.000",
        "testlongtime": "00:00:01.000",
        "result": 1 if result == "PASS" else 0,
        "isfinalreport": 1 if is_final else 0,
        "details": [
            {
                "TestItem": "终态自动解绑测试",
        "TestStep": f"S{step_no}_01",
                "StandardValue": "1.00",
                "UpperValue": "1.10",
                "LowerValue": "0.90",
                "MeasureValue": "1.00",
                "TestResult": 1 if result == "PASS" else 0,
                "TestBeginTime": "16:20:00.000",
                "TestEndTime": "16:20:01.000",
            }
        ],
    }


def _post_v1_result(
    client,
    *,
    barcode: str,
    traycode: str,
    result: str,
    is_final: bool,
    station: str = "TEST-03",
    step_no: str = "3",
) -> dict:
    response = client.post(
        "/api/v1/test-results",
        json=_v1_result_payload(
            barcode=barcode,
            traycode=traycode,
            result=result,
            is_final=is_final,
            station=station,
            step_no=step_no,
        ),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "200", body
    return body


def test_final_report_advances_to_next_step_and_refreshes_next_step(client, workbench_seeded):
    barcode = "ADVANCE-001"
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": [barcode],
            "operator": "工序推进测试员",
        },
    )
    assert inbound.status_code == 200, inbound.text
    _post_v1_result(
        client,
        barcode=barcode,
        traycode="T02001",
        result="PASS",
        is_final=True,
        station="TEST-01",
        step_no="1",
    )
    active = active_product_repo.list_active(barcode=barcode)
    assert active and active[0]["current_step"] == "2"
    assert active[0]["next_step"] == "3"


def test_unlock_keeps_finished_active_product(client, workbench_seeded):
    barcode = "UNLOCK-NOT-ACTIVE-001"
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "3",
            "traycode": "T02003",
            "barcodes": [barcode],
            "operator": "解锁测试员",
        },
    )
    assert inbound.status_code == 200, inbound.text
    _post_v1_result(
        client,
        barcode=barcode,
        traycode="T02003",
        result="FAIL",
        is_final=True,
        station="TEST-03",
        step_no="3",
    )
    # 新版设计：FAIL 只锁定质量状态，不自动删除在制位置。
    assert active_product_repo.get_active(barcode) is not None

    services.unlock_workpiece(
        barcode,
        "解锁测试员",
        "返修确认",
        True,
        target_step="3",
        note="返修确认",
    )
    assert active_product_repo.get_active(barcode) is not None

    reinbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "3",
            "traycode": "T02003",
            "barcodes": [barcode],
            "operator": "解锁测试员",
        },
    )
    assert reinbound.status_code == 409
    assert active_product_repo.get_active(barcode)["current_step"] == "3"


def test_workbench_inbound_and_tray_unbind_roundtrip(client, workbench_seeded):
    recipe = client.get("/api/ui/workbench/recipe", params={"product": "P-1001"})
    assert recipe.status_code == 200
    body = recipe.json()
    assert body["process"]["process_code"] == "PROC-001"
    assert body["first_step"] == "1"
    assert "TM-A" in body["tray_models"]
    assert [step["step_no"] for step in body["steps"]] == ["1", "2", "3"]
    assert body["steps"][0]["tray_models"] == ["TM-A"]
    assert body["steps"][2]["tray_models"] == ["TM-B"]

    prepared = client.post(
        "/api/ui/workbench/tray-unbind",
        json={
            "traycode": "T02001",
            "operator": "工位测试员",
            "confirmed": True,
        },
    )
    # 演示数据是否占用该载具由初始化流程决定；先确保它处于可入站状态。
    assert prepared.status_code in {200, 404}, prepared.text

    barcodes = [f"WB-{index:04d}" for index in range(1, 21)]
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": barcodes,
            "operator": "工位测试员",
        },
    )
    assert inbound.status_code == 200, inbound.text
    assert inbound.json()["count"] == 20
    assert inbound.json()["current_step"] == "1"

    overview = client.get(
        "/api/ui/product/flow-overview",
        params={"tray_code": "T02001"},
    ).json()
    assert len(overview) == 20
    assert {row["componentcode"] for row in overview} == {"P-1001"}
    assert {row["board_status"] for row in overview} == {"normal"}
    assert {row["current_step"] for row in overview} == {"1"}

    detail = client.get(f"/api/ui/product/workpiece/{barcodes[0]}/detail")
    assert detail.status_code == 200
    assert detail.json()["product"] == "P-1001"
    assert detail.json()["status"] == "PENDING"

    occupied = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": [f"WB-OCCUPIED-{index:02d}" for index in range(1, 21)],
            "operator": "工位测试员",
        },
    )
    assert occupied.status_code in {200, 409}
    if occupied.status_code == 409:
        assert "仓位" in occupied.json()["detail"] or "解除载具绑定" in occupied.json()["detail"]

    rejected = client.post(
        "/api/ui/workbench/tray-unbind",
        json={
            "traycode": "T02001",
            "operator": "工位测试员",
            "confirmed": False,
        },
    )
    assert rejected.status_code == 400

    unbound = client.post(
        "/api/ui/workbench/tray-unbind",
        json={
            "traycode": "T02001",
            "operator": "工位测试员",
            "confirmed": True,
        },
    )
    assert unbound.status_code == 200, unbound.text
    assert unbound.json()["count"] == 20

    remaining = client.get(
        "/api/ui/product/flow-overview",
        params={"tray_code": "T02001"},
    ).json()
    assert remaining == []
    rows = client.get("/api/ui/product/flow-overview").json()
    retained = [row for row in rows if row["barcode"] in barcodes]
    assert len(retained) == len(barcodes)
    assert {row["traycode"] for row in retained} == {""}

    from py_server.repositories import product_flow_store

    history = product_flow_store.list_flow(barcodes[0])
    assert any(
        row["note"] == "手动入站" and row["operator"] == "工位测试员"
        for row in history
    )

    reused = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": [barcodes[0]],
            "operator": "工位测试员",
        },
    )
    assert reused.status_code == 200, reused.text


def test_workbench_workpiece_release_frees_slot_for_refill(client, workbench_seeded):
    client.post(
        "/api/ui/workbench/tray-unbind",
        json={"traycode": "T02001", "operator": "工位测试员", "confirmed": True},
    )
    barcodes = ["REL-001", "REL-002"]
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": barcodes,
            "operator": "工位测试员",
        },
    )
    assert inbound.status_code == 200, inbound.text

    before = client.get(
        "/api/ui/product/active-products",
        params={"traycode": "T02001"},
    ).json()
    released_row = next(row for row in before if row["barcode"] == "REL-001")
    released_slot = str(released_row["tray_slot"])
    assert len(before) == 2

    rejected = client.post(
        "/api/ui/workbench/workpiece-release",
        json={"barcode": "REL-001", "operator": "工位测试员", "confirmed": False},
    )
    assert rejected.status_code == 400

    missing = client.post(
        "/api/ui/workbench/workpiece-release",
        json={"barcode": "NO-SUCH-WORKPIECE", "operator": "工位测试员", "confirmed": True},
    )
    assert missing.status_code == 404

    released = client.post(
        "/api/ui/workbench/workpiece-release",
        json={"barcode": "REL-001", "operator": "工位测试员", "confirmed": True},
    )
    assert released.status_code == 200, released.text
    assert released.json()["released"] is True
    assert released.json()["traycode"] == "T02001"
    assert str(released.json()["tray_slot"]) == released_slot

    after_release = client.get(
        "/api/ui/product/active-products",
        params={"traycode": "T02001"},
    ).json()
    assert {row["barcode"] for row in after_release} == {"REL-002"}

    flow = client.get(
        "/api/ui/product/flow-details",
        params={"barcode": "REL-001"},
    ).json()
    assert any(
        row["event_type"] == "OFFLINE" and row["note"] == "工件释放"
        for row in flow
    )

    refill = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "tray_slots": [released_slot],
            "barcodes": ["REL-NEW-001"],
            "operator": "工位测试员",
        },
    )
    assert refill.status_code == 200, refill.text
    refilled = client.get(
        "/api/ui/product/active-products",
        params={"traycode": "T02001"},
    ).json()
    assert {row["barcode"] for row in refilled} == {"REL-002", "REL-NEW-001"}
    new_row = next(row for row in refilled if row["barcode"] == "REL-NEW-001")
    assert str(new_row["tray_slot"]) == released_slot


def test_delete_inbound_releases_barcode_but_keeps_test_data(client, seeded):
    barcode = "SN202611180001"
    before = client.get("/api/ui/product/report-query", params={"barcode": barcode}).json()
    assert before

    assert client.delete("/api/ui/product/flow", params={"barcode": barcode}).status_code == 200
    retained = client.get("/api/ui/product/flow-overview", params={"barcode": barcode}).json()
    assert retained and retained[0]["traycode"] == ""
    assert product_flow_store.list_overview(barcode=barcode)

    after = client.get("/api/ui/product/report-query", params={"barcode": barcode}).json()
    assert len(after) == len(before)

    client.post(
        "/api/ui/workbench/tray-unbind",
        json={"traycode": "T02001", "operator": "工位测试员", "confirmed": True},
    )
    reused = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": [barcode],
            "operator": "工位测试员",
        },
    )
    assert reused.status_code == 200, reused.text


def test_delete_tray_flow_releases_all_barcodes(client, workbench_seeded):
    client.post(
        "/api/ui/workbench/tray-unbind",
        json={"traycode": "T02001", "operator": "工位测试员", "confirmed": True},
    )
    barcodes = ["WB-DELETE-001", "WB-DELETE-002"]
    assert client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": barcodes,
            "operator": "工位测试员",
        },
    ).status_code == 200
    assert client.delete("/api/ui/product/tray-flow", params={"traycode": "T02001"}).status_code == 200
    assert client.get("/api/ui/product/flow-overview", params={"tray_code": "T02001"}).json() == []
    retained = [
        row for row in client.get("/api/ui/product/flow-overview").json()
        if row["barcode"] in barcodes
    ]
    assert len(retained) == 2
    assert {row["traycode"] for row in retained} == {""}
    assert all(product_flow_store.list_flow(row["barcode"]) for row in retained)
    assert client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": barcodes,
            "operator": "工位测试员",
        },
    ).status_code == 200


def test_workbench_inbound_rejects_more_than_tray_capacity(client, workbench_seeded):
    prepared = client.post(
        "/api/ui/workbench/tray-unbind",
        json={
            "traycode": "T02001",
            "operator": "工位测试员",
            "confirmed": True,
        },
    )
    assert prepared.status_code in {200, 404}, prepared.text
    response = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": [f"OVER-{index:02d}" for index in range(1, 22)],
            "operator": "工位测试员",
        },
    )
    assert response.status_code == 400
    assert "最多可填写 20" in response.json()["detail"]


def test_workbench_inbound_checks_tray_against_selected_step(
    client, workbench_seeded
):
    response = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "3",
            "traycode": "T02001",
            "barcodes": ["STEP-TRAY-0001"],
            "operator": "工位测试员",
        },
    )
    assert response.status_code == 400
    assert "产品 P-1001、工序 3" in response.json()["detail"]


def test_workbench_tray_delete_api_removes_entire_tray_status(
    client, workbench_seeded
):
    barcodes = ["TAG-DELETE-0001", "TAG-DELETE-0002"]
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": barcodes,
            "operator": "入线状态测试员",
        },
    )
    assert inbound.status_code == 200, inbound.text
    overview = client.get("/api/ui/product/flow-overview").json()
    affected = [row for row in overview if row["barcode"] in barcodes]
    flow_barcodes = [row["barcode"] for row in affected]

    deleted = client.delete(
        "/api/ui/product/tray-flow",
        params={"traycode": "T02001"},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["count"] == 2
    assert set(deleted.json()["barcodes"]) == set(barcodes)
    assert product_flow_store.list_overview(traycode="T02001") == []
    assert all(product_flow_store.list_flow(barcode) for barcode in flow_barcodes)

    retained = [
        row for row in client.get("/api/ui/product/flow-overview").json()
        if row["barcode"] in barcodes
    ]
    assert len(retained) == 2
    assert {row["traycode"] for row in retained} == {""}

    # 只结束当前在制状态；产品查询与流转历史保持不变。
    detail = client.get(f"/api/ui/product/workpiece/{barcodes[0]}/detail")
    assert detail.status_code == 200


@pytest.mark.parametrize(
    ("result", "is_final", "expected_status"),
    [
        ("PASS", True, "final"),
        ("FAIL", True, "lock"),
    ],
)
def test_terminal_result_keeps_only_reported_workpiece_status(
    client,
    workbench_seeded,
    result,
    is_final,
    expected_status,
):
    barcodes = [
        f"AUTO-{expected_status.upper()}-0001",
        f"AUTO-{expected_status.upper()}-0002",
    ]
    inbound = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "3",
            "traycode": "T02003",
            "barcodes": barcodes,
            "operator": "自动解绑测试员",
        },
    )
    assert inbound.status_code == 200, inbound.text

    _post_v1_result(
        client,
        barcode=barcodes[0],
        traycode="T02003",
        result=result,
        is_final=is_final,
        station="TEST-03",
        step_no="3",
    )

    overview = client.get(
        "/api/ui/product/flow-overview",
        params={"componentcode": "P-1001"},
    ).json()
    affected = [row for row in overview if row["barcode"] in barcodes]
    released = next(
        row for row in affected if row["barcode"] == barcodes[0]
    )
    retained = next(
        row for row in affected if row["barcode"] == barcodes[1]
    )
    assert released["board_status"] == expected_status
    assert released["traycode"] == "T02003"
    assert retained["traycode"] == "T02003"
    active_barcodes = {row["barcode"] for row in client.get("/api/ui/product/active-products").json()}
    assert barcodes[0] in active_barcodes
    assert barcodes[1] in active_barcodes

    flow = client.get(
        "/api/ui/product/flow-details",
        params={"barcode": affected[0]["barcode"]},
    ).json()
    trigger = next(row for row in affected if row["barcode"] == barcodes[0])
    trigger_flow = client.get(
        "/api/ui/product/flow-details",
        params={"barcode": trigger["barcode"]},
    ).json()
    assert any(
            row["device_code"] == "TEST-03" and row["note"] in {"test pass", "test fail"}
        for row in trigger_flow
    )
    assert all(row["device_code"] != "工件释放" for row in trigger_flow)
    assert all(row["device_code"] != "托盘解绑" for row in trigger_flow)
    assert all(row["device_code"] != "托盘解绑" for row in flow)


