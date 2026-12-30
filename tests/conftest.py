"""pytest 公共夹具：每个测试使用独立的临时数据库与程序目录。"""

from __future__ import annotations

import os
import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.helpers import SHA_A, SHA_B

PYTEST_TMP_DIR = Path(__file__).resolve().parents[1] / ".pytest_tmp"
TEST_MASTER_SEED_FILE = Path(__file__).resolve().parent / "fixtures" / "master_data.json"
_WORKER_TMP_ROOT: Path | None = None


@dataclass
class _TestDatabase:
    data_dir: Path
    template: str | None = None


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


def _set_mes_env(monkeypatch: pytest.MonkeyPatch, data_dir: Path) -> None:
    monkeypatch.setenv("MES_DATA_DIR", str(data_dir))
    monkeypatch.setenv("MES_DB_PATH", str(data_dir / "mes.db"))
    monkeypatch.setenv("MES_PROGRAM_DIR", str(data_dir / "programs"))
    monkeypatch.setenv("MES_API_PUBLIC_BASE", "http://testserver")
    monkeypatch.setenv("MES_TZ", "Asia/Shanghai")
    monkeypatch.setenv("MES_MASTER_SEED_FILE", str(TEST_MASTER_SEED_FILE))


def _dispose_current_database() -> None:
    """关闭当前数据库连接并清空 engine 缓存。"""
    from py_server import db, engine

    engine.get_engine().dispose()
    db.reset_for_tests()


def _checkpoint_sqlite(db_path: Path) -> None:
    """确认模板库已结束写入并尽量截断 WAL，保证后续只复制主库文件即可。"""
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    finally:
        conn.close()
    if row is not None and row[0]:
        raise RuntimeError(f"SQLite WAL checkpoint failed for {db_path}: {row}")


def _populate_blank() -> None:
    from py_server import db

    db.init_db()


def _populate_master() -> None:
    from py_server import db, seed

    db.init_db()
    seed.seed(reset=True, with_demo=False)


def _populate_checkin() -> None:
    """主数据 + 进站校验使用的设备型号、治具和工位治具关系。"""
    from py_server.repositories import master_data_repo, process_resource_repo
    from py_server.repositories.base import with_conn

    _populate_master()
    with with_conn() as conn:
        devices = master_data_repo.list_devices(conn)
        for device in devices:
            if device["device_id"] == "TEST-01":
                device["device_model"] = "DM-T01"
        master_data_repo.replace_devices(conn, devices)

        fixtures = [
            {
                "fixture_code": "F1002",
                "fixture_name": "治具 F1002",
                "fixture_number": "N1002",
                "fixture_model": "NB-T01",
                "unit_count": 2,
                "enabled": 1,
                "remark": "",
            },
            {
                "fixture_code": "F9999",
                "fixture_name": "治具 F9999",
                "fixture_number": "N9999",
                "fixture_model": "NB-OTHER",
                "unit_count": 1,
                "enabled": 1,
                "remark": "",
            },
        ]
        master_data_repo.replace_fixtures(conn, fixtures)

        fixtures_rows = process_resource_repo.list_process_step_station_fixtures(conn)
        kept = [
            row for row in fixtures_rows
            if not (
                row["process_code"] == "PROC-001"
                and str(row["step_no"]) == "1"
                and row["device_model"] == "DM-T01"
            )
        ]
        kept.extend([
            {
                "process_code": "PROC-001",
                "step_no": "1",
                "device_model": "DM-T01",
                "station_no": 0,
                "fixture_model": "NB-T01",
            },
            {
                "process_code": "PROC-001",
                "step_no": "1",
                "device_model": "DM-T01",
                "station_no": 1,
                "fixture_model": "NB-OTHER",
            },
        ])
        process_resource_repo.replace_process_step_station_fixtures(conn, kept)


def _populate_demo() -> None:
    from py_server import db, seed

    db.init_db()
    seed.seed(reset=True, with_demo=True)


def _populate_bench() -> None:
    from sqlalchemy import text

    from py_server import db, seed, services
    from py_server.repositories.base import with_conn

    db.init_db()
    seed.seed(reset=True, with_demo=False)
    with with_conn() as conn:
        conn.execute(text("DELETE FROM variables"))
    services.replace_upstream_rules(
        [
            {"product": "", "device_id": "TEST-02", "upstream_device_id": "TEST-01"},
            {"product": "", "device_id": "TEST-03", "upstream_device_id": "TEST-02"},
        ]
    )


