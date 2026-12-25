"""设备端治具码查询接口测试。"""

from __future__ import annotations

import pytest

from py_server import seed
from py_server.repositories import fixture_testunit_repo, master_data_repo
from py_server.repositories.base import with_conn


def _prepare_fixtures() -> None:
    """准备识别编号唯一、包含已禁用单元与使用上限的治具数据。"""
    with with_conn() as conn:
        rows = master_data_repo.list_fixtures(conn)
        for row in rows:
            if row["fixture_code"] == "F-NBA-1":
                row.update({
                    "fixture_name": "ICT治具",
                    "fixture_number": "NB-NO-001",
                    "fixture_model": "NB-ICT",
                    "unit_count": 2,
                    "enabled": True,
                    "remark": "主力治具",
                })
            elif row["fixture_code"] == "F-NBB-1":
                row.update({
                    "fixture_number": "NB-NO-002",
                    "enabled": False,
                })
            else:
                row["fixture_number"] = "NB-NO-003"
        master_data_repo.replace_fixtures(conn, rows)

        fixture_id = next(
            int(row["id"])
            for row in master_data_repo.list_fixtures(conn)
            if row["fixture_code"] == "F-NBA-1"
        )
        fixture_testunit_repo.set_fixture_testunit_usage_limit("F-NBA-1", 0, 3, conn=conn)
        fixture_testunit_repo.increment_usage(conn, fixture_id, 0, delta=3)
        fixture_testunit_repo.set_fixture_testunit_enabled("F-NBA-1", 1, False, conn=conn)


def test_fixture_code_lookup_returns_full_fixture_and_testunit_states(client):
    seed.seed(reset=True, with_demo=False)
    _prepare_fixtures()

    response = client.get("/api/fixture/code", params={"fixture_number": "  NB-NO-001  "})

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "success": True,
        "code": "200",
        "message": "查询成功",
        "data": {
            "fixture_code": "F-NBA-1",
            "fixture_name": "ICT治具",
            "fixture_number": "NB-NO-001",
            "fixture_model": "NB-ICT",
            "unit_count": 2,
            "enabled": True,
            "remark": "主力治具",
            "testunit_states": [
                {
                    "fixture_unit_no": 0,
                    "enabled": True,
                    "usage_count": 3,
                    "max_usage_count": 3,
                    "usage_limit_reached": True,
                },
                {
                    "fixture_unit_no": 1,
                    "enabled": False,
                    "usage_count": 0,
                    "max_usage_count": None,
                    "usage_limit_reached": False,
                },
            ],
        },
    }


def test_fixture_code_lookup_returns_disabled_fixture(client):
    seed.seed(reset=True, with_demo=False)
    _prepare_fixtures()

    response = client.get("/api/fixture/code", params={"fixture_number": "NB-NO-002"})

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["fixture_code"] == "F-NBB-1"
    assert body["data"]["enabled"] is False


def test_fixture_code_lookup_returns_not_found_for_deleted_fixture(client):
    seed.seed(reset=True, with_demo=False)
    _prepare_fixtures()
    with with_conn() as conn:
        rows = master_data_repo.list_fixtures(conn)
        kept = [row for row in rows if row["fixture_code"] != "F-NBB-1"]
        master_data_repo.replace_fixtures(conn, kept)

    response = client.get("/api/fixture/code", params={"fixture_number": "NB-NO-002"})

    assert response.status_code == 200
    assert response.json() == {
        "success": False,
        "code": "404",
        "message": "未找到识别编号对应的治具",
        "data": None,
    }


def test_fixture_code_lookup_returns_conflict_for_duplicate_numbers(client):
    seed.seed(reset=True, with_demo=False)

    response = client.get("/api/fixture/code", params={"fixture_number": "1"})

    assert response.status_code == 200
    assert response.json() == {
        "success": False,
        "code": "409",
        "message": "识别编号对应多个治具，请维护唯一识别编号",
        "data": None,
    }


@pytest.mark.parametrize(
    "params",
    [{}, {"fixture_number": ""}, {"fixture_number": "   "}],
)
def test_fixture_code_lookup_rejects_empty_fixture_number(client, params):
    response = client.get("/api/fixture/code", params=params)

    assert response.status_code == 422
