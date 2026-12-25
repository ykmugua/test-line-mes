"""治具码查询设备接口。"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from ...device_response import internal_error
from ...schemas_fixture import (
    FixtureLookupData,
    FixtureLookupOut,
    FixtureTestunitStateOut,
)
from ....services import fixtures as services

router = APIRouter(tags=["device"])


def _fixture_data(row: dict) -> FixtureLookupData:
    """把仓储行转换为设备端治具查询响应数据。"""
    fixture_model = row.get("fixture_model")
    return FixtureLookupData(
        fixture_code=str(row.get("fixture_code") or ""),
        fixture_name=str(row.get("fixture_name") or ""),
        fixture_number=str(row.get("fixture_number") or "").strip(),
        fixture_model=None if fixture_model is None else str(fixture_model),
        unit_count=int(row.get("unit_count") or 1),
        enabled=bool(row.get("enabled")),
        remark=str(row.get("remark") or ""),
        testunit_states=[
            FixtureTestunitStateOut(
                fixture_unit_no=int(state.get("fixture_unit_no") or 0),
                enabled=bool(state.get("enabled", True)),
                usage_count=int(state.get("usage_count") or 0),
                max_usage_count=(
                    None
                    if state.get("max_usage_count") is None
                    else int(state.get("max_usage_count"))
                ),
                usage_limit_reached=bool(state.get("usage_limit_reached")),
            )
            for state in (row.get("testunit_states") or [])
        ],
    )


@router.get("/api/fixture/code", response_model=FixtureLookupOut)
def get_fixture_code(
    fixture_number: Annotated[
        str,
        Query(min_length=1, pattern=r"\S", description="治具识别编号（去除首尾空格后精确匹配）"),
    ],
) -> FixtureLookupOut | JSONResponse:
    """按治具识别编号查询治具码及完整治具信息。"""
    try:
        matches = services.find_fixtures_by_number(fixture_number)
    except Exception as exc:
        logging.getLogger(__name__).exception("fixture lookup failed")
        return JSONResponse(
            status_code=500,
            content=internal_error("治具查询失败", exc),
        )

    if not matches:
        return FixtureLookupOut(
            success=False,
            code="404",
            message="未找到识别编号对应的治具",
            data=None,
        )
    if len(matches) > 1:
        return FixtureLookupOut(
            success=False,
            code="409",
            message="识别编号对应多个治具，请维护唯一识别编号",
            data=None,
        )
    return FixtureLookupOut(
        success=True,
        code="200",
        message="查询成功",
        data=_fixture_data(matches[0]),
    )
