"""程序计划（program_plans）主数据表与程序页设置接口回归测试。"""

from __future__ import annotations

from sqlalchemy import text

from py_server import db
from py_server.repositories.base import with_conn, with_read_conn
from tests.helpers import make_7z


def _publish_program_version(client, *, program_code="PROG-1", program_name="程序一", version="v1.0.0"):
    master = client.get("/api/ui/master").json()
    if not any(str(item["program_code"]) == program_code for item in master["programs"]):
        created = client.post(
            "/api/ui/programs",
            data={
                "program_code": program_code,
                "program_name": program_name,
                "enabled": "true",
                "remark": "",
            },
        )
        assert created.status_code == 200, created.text
    published = client.post(
        "/api/ui/program-versions",
        data={
            "program_code": program_code,
            "program_version": version,
            "version_description": f"{version} 说明",
            "enabled": "true",
        },
        files={"file": ("fw.7z", make_7z({"payload.txt": b"payload"}), "application/x-7z-compressed")},
    )
    assert published.status_code == 200, published.text
    master = client.get("/api/ui/master").json()
    return next(
        item for item in master["program_versions"]
        if item["program_code"] == program_code and item["program_version"] == version
    )


def test_program_plans_table_schema(client):
    with with_read_conn() as conn:
        columns = {
            str(row[1]): (str(row[2]).upper(), int(row[3]), int(row[5]))
            for row in conn.execute(text("PRAGMA table_info(program_plans)")).fetchall()
        }
        unique_sets = []
        for index in conn.execute(text("PRAGMA index_list(program_plans)")).fetchall():
            if int(index[2]) == 1:
                info = conn.execute(text(f"PRAGMA index_info('{index[1]}')")).fetchall()
                unique_sets.append(tuple(str(col[2]) for col in info))
        fks = conn.execute(text("PRAGMA foreign_key_list(program_plans)")).fetchall()
    assert set(columns) == {"id", "program_version_id", "program_plan_name", "deleted"}
    assert columns["program_version_id"][1] == 1
    assert columns["program_plan_name"][1] == 1
    assert columns["deleted"][1] == 1
    assert ("program_version_id", "program_plan_name") in unique_sets
    assert any(
        str(fk[2]) == "program_versions"
        and str(fk[3]) == "program_version_id"
        and str(fk[4]) == "id"
        for fk in fks
    )


