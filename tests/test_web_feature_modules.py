"""功能模块配置页、导航入口和前端能力门控静态断言。"""

from __future__ import annotations


def test_feature_modules_page_and_assets_are_served_offline(client):
    page = client.get("/ui/feature-modules/")
    assert page.status_code == 200
    assert "功能模块" in page.text
    assert "/ui/feature-modules/feature-modules.js" in page.text
    assert "/ui/feature-modules/feature-modules.css" in page.text
    assert "cdn.jsdelivr.net" not in page.text
    assert 'id="feature-scope-type"' in page.text
    assert 'id="feature-process-code"' in page.text
    assert 'id="feature-step-no"' in page.text
    assert 'id="feature-module-list"' in page.text
    assert 'id="feature-audit-body"' in page.text
    assert 'id="feature-readonly-notice"' in page.text
    assert 'data-min-role="engineer"' in page.text

    for asset in (
        "/ui/feature-modules/feature-modules.js",
        "/ui/feature-modules/feature-modules.css",
        "/ui/shared/feature-modules.js",
        "/ui/shared/api.js",
        "/ui/shared/auth.js",
        "/ui/shared/account.js",
        "/ui/shared/theme.css",
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset


def test_feature_modules_nav_is_available_on_basic_configuration_pages(client):
    pages = (
        "/ui/dashboard/",
        "/ui/process-resources/",
        "/ui/product-query/",
        "/ui/variables/",
        "/ui/workbench/",
    )
    for path in pages:
        response = client.get(path)
        assert response.status_code == 200, path
        assert 'href="/ui/feature-modules/"' in response.text, path
        assert 'data-min-role="engineer"' in response.text, path
        assert 'data-feature-module="flow"' in response.text, path

    process_page = client.get("/ui/process-resources/").text
    assert 'data-resource-tab="programs"' in process_page
    assert 'data-feature-module="program_manage"' in process_page
    product_page = client.get("/ui/product-query/").text
    assert 'data-pq-tab="flow"' in product_page
    assert 'data-feature-module="flow"' in product_page
    assert 'data-pq-tab="report" data-feature-module="test_report"' in product_page
    assert 'data-flow-detail-tab="history" data-feature-module="test_report"' in product_page
    assert 'id="product-query-unavailable"' in product_page

    dashboard_page = client.get("/ui/dashboard/").text
    assert 'data-tab="statistics" data-feature-module="test_report"' in dashboard_page


def test_frontend_capability_gating_and_admin_token_contract(client):
    process_js = client.get("/ui/process-resources/process-resources.js").text
    programs_js = client.get("/ui/process-resources/programs-view.js").text
    product_js = client.get("/ui/product-query/product-query.js").text
    flow_js = client.get("/ui/product-query/flow-query.js").text
    dashboard_js = client.get("/ui/dashboard/dashboard.js").text
    workbench_js = client.get("/ui/workbench/workbench.js").text
    feature_js = client.get("/ui/feature-modules/feature-modules.js").text
    shared_js = client.get("/ui/shared/feature-modules.js").text
    api_js = client.get("/ui/shared/api.js").text
    account_js = client.get("/ui/shared/account.js").text

    assert 'loadFeatureModules' in process_js
    assert 'isFeatureEnabled("program_manage")' in process_js
    assert 'isFeatureEnabled("program_manage")' in programs_js
    assert 'isFeatureEnabled("program_download")' in programs_js
    assert 'loadFeatureModules' in product_js
    assert 'isModuleEffective(snapshot, "flow")' in product_js
    assert 'isModuleEffective(snapshot, "test_report")' in product_js
    assert 'flowView.setCapabilities({ testReportEnabled })' in product_js
    assert 'showUnavailableState' in product_js
    assert 'availableTabs' in product_js
    assert 'if (!availableTabs().length)' in product_js
    assert 'setCapabilities({ testReportEnabled = true }' in flow_js
    assert 'const requests = [api.get("/api/ui/product/flow-details"' in flow_js
    assert 'if (this.testReportEnabled) {' in flow_js
    assert '测试报告功能已关闭，无法查看测试履历' in flow_js
    assert 'isModuleEffective(snapshot, "test_report")' in dashboard_js
    assert 'statisticsTab.disabled' in dashboard_js
    assert 'if (tab === "statistics" && testReportEnabled) statistics.ensureLoaded();' in dashboard_js
    assert 'syncFeatureAvailability' in dashboard_js
    assert 'loadFeatureModules' in workbench_js
    assert 'applyFeatureGating' in workbench_js

    assert 'api.put(`/api/ui/feature-modules/${encodeURIComponent(moduleKey)}`' in feature_js
    assert 'clearFeatureModuleCache' in feature_js
    assert 'blocked_by' in feature_js
    assert 'effective_source_label' in feature_js
    assert 'data-feature-module' in shared_js
    assert 'data-min-role' in shared_js

    assert 'Authorization' in api_js
    assert 'Bearer ${token}' in api_js
    assert '/api/ui/users/logout' in account_js
