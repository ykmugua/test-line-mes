"""三层开放变量 API 测试。"""

from __future__ import annotations


def test_query_leaf_subtree_and_all(client):
    client.patch(
        "/api/open-variables/update",
        json={"set": {"a.b.c": "hello", "a.b.d": 100, "x.y.z": [1, 2, 3]}},
    )
    assert client.get("/api/open-variables/query", params={"path": "a.b.c"}).json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": "hello",
    }
    assert client.get("/api/open-variables/query", params={"path": "a.b"}).json() == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {"c": "hello", "d": 100},
    }
    body = client.get("/api/open-variables/query").json()
    assert body["success"] is True
    assert body["code"] == "200"
    assert body["data"]["x"]["y"]["z"] == [1, 2, 3]


def test_patch_set_delete_and_response(client):
    response = client.patch(
        "/api/open-variables/update",
        json={
            "set": {"a.b.c": "world", "a.b.g": "新增字段", "x.y.z": 999},
            "delete": ["a.e"],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["code"] == "200"
    assert body["data"] == {
        "a": {"b": {"c": "world", "g": "新增字段"}},
        "x": {"y": {"z": 999}},
    }


def test_missing_path_and_delete_missing_is_silent(client):
    response = client.patch(
        "/api/open-variables/update",
        json={"delete": ["a.b.nope"]},
    )
    assert response.json() == {
        "success": True,
        "code": "200",
        "message": "更新成功",
        "data": {},
    }
    missing = client.get("/api/open-variables/query", params={"path": "a.b.nope"})
    assert missing.json() == {
        "success": False,
        "code": "404",
        "message": 'path "a.b.nope" not found',
        "data": None,
    }


def test_path_depth_limit(client):
    response = client.patch(
        "/api/open-variables/update",
        json={"set": {"a.b.c.d": 1}},
    )
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "400"
