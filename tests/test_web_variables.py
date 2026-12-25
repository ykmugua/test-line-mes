"""原生开放性变量页面、离线资源与 UI 接口测试。"""

from __future__ import annotations


def test_web_variables_page_and_assets_are_served_offline(client):
    page = client.get("/ui/variables/")
    assert page.status_code == 200
    assert "开放性变量" in page.text
    assert "/ui/variables/variables.js" in page.text
    assert "cdn.jsdelivr.net" not in page.text
    assert 'id="variable-table"' in page.text
    assert 'id="variable-create-form"' in page.text
    assert 'id="variable-tree"' in page.text
    assert 'id="variable-api-query"' in page.text
    assert 'class="variables-hero"' not in page.text
    assert 'class="variable-filter-card"' not in page.text
    assert 'class="variable-stats"' not in page.text
    assert 'id="variable-filter"' not in page.text
    assert 'id="variable-summary"' not in page.text
    assert 'id="stat-total"' not in page.text
    assert 'id="variable-readonly-notice"' in page.text
    list_card = page.text.index('class="surface variable-list-card"')
    assert page.text.index('id="variable-create-card"') < list_card
    assert list_card < page.text.index('id="variable-readonly-notice"')
    assert 'href="/ui/dashboard/"' in page.text
    assert 'href="/ui/product-query/"' in page.text
    assert 'href="/ui/process-resources/"' in page.text

    for asset in (
        "/ui/variables/variables.css",
        "/ui/variables/variables.js",
        "/ui/shared/theme.css",
        "/ui/shared/api.js",
        "/ui/shared/account.js",
        "/ui/shared/modal.js",
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset


    css = client.get("/ui/variables/variables.css").text
    assert "primary-soft" not in css
    assert "#e8f0ff" not in css
    assert "variables-hero" not in css
    assert "variable-filter-card" not in css
    assert "variable-stats" not in css
    assert "--variables-accent-input: #2563eb" in css
    assert "--variables-accent-list: #17212b" in css
    assert "--variables-accent-detail: #0f8b7a" in css
    assert ".variable-table td { vertical-align: middle; }" in css


def test_open_variables_ui_endpoints_roundtrip(client):
    saved = client.patch(
        "/api/open-variables/update",
        json={"set": {"line1.status.ready": True, "line1.mode": "AUTO"}},
    )
    assert saved.status_code == 200
    assert saved.json()["success"] is True
    assert saved.json()["code"] == "200"

    rows_payload = client.get("/api/ui/open-variables").json()
    assert rows_payload["code"] == 0
    rows = {row["name"]: row for row in rows_payload["data"]}
    assert rows["line1.status.ready"]["value"] is True
    assert rows["line1.mode"]["value"] == "AUTO"

    tree_payload = client.get("/api/open-variables/query").json()
    assert tree_payload["success"] is True
    assert tree_payload["code"] == "200"
    assert tree_payload["data"]["line1"]["status"]["ready"] is True

    deleted = client.patch("/api/open-variables/update", json={"delete": ["line1.mode"]})
    assert deleted.status_code == 200
    assert deleted.json()["success"] is True
    assert deleted.json()["code"] == "200"
    names = {row["name"] for row in client.get("/api/ui/open-variables").json()["data"]}
    assert "line1.mode" not in names