def test_program_plans_add_list_delete_and_restore_same_name(client):
    master = client.get("/api/ui/master").json()
    assert master["program_plans"] == []
    version = _publish_program_version(client)
    version_id = int(version["id"])

    added = client.post(
        f"/api/ui/program-versions/{version_id}/plans",
        json={"program_plan_name": "  PLAN-A  "},
    )
    assert added.status_code == 200, added.text
    plan = added.json()
    assert plan["program_plan_name"] == "PLAN-A"
    assert plan["program_version_id"] == version_id
    assert plan["program_code"] == "PROG-1"
    assert plan["program_version"] == version["program_version"]
    plan_id = int(plan["id"])

    second = client.post(
        f"/api/ui/program-versions/{version_id}/plans",
        json={"program_plan_name": "PLAN-B"},
    )
    assert second.status_code == 200, second.text

    master = client.get("/api/ui/master").json()
    assert [row["program_plan_name"] for row in master["program_plans"]] == ["PLAN-A", "PLAN-B"]

    listed = client.get("/api/ui/master/program_plans")
    assert listed.status_code == 200, listed.text
    assert [row["program_plan_name"] for row in listed.json()] == ["PLAN-A", "PLAN-B"]

    duplicate = client.post(
        f"/api/ui/program-versions/{version_id}/plans",
        json={"program_plan_name": "PLAN-A"},
    )
    assert duplicate.status_code == 400

    blank = client.post(
        f"/api/ui/program-versions/{version_id}/plans",
        json={"program_plan_name": "   "},
    )
    assert blank.status_code == 400

    deleted = client.delete(f"/api/ui/program-versions/{version_id}/plans/{plan_id}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == 1
    assert [row["program_plan_name"] for row in client.get("/api/ui/master").json()["program_plans"]] == ["PLAN-B"]

    restored = client.post(
        f"/api/ui/program-versions/{version_id}/plans",
        json={"program_plan_name": "PLAN-A"},
    )
    assert restored.status_code == 200, restored.text
    assert int(restored.json()["id"]) == plan_id
    assert [row["program_plan_name"] for row in client.get("/api/ui/master").json()["program_plans"]] == ["PLAN-A", "PLAN-B"]


def test_program_plans_scope_to_active_program_versions_and_reject_unknown(client):
    version = _publish_program_version(client, version="v1.0.0")
    version_id = int(version["id"])
    other = _publish_program_version(client, version="v1.1.0")

    missing = client.post("/api/ui/program-versions/999999/plans", json={"program_plan_name": "PLAN-X"})
    assert missing.status_code == 404
    assert client.delete(f"/api/ui/program-versions/{version_id}/plans/999999").status_code == 404
    assert client.delete("/api/ui/program-versions/999999/plans/1").status_code == 404

    created = client.post(
        f"/api/ui/program-versions/{version_id}/plans",
        json={"program_plan_name": "PLAN-ONLY"},
    )
    assert created.status_code == 200, created.text

    assert not any(
        int(row["program_version_id"]) == int(other["id"])
        for row in client.get("/api/ui/master").json()["program_plans"]
    )

    deleted = client.delete(f"/api/ui/program-version/{version_id}")
    assert deleted.status_code == 200, deleted.text
    remaining = client.get("/api/ui/master").json()["program_plans"]
    assert all(int(row["program_version_id"]) != version_id for row in remaining)


def test_init_db_recreates_missing_program_plans_table(client):
    with with_conn() as conn:
        conn.execute(text("DROP TABLE program_plans"))
    db.init_db()
    with with_read_conn() as conn:
        row = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='program_plans'")
        ).fetchone()
    assert row is not None
def test_program_plan_rename_in_place_and_validate_uniqueness(client):
    version = _publish_program_version(client, version="v1.2.0")
    version_id = int(version["id"])
    first = client.post(
        f"/api/ui/program-versions/{version_id}/plans",
        json={"program_plan_name": "PLAN-A"},
    )
    assert first.status_code == 200, first.text
    plan_id = int(first.json()["id"])
    second = client.post(
        f"/api/ui/program-versions/{version_id}/plans",
        json={"program_plan_name": "PLAN-B"},
    )
    assert second.status_code == 200, second.text

    renamed = client.patch(
        f"/api/ui/program-versions/{version_id}/plans/{plan_id}",
        json={"program_plan_name": "  PLAN-A2  "},
    )
    assert renamed.status_code == 200, renamed.text
    body = renamed.json()
    assert int(body["id"]) == plan_id
    assert body["program_plan_name"] == "PLAN-A2"
    assert body["program_code"] == "PROG-1"
    assert body["program_version"] == "v1.2.0"

    plans = client.get("/api/ui/master").json()["program_plans"]
    assert [row["program_plan_name"] for row in plans] == ["PLAN-A2", "PLAN-B"]

    duplicate = client.patch(
        f"/api/ui/program-versions/{version_id}/plans/{plan_id}",
        json={"program_plan_name": "PLAN-B"},
    )
    assert duplicate.status_code == 400
    assert "已存在" in duplicate.json()["detail"]

    blank = client.patch(
        f"/api/ui/program-versions/{version_id}/plans/{plan_id}",
        json={"program_plan_name": "   "},
    )
    assert blank.status_code == 400
    missing = client.patch(
        f"/api/ui/program-versions/{version_id}/plans/999999",
        json={"program_plan_name": "PLAN-X"},
    )
    assert missing.status_code == 404