def _build_template(root: Path, name: str, populate: Callable[[], None]) -> Path:
    template_dir = root / name
    template_dir.mkdir(parents=True)
    with pytest.MonkeyPatch.context() as monkeypatch:
        _dispose_current_database()
        _set_mes_env(monkeypatch, template_dir)
        populate()
        _dispose_current_database()
        _checkpoint_sqlite(template_dir / "mes.db")
    return template_dir


@pytest.fixture(scope="session")
def _db_templates(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """每个 xdist worker 建立一次只读模板库。"""
    # 先触发 pytest 对 basetemp 的一次性初始化/清理，再写入模板，避免模板被清掉。
    tmp_path_factory.getbasetemp()
    if _WORKER_TMP_ROOT is None:
        raise RuntimeError("pytest_configure 未初始化 worker 临时目录")
    templates_root = _WORKER_TMP_ROOT / "db-templates"
    if templates_root.exists():
        shutil.rmtree(templates_root)
    templates_root.mkdir(parents=True)
    return {
        "blank": _build_template(templates_root, "blank", _populate_blank),
        "master": _build_template(templates_root, "master", _populate_master),
        "demo": _build_template(templates_root, "demo", _populate_demo),
        "bench": _build_template(templates_root, "bench", _populate_bench),
        "checkin": _build_template(templates_root, "checkin", _populate_checkin),
    }


def _load_template(test_db: _TestDatabase, templates: dict[str, Path], name: str) -> None:
    """把命名模板复制到当前测试的独立数据目录。"""
    if test_db.template == name:
        return
    _dispose_current_database()
    data_dir = test_db.data_dir
    data_dir.mkdir(parents=True, exist_ok=True)
    for filename in ("mes.db", "mes.db-wal", "mes.db-shm"):
        candidate = data_dir / filename
        if candidate.exists():
            candidate.unlink()
    programs_dir = data_dir / "programs"
    if programs_dir.is_dir():
        shutil.rmtree(programs_dir)
    elif programs_dir.exists():
        programs_dir.unlink()

    template_dir = templates[name]
    shutil.copy2(template_dir / "mes.db", data_dir / "mes.db")
    template_programs = template_dir / "programs"
    if template_programs.is_dir():
        shutil.copytree(template_programs, programs_dir)
    from py_server import db

    db.reset_for_tests()
    test_db.template = name


def _ensure_blank_template(test_db: _TestDatabase, templates: dict[str, Path]) -> None:
    """只在测试尚未加载专用模板时复制空库。"""
    if test_db.template is None:
        _load_template(test_db, templates, "blank")


@pytest.fixture()
def _test_db(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    _set_mes_env(monkeypatch, data_dir)
    test_db = _TestDatabase(data_dir=data_dir)
    yield test_db
    _dispose_current_database()


@pytest.fixture()
def isolated(_test_db, _db_templates):
    _ensure_blank_template(_test_db, _db_templates)
    yield _test_db.data_dir


@pytest.fixture()
def client(_test_db, _db_templates):
    _ensure_blank_template(_test_db, _db_templates)
    from py_server.api import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def bench(_test_db, _db_templates):
    """演示主数据 + 前道关系 TEST-01 -> TEST-02 -> TEST-03。"""
    _load_template(_test_db, _db_templates, "bench")
    return {"sha": SHA_A, "sha_b": SHA_B, "devices": ("TEST-01", "TEST-02", "TEST-03")}


@pytest.fixture()
def seeded_master(_test_db, _db_templates):
    """只写入主数据，不写入演示业务数据。"""
    _load_template(_test_db, _db_templates, "master")
    return _test_db.data_dir


@pytest.fixture()
def checkin_seeded(_test_db, _db_templates):
    """加载进站校验所需的独立模板库。"""
    _load_template(_test_db, _db_templates, "checkin")
    return _test_db.data_dir


@pytest.fixture()
def seeded(_test_db, _db_templates):
    """写入与 `python -m py_server.seed --demo` 相同的演示数据。"""
    _load_template(_test_db, _db_templates, "demo")
    return _test_db.data_dir