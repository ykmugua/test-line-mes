"""架构验收：domain 无框架依赖；repositories 之外无 SQL；服务按职责拆分。"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "py_server"
FORBIDDEN = {"sqlalchemy", "fastapi", "sqlite3"}


def test_domain_has_no_framework_imports():
    for path in (SRC / "domain").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in FORBIDDEN, path
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in FORBIDDEN, path


def test_no_runtime_sql_outside_repositories():
    keywords = ("SELECT ", "INSERT ", "UPDATE ", "DELETE ", "CREATE TABLE", "ON CONFLICT")
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        if rel.startswith("repositories/") or rel == "engine.py":
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip().upper()
            assert not any(stripped.startswith(kw) for kw in keywords), (rel, lineno, line)


def test_dashboard_devices_table_fields():
    """设备看板配置存于 mes.db 的 dashboard_devices 表。"""
    src = (SRC / "repositories" / "dashboard_device_repo.py").read_text(encoding="utf-8")
    assert "dashboard_devices" in src
    for field in ("process_id", "process_code", "device_id", "device_code", "visible", "sort_order"):
        assert field in src
    for removed_field in ("name", "enable", "step_no", "step_name"):
        assert removed_field not in src
    engine_src = (SRC / "engine.py").read_text(encoding="utf-8")
    assert 'ForeignKeyConstraint(["process_id"], ["processes.id"]' in engine_src
    assert 'ForeignKeyConstraint(["device_id"], ["devices.id"]' in engine_src


def test_dashboard_repo_sql_excludes_untrusted():
    """验收 5：看板以测试记录为准，并按设备程序状态区分可信数据。"""
    from py_server.repositories import dashboard_repo

    src = inspect.getsource(dashboard_repo.snapshot)
    assert "trusted_records" in src


def test_report_query_orchestration_lives_in_repository():
    """测试报告跨库扫描/筛选属于 repository；路由只做参数与响应。"""
    router = (SRC / "api" / "routers" / "ui" / "product_query.py").read_text(encoding="utf-8")
    store = (SRC / "repositories" / "report_query_store.py").read_text(encoding="utf-8")
    assert "report_query_store." in router
    assert "SELECT " not in router.upper()
    for name in ("report_engines", "filter_options", "query_reports", "latest_traycodes"):
        assert f"def {name}" in store


def test_service_package_is_split_by_responsibility():
    """服务层按业务责任拆分，不再堆在单个 services.py。"""
    assert not (SRC / "services.py").exists()
    services = SRC / "services"
    assert (services / "__init__.py").exists()
    for name in ("common", "programs", "operations", "dashboard", "variables", "workpieces", "workbench", "flows"):
        assert (services / f"{name}.py").exists(), name


def test_shared_runtime_values_are_centralized():
    """角色、流程状态和缺失值不得在业务层重新定义。"""
    from py_server import constants

    assert constants.MISSING_TRAYCODE == constants.MISSING_VALUE == "/"
    assert constants.FLOW_STEP_START in constants.INTERNAL_FLOW_STEP_NOS
    assert constants.NEXT_LOCK in constants.INTERNAL_FLOW_STEP_NOS
    assert constants.NEXT_END in constants.INTERNAL_FLOW_STEP_NOS


def test_test_record_detail_schema_uses_shared_column_contract():
    """数据库明细表和 CSV 导出共享同一字段顺序。"""
    from py_server import constants, engine

    assert tuple(engine.test_record_details.c.keys()) == constants.TEST_RECORD_DETAIL_COLUMNS
