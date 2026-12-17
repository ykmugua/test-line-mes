"""pytest 公共夹具：每个测试使用独立的临时数据库与程序目录。"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.helpers import SHA_A, SHA_B

PYTEST_TMP_DIR = Path(__file__).resolve().parents[1] / ".pytest_tmp"
TEST_MASTER_SEED_FILE = Path(__file__).resolve().parent / "fixtures" / "master_data.json"
_WORKER_TMP_ROOT: Path | None = None


def pytest_configure(config: pytest.Config) -> None:
    """把 pytest 临时目录固定到项目内，并让并行 worker 各自使用独立目录。"""
    global _WORKER_TMP_ROOT
    worker_root = PYTEST_TMP_DIR / f"run-{os.getpid()}"
    worker_root.mkdir(parents=True, exist_ok=True)
    _WORKER_TMP_ROOT = worker_root
    config.option.basetemp = str(worker_root)


def pytest_sessionfinish(session, exitstatus) -> None:
    """测试结束后清理当前 worker 的临时根目录。"""
    if _WORKER_TMP_ROOT is not None:
        shutil.rmtree(_WORKER_TMP_ROOT, ignore_errors=True)


@pytest.fixture()
def isolated(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("MES_DATA_DIR", str(data_dir))
    monkeypatch.setenv("MES_DB_PATH", str(data_dir / "mes.db"))
    monkeypatch.setenv("MES_PROGRAM_DIR", str(data_dir / "programs"))
    monkeypatch.setenv("MES_API_PUBLIC_BASE", "http://testserver")
    monkeypatch.setenv("MES_TZ", "Asia/Shanghai")
    monkeypatch.setenv("MES_MASTER_SEED_FILE", str(TEST_MASTER_SEED_FILE))

    from py_server import db

    db.reset_for_tests()
    db.init_db()
    yield data_dir
    db.reset_for_tests()


@pytest.fixture()
def client(isolated):
    from py_server.api import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def bench(isolated):
    """演示主数据 + 前道关系 TEST-01 -> TEST-02 -> TEST-03。"""
    from py_server import seed, services
    from sqlalchemy import text
    from py_server.repositories.base import with_conn

    seed.seed(reset=True, with_demo=False)
    with with_conn() as conn:
        conn.execute(text("DELETE FROM variables"))
    services.replace_upstream_rules(
        [
            {"product": "", "device_id": "TEST-02", "upstream_device_id": "TEST-01"},
            {"product": "", "device_id": "TEST-03", "upstream_device_id": "TEST-02"},
        ]
    )
    return {"sha": SHA_A, "sha_b": SHA_B, "devices": ("TEST-01", "TEST-02", "TEST-03")}


@pytest.fixture()
def seeded_master(isolated):
    """只写入主数据，不写入演示业务数据。"""
    from py_server import seed

    seed.seed(reset=True, with_demo=False)
    return isolated


@pytest.fixture()
def seeded(isolated):
    """写入与 `python -m py_server.seed --demo` 相同的演示数据。"""
    from py_server import seed

    seed.seed(reset=True, with_demo=True)
    return isolated
