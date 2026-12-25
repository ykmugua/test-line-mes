"""治具主数据只读查询服务。"""

from __future__ import annotations

from typing import Any

from ..repositories import master_data_repo


def find_fixtures_by_number(fixture_number: str) -> list[dict[str, Any]]:
    """按治具识别编号查询未删除治具；返回完整治具信息与测试单元状态。"""
    return master_data_repo.find_fixtures_by_number(fixture_number)
