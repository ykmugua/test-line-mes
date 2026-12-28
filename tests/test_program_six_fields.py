"""六程序字段改造：迁移幂等、CSV 模板一致性、产品查询旧数据兼容。"""

from __future__ import annotations

from pathlib import Path

from py_server.repositories import report_details_store, report_query_store, schema_migration_repo

ROOT = Path(__file__).resolve().parents[1]


def test_migration_program_fields_idempotent(isolated):
    from py_server import db

    db.init_db()
    assert schema_migration_repo.ensure_test_record_program_fields() is False
    assert schema_migration_repo.ensure_test_record_program_fields() is False


def test_csv_templates_use_program_code_and_plan():
    data_template = (ROOT / "data/db_to_csv_template/测试报告格式.csv").read_text(encoding="utf-8-sig")
    doc_template = (ROOT / "docs/report-csv/示例模板.csv").read_text(encoding="utf-8-sig")
    assert data_template == doc_template
    for name in ("<program_code>", "<program_plan_name>", "<program_version>"):
        assert name in data_template, name
    assert "<program_name>" not in data_template


def test_product_query_returns_six_program_fields(client, seeded_master):
    payload = {
        "barcode": "SN-SIX-001",
        "componentcode": "P-1001",
        "devicecode": "TEST-01",
        "stationunit": "0",
        "fixturecode": "F-NBA-1",
        "fixtureunit": "0",
        "programcode": "1",
        "programversion": "v1.2.0",
        "programplanname": "MAIN-PLAN",
        "testexecutetime": "2026/1/2 10:00:00.000",
        "testlongtime": "00:00:01.000",
        "result": 1,
        "isfinalreport": 1,
        "details": [{
            "TestItem": "温度", "TestStep": "S1", "StandardValue": "1",
            "UpperValue": "2", "LowerValue": "0", "MeasureValue": "1.1",
            "TestResult": 1, "TestBeginTime": "10:00:00.000", "TestEndTime": "10:00:01.000",
        }],
    }
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["code"] == "200"

    rows = report_query_store.query_reports(barcode="SN-SIX-001")
    assert rows
    row = rows[0]
    assert row["program_code"] == "1"
    assert row["program_version"] == "v1.2.0"
    assert row["program_plan_name"] == "MAIN-PLAN"
    assert row["program_id"] is not None
    assert row["program_version_id"] is not None
    assert row["program_plan_id"] is not None

    # 旧数据：新字段为 NULL 时返回空串，页面按 "/" 显示。
    records = report_details_store.list_records(barcode="SN-SIX-001")
    record_id = int(records[0]["id"])
    from py_server.repositories.base import with_conn
    from sqlalchemy import text
    with with_conn() as conn:
        conn.execute(text(
            "UPDATE test_records SET program_id=NULL, program_code=NULL, "
            "program_version_id=NULL, program_version=NULL, "
            "program_plan_id=NULL, program_plan_name=NULL WHERE id=:id"
        ), {"id": record_id})
    old_rows = report_query_store.query_reports(barcode="SN-SIX-001")
    assert old_rows[0]["program_code"] == ""
    assert old_rows[0]["program_plan_name"] == ""
