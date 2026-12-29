"""原生工位操作台页面、离线资源与导航入口测试。"""

from __future__ import annotations


def test_web_workbench_page_and_assets_are_served_offline(client):
    page = client.get("/ui/workbench/")
    assert page.status_code == 200
    assert "工位操作台" in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert "/ui/workbench/workbench.js" in page.text
    assert "cdn.jsdelivr.net" not in page.text
    assert 'id="inbound-product"' in page.text
    assert 'id="inbound-tray"' in page.text
    assert 'id="inbound-slots"' in page.text
    assert 'id="inbound-config-card"' in page.text
    assert 'id="inbound-config-toggle"' in page.text
    assert 'id="inbound-config-body"' in page.text
    assert 'id="inbound-tray-summary"' in page.text
    assert 'id="inbound-tray-model"' in page.text
    assert 'id="inbound-columns-control"' in page.text
    assert page.text.count('data-context-node=') == 3
    assert page.text.count('data-context-value') == 3
    assert 'data-context-node="tray"' not in page.text
    assert 'data-context-target="#inbound-product"' in page.text
    assert 'data-context-target="#inbound-process"' in page.text
    assert 'data-context-target="#inbound-step"' in page.text
    assert 'data-context-target="#inbound-tray"' not in page.text
    assert 'id="inbound-route-info"' not in page.text
    assert '每行工件条码输入框数量' not in page.text
    assert 'id="active-table"' in page.text
    assert 'id="active-filter-row"' in page.text
    assert 'id="active-action-bar"' in page.text
    assert 'id="workpiece-action-button"' in page.text
    assert 'id="workpiece-select-all"' in page.text
    assert 'id="unlock-select-all"' in page.text
    assert 'id="unlock-scan"' in page.text
    assert 'id="locked-table"' in page.text
    assert 'data-workbench-tab="inbound"' in page.text
    assert 'data-workbench-tab="active"' in page.text
    assert 'data-workbench-tab="unlock"' in page.text
    assert 'href="/ui/workbench/"' in page.text
    assert 'href="/ui/dashboard/"' in page.text
    assert 'href="/ui/product-query/"' in page.text
    assert 'href="/ui/process-resources/"' in page.text
    assert 'href="/ui/variables/"' in page.text
    assert "迁移中" not in page.text

    for asset in (
        "/ui/workbench/workbench.css",
        "/ui/workbench/workbench.js",
        "/ui/workbench/inbound.js",
        "/ui/workbench/active.js",
        "/ui/workbench/unlock.js",
        "/ui/workbench/workbench-shared.js",
        "/ui/shared/theme.css",
        "/ui/shared/api.js",
        "/ui/shared/account.js",
        "/ui/shared/auth.js",
        "/ui/shared/format.js",
        "/ui/shared/modal.js",
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset
        assert response.headers["cache-control"] == "no-cache", asset

    api_response = client.get("/api/ui/workpieces/locked")
    assert api_response.status_code == 200
    assert api_response.headers.get("cache-control") != "no-cache"
    css = client.get("/ui/workbench/workbench.css").text
    assert "primary-soft" not in css
    assert "#e8f0ff" not in css
    assert "info-soft" not in css
    assert "--wb-accent-input: #2563eb" in css
    assert "--wb-accent-list: #17212b" in css
    assert "--wb-accent-scan: #0f8b7a" in css
    assert ".workbench-tab.active" in css
    assert ".wb-slot-grid" in css
    assert ".wb-table-scroll" in css
    assert "--table-visible-rows: 11" in css
    assert "--table-header-height: 37px" in css
    assert "--table-row-height: 39px" in css
    inbound_js = client.get("/ui/workbench/inbound.js").text
    unlock_js = client.get("/ui/workbench/unlock.js").text
    active_js = client.get("/ui/workbench/active.js").text
    assert "workspace.hidden = !this.available" not in inbound_js
    assert "button.disabled = !this.trayMode || !this.available || this.submitting || this.trayLoading" in inbound_js
    assert "node.disabled = !info.clickable" in inbound_js
    assert "扫描载具后按载具载荷生成扫描仓位" in inbound_js
    assert "this.configExpanded = true;" in inbound_js
    assert "当前载具型号" in inbound_js
    assert "data-context-value" in inbound_js
    assert "productLabel(productRecord" in inbound_js
    assert "mes_workbench_inbound_draft:" in inbound_js
    assert "trayActiveCount" in inbound_js
    assert "可补位" in inbound_js
    assert "/api/ui/workbench/workpiece-release" in active_js
    assert "/api/ui/workbench/workpiece-downline" in active_js
    assert "/api/ui/workbench/workpiece-release/batch" in active_js
    assert "/api/ui/workbench/workpiece-downline/batch" in active_js
    assert "/api/ui/workbench/tray-unbind/batch" in active_js
    assert "/api/ui/unlock/batch" in unlock_js
    assert "chunkList(" in active_js
    assert "处理中... 已完成" in active_js
    assert "解绑中... 已完成" in active_js
    assert "chunkList(" in unlock_js
    assert "解锁中... 已完成" in unlock_js
    shared_js = client.get("/ui/workbench/workbench-shared.js").text
    assert "export function chunkList(" in shared_js
    assert "BATCH_CHUNK_SIZE = 500" in shared_js
    assert "data-active-select" in active_js
    assert "data-active-tray-select" in active_js
    assert "_toggleSelectAll" in active_js
    assert "_updateWorkpieceRowSelection" in active_js
    assert "_updateTrayRowSelection" in active_js
    assert "解绑选中载具" in active_js
    assert "data-locked-select" in unlock_js
    assert "_toggleSelectAll" in unlock_js
    assert "_updateLockedRowSelection" in unlock_js
    assert "renderEmpty" not in active_js
    assert "当前筛选条件下没有在制工件" in active_js
    assert "当前筛选条件下没有已绑定载具" in active_js
    assert "wb-empty-cell" in active_js
    assert "暂无已锁定工件" in unlock_js
    assert "wb-empty-cell" in unlock_js
    assert ".wb-empty-cell" in css
    assert ".wb-config-card" in css
    assert ".wb-config-row" in css
    assert ".wb-tray-summary" in css
    assert ".wb-config-body" in css
    assert ".inbound-fields" in css
    assert ".wb-context-node.is-current" in css
    assert ".wb-context-node__value" in css
    assert ".wb-scan-columns" in css
    assert "@media (max-width: 760px)" in css
    assert "position: sticky" in css
    assert "top: var(--topbar-height, 68px)" in css


def test_native_pages_link_to_workbench_without_migration_badge(client):
    for path in (
        "/ui/dashboard/",
        "/ui/workbench/",
        "/ui/product-query/",
        "/ui/process-resources/",
        "/ui/variables/",
    ):
        page = client.get(path)
        assert page.status_code == 200, path
        assert 'href="/ui/workbench/"' in page.text, path
        assert "迁移中" not in page.text, path
