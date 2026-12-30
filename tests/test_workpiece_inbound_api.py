"""设备端首次入站 API：协议、业务校验、写入与功能门控。"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from py_server.repositories import (
    active_product_repo,
    flow_store,
    master_data_repo,
    process_resource_repo,
)
from py_server.repositories.base import with_conn, with_read_conn
from py_server.services import feature_modules


FLOW_TABLES = (
    "flow_workpieces",
    "flow_product_overview",
    "flow_active_components",
    "flow_product_route_logs",
)


def _payload(**overrides) -> dict:
    payload = {
        "barcodes": ["123", "/", "456", "/"],
        "traycode": "T02001",
        "devicecode": "39C0-L2-1F-DIP16-FCT01",
        "componentcode": "P-1001",
        "processcode": "PROC-001",
        "stepon": "1",
    }
    payload.update(overrides)
    return payload


def _post(client, *, omit: str | None = None, **overrides):
    payload = _payload(**overrides)
    if omit is not None:
        payload.pop(omit, None)
    return client.post("/api/workpiece/inbound", json=payload)


def _set_tray(traycode: str, **changes) -> None:
    rows = master_data_repo.list_trays()
    for row in rows:
        if row["traycode"] == traycode:
            row.update(changes)
            break
    with with_conn() as conn:
        master_data_repo.replace_trays(conn, rows)


def _set_component_enabled(component_code: str, enabled: bool) -> None:
    rows = master_data_repo.list_products()
    for row in rows:
        if row["component_code"] == component_code:
            row["enabled"] = enabled
            break
    with with_conn() as conn:
        master_data_repo.replace_products(conn, rows)


def _remove_step_tray_models(process_code: str, step_no: str) -> None:
    rows = process_resource_repo.list_process_step_tray_models()
    kept = [
        row
        for row in rows
        if not (
            row["process_code"] == process_code
            and str(row["step_no"]) == str(step_no)
        )
    ]
    with with_conn() as conn:
        process_resource_repo.replace_process_step_tray_models(conn, kept)


def _flow_counts() -> dict[str, int]:
    with with_read_conn() as conn:
        return {
            table: int(
                conn.execute(text(f"SELECT COUNT(*) FROM {table}")).fetchone()[0]
            )
            for table in FLOW_TABLES
        }


def _flow_rows() -> dict[str, list[dict]]:
    with with_read_conn() as conn:
        return {
            table: [dict(row) for row in conn.execute(text(f"SELECT * FROM {table}")).fetchall()]
            for table in FLOW_TABLES
        }


@pytest.fixture()
def inbound_ready(seeded_master):
    _set_tray("T02001", capacity=4)
    return seeded_master


def test_device_inbound_with_tray_placeholders_writes_all_flow_tables(client, inbound_ready):
    device_code = "39C0-L2-1F-DIP16-FCT01"
    response = client.post(
        "/api/workpiece/inbound",
        json=_payload(devicecode=device_code),
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "入站成功",
        "data": {
            "traycode": "T02001",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "next_step": "2",
            "count": 2,
            "barcodes": ["123", "456"],
        },
    }

    active = active_product_repo.list_active(traycode="T02001")
    by_barcode = {row["barcode"]: row for row in active}
    assert set(by_barcode) == {"123", "456"}
    assert by_barcode["123"]["tray_slot"] == "0"
    assert by_barcode["456"]["tray_slot"] == "2"
    assert all(row["componentcode"] == "P-1001" for row in active)
    assert all(row["process_code"] == "PROC-001" for row in active)
    assert all(row["current_step"] == "1" for row in active)
    assert all(row["next_step"] == "2" for row in active)
    assert all(row["board_status"] == "normal" for row in active)

    rows = _flow_rows()
    workpieces = {
        row["barcode"]: row
        for row in rows["flow_workpieces"]
        if row["barcode"] in {"123", "456"}
    }
    assert set(workpieces) == {"123", "456"}
    assert all(row["component_code"] == "P-1001" for row in workpieces.values())
    workpiece_ids = {row["id"] for row in workpieces.values()}

    overviews = {
        row["workpiece_id"]: row
        for row in rows["flow_product_overview"]
        if row["workpiece_id"] in workpiece_ids
    }
    assert len(overviews) == 2
    assert all(row["process_code"] == "PROC-001" for row in overviews.values())
    assert all(row["flow_status"] == "IN_PROCESS" for row in overviews.values())
    assert all(row["current_step"] == "1" for row in overviews.values())
    assert all(row["next_step"] == "2" for row in overviews.values())

    active_rows = {
        row["tray_slot"]: row
        for row in rows["flow_active_components"]
        if row["workpiece_id"] in workpiece_ids
    }
    assert set(active_rows) == {0, 2}
    assert all(row["traycode"] == "T02001" for row in active_rows.values())

    logs = [
        row
        for row in rows["flow_product_route_logs"]
        if row["workpiece_id"] in workpiece_ids
    ]
    assert len(logs) == 2
    assert all(row["event_type"] == "INBOUND" for row in logs)
    assert all(row["from_step"] == "START" for row in logs)
    assert all(row["to_step"] == "1" for row in logs)
    assert all(row["flow_status_after"] == "IN_PROCESS" for row in logs)
    assert all(row["operator"] == "设备入站" for row in logs)
    assert all(row["note"] == "设备入站" for row in logs)
    assert all(row["device_code"] == device_code for row in logs)
    assert {row["tray_slot"] for row in logs if row["traycode"] == "T02001"} == {0, 2}


@pytest.mark.parametrize(
    ("barcodes", "expected_message"),
    [
        (["123", "/", "456"], "barcodes 长度必须为 4"),
        (["/", "/", "/", "/"], "至少需要 1 个非 / 条码"),
        (["DUP", "dup", "/", "/"], "条码不能重复"),
    ],
)
def test_device_inbound_rejects_invalid_barcode_arrays(
    client, inbound_ready, barcodes, expected_message
):
    before = _flow_counts()
    response = _post(client, barcodes=barcodes)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "400"
    assert expected_message in body["message"]
    assert _flow_counts() == before


def test_device_inbound_tray_errors(client, inbound_ready):
    before = _flow_counts()
    missing = _post(client, traycode="T-NOPE")
    assert missing.status_code == 200
    assert missing.json()["success"] is False
    assert missing.json()["code"] == "404"
    assert "载具 T-NOPE 不存在" in missing.json()["message"]

    _set_tray("T02001", enabled=False)
    disabled = _post(client)
    assert disabled.status_code == 200
    assert disabled.json()["success"] is False
    assert disabled.json()["code"] == "400"
    assert "已停用" in disabled.json()["message"]

    _set_tray("T02001", enabled=True, capacity=None)
    no_capacity = _post(client, barcodes=["123"])
    assert no_capacity.status_code == 200
    assert no_capacity.json()["success"] is False
    assert no_capacity.json()["code"] == "400"
    assert "未配置有效载荷数量" in no_capacity.json()["message"]

    _set_tray("T02001", capacity=4, tray_model="TM-B")
    wrong_model = _post(client)
    assert wrong_model.status_code == 200
    assert wrong_model.json()["success"] is False
    assert wrong_model.json()["code"] == "400"
    assert "不符合" in wrong_model.json()["message"]

    _set_tray("T02001", tray_model="TM-A")
    _remove_step_tray_models("PROC-001", "1")
    no_tray_config = _post(client)
    assert no_tray_config.status_code == 200
    assert no_tray_config.json()["success"] is False
    assert no_tray_config.json()["code"] == "400"
    assert "未配置载具，不能扫描载具" in no_tray_config.json()["message"]
    assert _flow_counts() == before


def test_device_inbound_conflicts_with_existing_tray_but_ui_can_supplement(client, inbound_ready):
    first = _post(client, barcodes=["123", "/", "/", "/"])
    assert first.status_code == 200, first.text
    assert first.json()["success"] is True

    second = _post(client, barcodes=["456", "/", "/", "/"])
    assert second.status_code == 200
    assert second.json()["success"] is False
    assert second.json()["code"] == "409"
    assert second.json()["message"] == "载具 T02001 当前已有在制，设备端不能重复入站"

    supplement = client.post(
        "/api/ui/workbench/inbound",
        json={
            "product": "P-1001",
            "process_code": "PROC-001",
            "step_no": "1",
            "traycode": "T02001",
            "barcodes": ["456"],
            "tray_slots": ["1"],
            "operator": "工位操作员",
        },
    )
    assert supplement.status_code == 200, supplement.text
    active = active_product_repo.list_active(traycode="T02001")
    assert {row["barcode"]: row["tray_slot"] for row in active} == {
        "123": "0",
        "456": "1",
    }


def test_device_inbound_rejects_barcode_active_in_any_tray(client, inbound_ready):
    first = client.post(
        "/api/workpiece/inbound",
        json=_payload(
            barcodes=["CROSS-ACTIVE"],
            traycode="/",
            stepon="1",
        ),
    )
    assert first.status_code == 200, first.text
    assert first.json()["success"] is True

    conflict = _post(client, barcodes=["CROSS-ACTIVE", "/", "/", "/"])
    assert conflict.status_code == 200
    assert conflict.json()["success"] is False
    assert conflict.json()["code"] == "409"
    assert conflict.json()["message"] == "条码 CROSS-ACTIVE 已在制，不能重复入站"


def test_device_inbound_component_process_and_step_errors(client, inbound_ready):
    before = _flow_counts()
    missing_component = _post(client, componentcode="P-NOPE")
    assert missing_component.status_code == 200
    assert missing_component.json()["success"] is False
    assert missing_component.json()["code"] == "400"
    assert missing_component.json()["message"] == "产品型号 P-NOPE 不存在"

    _set_component_enabled("P-1001", False)
    disabled_component = _post(client)
    assert disabled_component.status_code == 200
    assert disabled_component.json()["success"] is False
    assert disabled_component.json()["code"] == "400"
    assert disabled_component.json()["message"] == "产品型号 P-1001 已停用"

    _set_component_enabled("P-1001", True)
    unavailable_process = _post(client, processcode="PROC-002")
    assert unavailable_process.status_code == 200
    assert unavailable_process.json()["success"] is False
    assert unavailable_process.json()["code"] == "400"
    assert "不可用或未启用" in unavailable_process.json()["message"]

    unknown_step = _post(client, stepon="99")
    assert unknown_step.status_code == 200
    assert unknown_step.json()["success"] is False
    assert unknown_step.json()["code"] == "400"
    assert "不属于产品 P-1001 的工艺 PROC-001" in unknown_step.json()["message"]
    assert _flow_counts() == before


@pytest.mark.parametrize("stepon", [None, ""])
def test_device_inbound_stepon_defaults_to_first_route_step(client, seeded_master, stepon):
    payload = _payload(
        barcodes=["DEFAULT-STEP"],
        traycode="/",
        stepon=stepon,
    )
    response = client.post("/api/workpiece/inbound", json=payload)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True
    assert body["data"]["stepon"] == "1"
    assert body["data"]["next_step"] == "2"
    active = active_product_repo.list_active()
    assert len(active) == 1
    assert active[0]["current_step"] == "1"
    assert active[0]["next_step"] == "2"


def test_device_inbound_final_step_uses_end_sentinel(client, seeded_master):
    response = client.post(
        "/api/workpiece/inbound",
        json=_payload(
            barcodes=["FINAL-STEP"],
            traycode="/",
            stepon="3",
        ),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True
    assert body["data"]["stepon"] == "3"
    assert body["data"]["next_step"] == "END"
    active = active_product_repo.list_active(barcode="FINAL-STEP")
    assert active and active[0]["next_step"] == "END"


def test_device_inbound_without_tray_accepts_arbitrary_barcode_list(client, seeded_master):
    response = client.post(
        "/api/workpiece/inbound",
        json=_payload(
            barcodes=["NT-1", "/", "NT-2", "NT-3"],
            traycode="/",
            stepon="1",
        ),
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "入站成功",
        "data": {
            "traycode": "/",
            "componentcode": "P-1001",
            "processcode": "PROC-001",
            "stepon": "1",
            "next_step": "2",
            "count": 3,
            "barcodes": ["NT-1", "NT-2", "NT-3"],
        },
    }

    active = active_product_repo.list_active()
    assert {row["barcode"] for row in active} == {"NT-1", "NT-2", "NT-3"}
    assert all(row["traycode"] == "/" for row in active)
    assert all(row["tray_slot"] == "" for row in active)
    active_rows = _flow_rows()["flow_active_components"]
    assert all(row["traycode"] is None for row in active_rows)
    assert all(row["tray_id"] is None for row in active_rows)
    assert all(row["tray_slot"] is None for row in active_rows)


def test_device_inbound_flow_disabled_returns_403_without_writes(client, seeded_master):
    before = _flow_counts()
    feature_modules.update_setting(
        "flow",
        scope_type="global",
        scope_id="",
        enabled=False,
        actor="test",
    )

    response = client.post(
        "/api/workpiece/inbound",
        json=_payload(traycode="/", barcodes=["FLOW-OFF"], stepon="1"),
    )

    assert response.status_code == 200
    assert response.json() == {
        "success": False,
        "code": "403",
        "message": "工件流转功能已关闭",
        "data": None,
    }
    assert _flow_counts() == before


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload.pop("componentcode"),
        lambda payload: payload.update(componentcode=""),
        lambda payload: payload.update(barcodes="123"),
        lambda payload: payload.update(barcodes=["", "/"]),
        lambda payload: payload.update(stepon=1),
        lambda payload: payload.pop("traycode"),
    ],
)
def test_device_inbound_request_format_errors_return_422(client, seeded_master, mutate):
    before = _flow_counts()
    payload = _payload(traycode="/", barcodes=["FORMAT-1"])
    mutate(payload)

    response = client.post("/api/workpiece/inbound", json=payload)

    assert response.status_code == 422
    assert _flow_counts() == before


def test_device_inbound_rolls_back_all_rows_on_internal_error(client, inbound_ready, monkeypatch):
    before = _flow_counts()
    original_append = flow_store.append_route_log
    calls = {"count": 0}

    def fail_second(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("route log boom")
        return original_append(*args, **kwargs)

    monkeypatch.setattr(flow_store, "append_route_log", fail_second)

    response = client.post(
        "/api/workpiece/inbound",
        json=_payload(traycode="/", barcodes=["ROLLBACK-1", "ROLLBACK-2"], stepon="1"),
    )

    assert response.status_code == 500
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "500"
    assert "设备入站失败" in body["message"]
    assert _flow_counts() == before
