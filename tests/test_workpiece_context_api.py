"""设备端在制工件上下文只读查询接口测试。"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from py_server.services import feature_modules as feature_services
from py_server.repositories import active_product_repo, product_flow_store
from py_server.repositories.base import with_conn


def _inbound(
    client,
    barcodes: list[str],
    *,
    traycode: str = "T02001",
    tray_slots: list[str] | None = None,
) -> None:
    """通过工位操作台创建在制工件。"""
    payload = {
        "product": "P-1001",
        "process_code": "PROC-001",
        "step_no": "1",
        "traycode": traycode,
        "barcodes": barcodes,
        "tray_slots": tray_slots or [str(index) for index in range(len(barcodes))],
        "operator": "上下文测试员",
    }
    response = client.post("/api/ui/workbench/inbound", json=payload)
    assert response.status_code == 200, response.text


def _snapshot() -> tuple[list[dict], list[dict]]:
    """抓取在制与流转视图快照。"""
    return active_product_repo.list_active(), product_flow_store.list_overview()


def _disable_flow() -> None:
    """关闭工位流转能力。"""
    feature_services.update_setting(
        "flow",
        scope_type="global",
        scope_id="",
        enabled=False,
        actor="测试",
    )


def _clear_active_tray(barcode: str) -> None:
    """清空指定在制工件的载具绑定。"""
    with with_conn() as conn:
        conn.execute(
            text(
                "UPDATE flow_active_components "
                "SET tray_id=NULL, traycode=NULL, tray_slot=NULL "
                "WHERE workpiece_id=(SELECT id FROM flow_workpieces WHERE barcode=:barcode)"
            ),
            {"barcode": barcode},
        )


def test_context_by_barcode_returns_active_workpiece(client, seeded_master):
    _inbound(client, ["CTX-BARCODE-001"], tray_slots=["3"])

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-BARCODE-001"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "traycode": "T02001",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "barcodes": ["CTX-BARCODE-001"],
        },
    }
    assert isinstance(response.json()["data"]["stepon"], str)


def test_context_by_barcode_returns_all_tray_barcodes_in_slot_order(
    client,
    seeded_master,
):
    _inbound(
        client,
        ["CTX-SLOT-2", "CTX-SLOT-0", "CTX-SLOT-1"],
        tray_slots=["2", "0", "1"],
    )

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-SLOT-0"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "traycode": "T02001",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "barcodes": ["CTX-SLOT-0", "CTX-SLOT-1", "CTX-SLOT-2"],
        },
    }


def test_context_by_barcode_without_tray_returns_only_current_barcode(
    client,
    seeded_master,
):
    _inbound(client, ["CTX-BARCODE-NO-TRAY"])
    _clear_active_tray("CTX-BARCODE-NO-TRAY")

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-BARCODE-NO-TRAY"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "traycode": "/",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "barcodes": ["CTX-BARCODE-NO-TRAY"],
        },
    }


def test_context_with_barcode_and_matching_traycode_returns_all_barcodes_in_slot_order(
    client,
    seeded_master,
):
    _inbound(
        client,
        ["CTX-MATCH-SLOT-2", "CTX-MATCH-SLOT-1", "CTX-MATCH-SLOT-0"],
        tray_slots=["2", "1", "0"],
    )

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-MATCH-SLOT-2", "traycode": "T02001"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "traycode": "T02001",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "barcodes": [
                "CTX-MATCH-SLOT-0",
                "CTX-MATCH-SLOT-1",
                "CTX-MATCH-SLOT-2",
            ],
        },
    }


def test_context_by_traycode_returns_all_barcodes_in_slot_order(client, seeded_master):
    _inbound(
        client,
        ["CTX-TRAY-B", "CTX-TRAY-A"],
        tray_slots=["2", "1"],
    )

    response = client.get(
        "/api/workpiece/context",
        params={"traycode": "T02001"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "traycode": "T02001",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "barcodes": ["CTX-TRAY-A", "CTX-TRAY-B"],
        },
    }


@pytest.mark.parametrize(
    ("params", "message"),
    [
        (
            {"barcode": ""},
            'barcode 不允许为空字符串；不检查该参数请传 "/"',
        ),
        (
            {"barcode": "  "},
            'barcode 不允许为空字符串；不检查该参数请传 "/"',
        ),
        (
            {"barcode": "", "traycode": "T02001"},
            'barcode 不允许为空字符串；不检查该参数请传 "/"',
        ),
        (
            {"traycode": ""},
            'traycode 不允许为空字符串；不检查该参数请传 "/"',
        ),
        (
            {"barcode": "CTX-BLANK-ERR", "traycode": "   "},
            'traycode 不允许为空字符串；不检查该参数请传 "/"',
        ),
    ],
    ids=[
        "empty-barcode",
        "blank-barcode",
        "empty-barcode-with-valid-traycode",
        "empty-traycode",
        "blank-traycode-with-valid-barcode",
    ],
)
def test_context_rejects_explicit_blank_identifier(
    client,
    seeded_master,
    params,
    message,
):
    response = client.get("/api/workpiece/context", params=params)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": False,
        "code": "400",
        "message": message,
        "data": None,
    }


def test_context_with_slash_barcode_queries_by_traycode(client, seeded_master):
    _inbound(
        client,
        ["CTX-SLASH-BARCODE-B", "CTX-SLASH-BARCODE-A"],
        tray_slots=["2", "1"],
    )

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "/", "traycode": "T02001"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "traycode": "T02001",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "barcodes": ["CTX-SLASH-BARCODE-A", "CTX-SLASH-BARCODE-B"],
        },
    }


def test_context_with_slash_traycode_queries_by_barcode(client, seeded_master):
    _inbound(client, ["CTX-SLASH-TRAYCODE"])

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-SLASH-TRAYCODE", "traycode": "/"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "traycode": "T02001",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "barcodes": ["CTX-SLASH-TRAYCODE"],
        },
    }


def test_context_with_barcode_and_matching_traycode_returns_all_tray_barcodes(
    client,
    seeded_master,
):
    _inbound(
        client,
        ["CTX-BOTH-MATCH", "CTX-BOTH-OTHER"],
        tray_slots=["1", "0"],
    )

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-BOTH-MATCH", "traycode": "T02001"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "traycode": "T02001",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "barcodes": ["CTX-BOTH-OTHER", "CTX-BOTH-MATCH"],
        },
    }


def test_context_with_barcode_and_mismatched_traycode_returns_409(
    client,
    seeded_master,
):
    _inbound(client, ["CTX-BOTH-MISMATCH"])

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-BOTH-MISMATCH", "traycode": "T02002"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": False,
        "code": "409",
        "message": "工件 CTX-BOTH-MISMATCH 当前绑定载具 T02001，与请求载具 T02002 不一致",
        "data": None,
    }


def test_context_with_no_tray_workpiece_and_specific_traycode_returns_409(
    client,
    seeded_master,
):
    _inbound(client, ["CTX-NO-TRAY-MISMATCH"])
    _clear_active_tray("CTX-NO-TRAY-MISMATCH")

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-NO-TRAY-MISMATCH", "traycode": "T02001"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": False,
        "code": "409",
        "message": "工件 CTX-NO-TRAY-MISMATCH 当前绑定载具 /，与请求载具 T02001 不一致",
        "data": None,
    }


def test_context_with_no_tray_workpiece_and_slash_traycode_returns_200(
    client,
    seeded_master,
):
    _inbound(client, ["CTX-NO-TRAY-MATCH"])
    _clear_active_tray("CTX-NO-TRAY-MATCH")

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-NO-TRAY-MATCH", "traycode": "/"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "traycode": "/",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "barcodes": ["CTX-NO-TRAY-MATCH"],
        },
    }


def test_context_with_barcode_and_traycode_returns_404_when_barcode_absent(
    client,
    seeded_master,
):
    _inbound(client, ["CTX-BOTH-FALLBACK"])

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-BOTH-NOT-ACTIVE", "traycode": "T02001"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": False,
        "code": "404",
        "message": "未找到在制工件，请先入站",
        "data": None,
    }


@pytest.mark.parametrize(
    "mismatch_sql",
    [
        "UPDATE flow_workpieces SET component_code='P-OTHER' WHERE barcode='CTX-MISMATCH-2'",
        (
            "UPDATE flow_product_overview SET process_code='PROC-OTHER' "
            "WHERE workpiece_id=(SELECT id FROM flow_workpieces WHERE barcode='CTX-MISMATCH-2')"
        ),
        (
            "UPDATE flow_product_overview SET current_step='9' "
            "WHERE workpiece_id=(SELECT id FROM flow_workpieces WHERE barcode='CTX-MISMATCH-2')"
        ),
    ],
    ids=["component", "process", "step"],
)
def test_context_by_traycode_rejects_inconsistent_active_rows(
    client,
    seeded_master,
    mismatch_sql,
):
    _inbound(client, ["CTX-MISMATCH-1", "CTX-MISMATCH-2"])
    with with_conn() as conn:
        conn.execute(text(mismatch_sql))

    response = client.get(
        "/api/workpiece/context",
        params={"traycode": "T02001"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": False,
        "code": "409",
        "message": "载具 T02001 上的在制工件型号/工艺/工序不一致",
        "data": None,
    }


@pytest.mark.parametrize(
    "params",
    [
        {"barcode": "CTX-NOT-FOUND"},
        {"traycode": "T-NOT-FOUND"},
    ],
    ids=["barcode", "traycode"],
)
def test_context_returns_404_when_no_active_workpiece(client, seeded_master, params):
    response = client.get("/api/workpiece/context", params=params)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": False,
        "code": "404",
        "message": "未找到在制工件，请先入站",
        "data": None,
    }


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"barcode": "/"},
        {"traycode": "/"},
        {"barcode": "/", "traycode": "/"},
        {"barcode": " / ", "traycode": " / "},
    ],
    ids=[
        "neither",
        "barcode-slash",
        "traycode-slash",
        "both-slash",
        "both-padded-slash",
    ],
)
def test_context_requires_at_least_one_effective_identifier(
    client,
    seeded_master,
    params,
):
    response = client.get("/api/workpiece/context", params=params)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": False,
        "code": "400",
        "message": "barcode 与 traycode 至少需要传一个有效参数",
        "data": None,
    }


def test_context_returns_403_when_flow_disabled(client, seeded_master):
    _inbound(client, ["CTX-FLOW-OFF"])
    _disable_flow()
    before = _snapshot()

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-FLOW-OFF"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": False,
        "code": "403",
        "message": "工件流转功能已关闭",
        "data": None,
    }
    assert _snapshot() == before


def test_context_is_readonly_and_does_not_notify_dashboard(
    client,
    seeded_master,
    monkeypatch,
):
    _inbound(
        client,
        ["CTX-READONLY-1", "CTX-READONLY-2"],
        tray_slots=["0", "1"],
    )
    before = _snapshot()
    notifications: list[str] = []
    monkeypatch.setattr(
        "py_server.api.websocket.dashboard.dashboard_events.notify",
        notifications.append,
    )

    response = client.get(
        "/api/workpiece/context",
        params={"traycode": "T02001"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["success"] is True
    assert _snapshot() == before
    assert notifications == []


def test_context_returns_slash_for_no_tray_workpiece(client, seeded_master):
    _inbound(client, ["CTX-NO-TRAY"])
    _clear_active_tray("CTX-NO-TRAY")

    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-NO-TRAY"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["data"]["traycode"] == "/"


def test_context_internal_error_uses_http_500_envelope(
    client,
    seeded_master,
    monkeypatch,
):
    from py_server.api.routers.device import workpiece_context as router_module

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(router_module.services, "get_workpiece_context", boom)
    response = client.get(
        "/api/workpiece/context",
        params={"barcode": "CTX-001"},
    )

    assert response.status_code == 500, response.text
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "500"
    assert body["data"] is None
    assert "MES 内部异常" in body["message"]
