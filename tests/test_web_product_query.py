"""原生产品查询页面、离线资源与报告 CSV 接口测试。"""

from __future__ import annotations



def test_web_product_query_page_and_assets_are_served_offline(client, seeded):
    page = client.get("/ui/product-query/")
    assert page.status_code == 200
    assert "产品查询" in page.text
    assert "/ui/product-query/product-query.js" in page.text
    assert "cdn.jsdelivr.net" not in page.text
    assert 'id="flow-results-table"' in page.text
    assert 'href="/ui/variables/"' in page.text
    assert 'href="/ui/process-resources/"' in page.text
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
        "/ui/product-query/product-query.css",
        "/ui/product-query/product-query.js",
        "/ui/product-query/flow-query.js",
        "/ui/product-query/report-query.js",
        "/ui/product-query/columns.js",
        "/ui/product-query/common.js",
        "/ui/shared/data-table.js",
        "/ui/shared/account.js",
        "/ui/shared/modal.js",
        "/ui/shared/theme.css",
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset


    css = client.get("/ui/product-query/product-query.css").text
    assert "primary-soft" not in css
    assert "#e8f0ff" not in css
    assert "position: sticky" in css
    assert "top: var(--topbar-height, 68px)" in css


def test_product_query_details_open_in_modal_on_demand(client):
    page = client.get("/ui/product-query/").text
    assert 'id="report-details-button"' in page
    assert 'id="flow-history-details-button"' in page
    assert page.count("查看测试记录明细</button>") == 2
    assert 'id="report-details-table"' not in page
    assert 'id="flow-history-details"' not in page
    assert 'id="flow-history-details-meta"' not in page
    assert "测试明细和模板" not in page
    assert "测试记录明细和模板" in page

    common_js = client.get("/ui/product-query/common.js").text
    assert "export function openDetailsModal" in common_js
    assert 'className: "modal--detail"' in common_js
    assert "正在加载测试记录明细..." in common_js
    assert "读取明细失败：" in common_js
    assert 'emptyText: "该报告暂无明细"' in common_js

    report_js = client.get("/ui/product-query/report-query.js").text
    flow_js = client.get("/ui/product-query/flow-query.js").text
    for source in (report_js, flow_js):
        assert "openDetailsModal" in source
        assert "测试记录明细 · " in source
        assert source.count('api.get("/api/ui/product/report-details"') == 1
        assert "正在加载测试记录明细" not in source
    assert "report-details-button" in report_js
    assert "detailsRequestToken" not in report_js
    assert "state.details" not in report_js

    assert "flow-history-details-button" in flow_js
    assert "historyRequestToken" not in flow_js
    assert "state.historyDetails" not in flow_js

    theme_css = client.get("/ui/shared/theme.css").text
    assert ".modal--detail" in theme_css
    assert "width: min(1280px, 100%)" in theme_css
    assert ".modal--detail .table-scroll" in theme_css
    assert "max-height: calc(100vh - 240px)" in theme_css
    assert ".modal--detail .table-scroll thead th" in theme_css
    assert "position: sticky" in theme_css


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


def test_report_query_returns_integer_result_fields_and_filters(client, seeded):
    rows = client.get("/api/ui/product/report-query").json()
    assert rows
    assert all(row["result"] in (0, 1) for row in rows)
    assert all(row["is_final_report"] in (0, 1) for row in rows)

    passed = client.get("/api/ui/product/report-query", params={"result": 1}).json()
    failed = client.get("/api/ui/product/report-query", params={"result": 0}).json()
    final_rows = client.get(
        "/api/ui/product/report-query", params={"is_final_report": 1}
    ).json()
    assert all(row["result"] == 1 for row in passed)
    assert all(row["result"] == 0 for row in failed)
    assert all(row["is_final_report"] == 1 for row in final_rows)
    assert passed or failed

    details = client.get(
        "/api/ui/product/report-details",
        params={"record_id": rows[0]["record_id"]},
    ).json()
    assert details
    assert all(detail["test_result"] in (0, 1) for detail in details)

    history = client.get(
        f"/api/ui/product/workpiece/{rows[0]['barcode']}/history"
    ).json()["tests"]
    assert history
    assert history[0]["result"] in (0, 1)
    assert history[0]["details"][0]["TestResult"] in (0, 1)

    assert client.get(
        "/api/ui/product/report-query", params={"result": "PASS"}
    ).status_code == 422
    assert client.get(
        "/api/ui/product/report-query", params={"is_final_report": "true"}
    ).status_code == 422


def test_product_query_ui_formats_integer_result_fields(client):
    columns_js = client.get("/ui/product-query/columns.js").text
    common_js = client.get("/ui/product-query/common.js").text

    assert "export function formatResult" in columns_js
    assert "value === 1" in columns_js
    assert "value === 0" in columns_js
    assert "formatFinalReport" in common_js
    assert "formatResult(report.result)" in common_js


def test_product_query_frontend_hints_and_request_semantics(client):
    page = client.get("/ui/product-query/").text
    assert "barcode=" not in page
    assert "component_code=" not in page
    assert "工件条码=" in page
    assert "结果=PASS" in page
    assert "支持 工件条码=、载具号!= 等中文表头表达式" in page
    assert "支持 工件条码=、结果!=FAIL 等中文表头表达式" in page

    flow_js = client.get("/ui/product-query/flow-query.js").text
    assert 'api.get("/api/ui/product/flow-overview");' in flow_js
    assert 'api.get("/api/ui/product/flow-filter-options")' in flow_js
    assert 'api.get("/api/ui/product/flow-overview", {' in flow_js
    assert "_populateFilterOptions" not in flow_js
    assert 'this.elements.resultsMeta.textContent = this._hasActiveCriteria()' in flow_js
    assert '? `匹配 ${rows.length} 条`' in flow_js
    assert ': "最近 50 条";' in flow_js
    assert "limit:" not in flow_js

    report_js = client.get("/ui/product-query/report-query.js").text
    assert 'api.get("/api/ui/product/report-filter-options")' in report_js
    assert 'api.get("/api/ui/product/report-query", {' in report_js
    assert 'this.elements.resultsMeta.textContent = this._hasActiveCriteria()' in report_js
    assert '? `匹配 ${rows.length} 条`' in report_js
    assert ': "最近 50 条";' in report_js
    assert "limit:" not in report_js
