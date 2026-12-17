"""原生产品查询页面、离线资源与报告 CSV 接口测试。"""

from __future__ import annotations



def test_web_product_query_page_and_assets_are_served_offline(client, seeded):
    page = client.get("/product-query/")
    assert page.status_code == 200
    assert "产品查询" in page.text
    assert "/web/product-query/product-query.js" in page.text
    assert "cdn.jsdelivr.net" not in page.text
    assert 'id="flow-results-table"' in page.text
    assert 'href="/variables/"' in page.text
    assert 'href="/process-resources/"' in page.text
    assert 'id="flow-detail-barcode"' in page.text
    assert 'data-flow-detail-tab="flow"' in page.text
    assert 'data-flow-detail-tab="history"' in page.text
    assert 'id="flow-history-csv-template"' in page.text
    assert 'id="flow-history-csv-download"' in page.text
    assert 'id="flow-history-download"' not in page.text
    assert 'id="report-results-table"' in page.text
    assert 'id="report-csv-template"' in page.text
    assert 'id="flow-quick-search-form"' in page.text
    assert 'id="report-quick-search-form"' in page.text
    assert 'id="flow-quick-search"' in page.text
    assert 'id="report-quick-search"' in page.text
    assert 'id="hero-search-form"' not in page.text
    assert 'class="trace-hero"' not in page.text

    for asset in (
        "/web/product-query/product-query.css",
        "/web/product-query/product-query.js",
        "/web/product-query/flow-query.js",
        "/web/product-query/report-query.js",
        "/web/product-query/columns.js",
        "/web/product-query/common.js",
        "/web/shared/data-table.js",
        "/web/shared/account.js",
        "/web/shared/modal.js",
        "/web/shared/theme.css",
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset


    css = client.get("/web/product-query/product-query.css").text
    assert "primary-soft" not in css
    assert "#e8f0ff" not in css
    assert "position: sticky" in css
    assert "top: var(--topbar-height, 68px)" in css


def test_report_filter_options_include_process_codes(client, seeded):
    options = client.get("/api/ui/product/report-filter-options").json()
    assert options["process_codes"]
    assert "component_codes" in options
    assert "fixture_codes" in options


def test_report_csv_template_endpoint_renders_report(client, seeded, tmp_path, monkeypatch):
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    (template_dir / "简版报告.csv").write_text(
        "barcode,component_code,result,test_item\n"
        "<barcode>,<component_code>,<result>,<test_item>\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("MES_TEST_REPORT_CSV_TEMPLATE_DIR", str(template_dir))

    templates = client.get("/api/ui/product/report-csv/templates")
    assert templates.status_code == 200
    assert templates.json() == {"templates": ["简版报告.csv"]}

    rows = client.get("/api/ui/product/report-query").json()
    assert rows
    report = rows[0]
    response = client.get(
        "/api/ui/product/report-csv",
        params={
            "record_id": report["record_id"],
            "step_no": report.get("step_no") or None,
            "template": "简版报告.csv",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["filename"].endswith(".csv")
    assert report["barcode"] in payload["content"]
    assert "barcode,component_code,result,test_item" in payload["content"]

    missing = client.get(
        "/api/ui/product/report-csv",
        params={"record_id": report["record_id"], "template": "不存在.csv"},
    )
    assert missing.status_code == 400
