"""工位操作台批量端点：解锁、工件解绑、工件下线、载具解绑。"""

from __future__ import annotations

import pytest

from tests.helpers import push_result


@pytest.fixture()
def workbench_ready(client, isolated):
    """演示主数据 + 清空默认载具占用，保证 T02001 可入站。"""
    from py_server import seed

    seed.seed(reset=True, with_demo=False)
    prepared = client.post(
        "/api/ui/workbench/tray-unbind",
        json={"traycode": "T02001", "operator": "批量测试员", "confirmed": True},
    )
    assert prepared.status_code in {200, 404}, prepared.text
    return client


def _inbound(client, barcodes, traycode="T02001"):
    response = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "step_no": "1",
            "traycode": traycode,
            "barcodes": barcodes,
            "operator": "批量测试员",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_unlock_batch_partial_failure_and_cleaned_keys(workbench_ready):
    client = workbench_ready
    push_result(client, "W2", "TEST-01", result="FAIL")

    response = client.post(
        "/api/ui/unlock/batch",
        json={
            "workpieces": [" W2 ", "W-UNKNOWN"],
            "operator": "批量测试员",
            "reason": "批量返修复测",
            "confirmed": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert body["success"] == 1
    assert body["failed"] == 1
    assert [item["key"] for item in body["results"]] == ["W2", "W-UNKNOWN"]
    first, second = body["results"]
    assert first["ok"] is True
    assert first["data"]["locked"] is False
    assert second["ok"] is False
    assert "不存在" in second["error"] or "未处于锁定状态" in second["error"]

    logs = client.get("/api/ui/unlock-logs").json()
    assert len(logs) == 1
    assert logs[0]["workpiece"] == "W2"
    assert logs[0]["operator"] == "批量测试员"


def test_unlock_batch_requires_confirm(workbench_ready):
    client = workbench_ready
    push_result(client, "W2", "TEST-01", result="FAIL")
    response = client.post(
        "/api/ui/unlock/batch",
        json={
            "workpieces": ["W2"],
            "operator": "批量测试员",
            "reason": "未确认批量解锁",
            "confirmed": False,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1 and body["success"] == 0 and body["failed"] == 1
    assert body["results"][0]["key"] == "W2"
    assert "确认" in body["results"][0]["error"]


def test_unlock_batch_rejects_empty_and_over_limit(workbench_ready):
    client = workbench_ready
    empty = client.post(
        "/api/ui/unlock/batch",
        json={"workpieces": [], "operator": "批量测试员", "reason": "空列表", "confirmed": True},
    )
    assert empty.status_code == 400
    assert "不能为空" in empty.json()["detail"]

    over = client.post(
        "/api/ui/unlock/batch",
        json={
            "workpieces": [f"W-{index:04d}" for index in range(501)],
            "operator": "批量测试员",
            "reason": "超上限",
            "confirmed": True,
        },
    )
    assert over.status_code == 400
    assert "批量操作最多支持 500 条" in over.json()["detail"]


def test_workpiece_release_batch_partial_failure(workbench_ready):
    client = workbench_ready
    barcodes = ["REL-B1", "REL-B2"]
    _inbound(client, barcodes)

    response = client.post(
        "/api/ui/workbench/workpiece-release/batch",
        json={"barcodes": [barcodes[0], "REL-UNKNOWN"], "operator": "批量测试员", "confirmed": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2 and body["success"] == 1 and body["failed"] == 1
    results = {item["key"]: item for item in body["results"]}
    assert results[barcodes[0]]["ok"] is True
    assert results[barcodes[0]]["data"]["traycode"] == "T02001"
    assert results["REL-UNKNOWN"]["ok"] is False
    assert "不在制" in results["REL-UNKNOWN"]["error"]

    active = client.get(
        "/api/ui/product/active-products", params={"barcode": barcodes[0]}
    ).json()
    assert active == []


def test_workpiece_downline_batch_removes_active(workbench_ready):
    client = workbench_ready
    barcodes = ["DOWN-B1", "DOWN-B2"]
    _inbound(client, barcodes)

    response = client.post(
        "/api/ui/workbench/workpiece-downline/batch",
        json={"barcodes": barcodes + ["DOWN-UNKNOWN"], "operator": "批量测试员", "confirmed": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 3 and body["success"] == 2 and body["failed"] == 1
    results = {item["key"]: item for item in body["results"]}
    for barcode in barcodes:
        assert results[barcode]["ok"] is True
        assert results[barcode]["data"]["count"] == 1
    assert results["DOWN-UNKNOWN"]["ok"] is False

    remaining = client.get("/api/ui/product/active-products").json()
    assert not [row for row in remaining if row["barcode"] in barcodes]


def test_tray_unbind_batch_partial_failure(workbench_ready):
    client = workbench_ready
    barcodes = [f"TRAY-B-{index}" for index in range(1, 4)]
    _inbound(client, barcodes)

    response = client.post(
        "/api/ui/workbench/tray-unbind/batch",
        json={"traycodes": ["T02001", "TRAY-UNKNOWN"], "operator": "批量测试员", "confirmed": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2 and body["success"] == 1 and body["failed"] == 1
    results = {item["key"]: item for item in body["results"]}
    assert results["T02001"]["ok"] is True
    assert results["T02001"]["data"]["count"] == 3
    assert results["TRAY-UNKNOWN"]["ok"] is False
    assert "未绑定产品" in results["TRAY-UNKNOWN"]["error"]

    remaining = client.get(
        "/api/ui/product/flow-overview", params={"tray_code": "T02001"}
    ).json()
    assert remaining == []


@pytest.mark.parametrize(
    ("path", "payload_key"),
    [
        ("/api/ui/workbench/workpiece-release/batch", "barcodes"),
        ("/api/ui/workbench/workpiece-downline/batch", "barcodes"),
        ("/api/ui/workbench/tray-unbind/batch", "traycodes"),
        ("/api/ui/unlock/batch", "workpieces"),
    ],
)
def test_batch_endpoints_reject_empty_and_over_limit(client, isolated, path, payload_key):
    empty = client.post(
        path,
        json={payload_key: [], "operator": "批量测试员", "confirmed": True, "reason": "x"},
    )
    assert empty.status_code == 400
    assert "不能为空" in empty.json()["detail"]

    over = client.post(
        path,
        json={payload_key: [f"K-{index}" for index in range(501)], "operator": "批量测试员", "confirmed": True, "reason": "x"},
    )
    assert over.status_code == 400
    assert "批量操作最多支持 500 条" in over.json()["detail"]