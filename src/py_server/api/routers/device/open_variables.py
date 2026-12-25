"""三层开放变量数据接口。"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .... import open_variables
from ....repositories import open_variable_repo
from ...device_response import DeviceEnvelope, fail, internal_error, ok

router = APIRouter(tags=["open_variables"])
logger = logging.getLogger(__name__)


class OpenVariablesPatch(BaseModel):
    """开放变量批量更新请求。"""
    set: dict[str, Any] = Field(default_factory=dict)
    delete: list[str] = Field(default_factory=list)


@router.get("/api/open-variables/query", response_model=DeviceEnvelope)
def query_open_variables(
    path: Annotated[str | None, Query(description="点分路径；不传返回完整数据")] = None,
) -> dict | JSONResponse:
    """按路径读取开放变量；支持叶子、子树和全量。"""
    try:
        if path is None or path == "":
            return ok(open_variable_repo.load(), "查询成功")
        rows = open_variable_repo.list_rows()
        exact = next((row for row in rows if row["name"] == path), None)
        if exact is not None:
            return ok(exact["value"], "查询成功")
        subtree = open_variable_repo.load(prefix=path)
        if not subtree:
            return fail("404", f'path "{path}" not found')
        return ok(subtree, "查询成功")
    except open_variables.PathNotFound:
        return fail("404", f'path "{path}" not found')
    except ValueError as exc:
        return fail("400", str(exc))
    except Exception as exc:
        logger.exception("open variables query failed")
        return JSONResponse(status_code=500, content=internal_error("查询开放变量失败", exc))


@router.patch("/api/open-variables/update", response_model=DeviceEnvelope)
def update_open_variables(payload: Annotated[OpenVariablesPatch, Body()]) -> dict | JSONResponse:
    """按路径批量设置和删除开放变量，返回更新后的完整数据。"""
    try:
        for path in payload.set:
            open_variables.validate_path(path)
        for path in payload.delete:
            open_variables.validate_path(path)
        for path, value in payload.set.items():
            open_variable_repo.set_value(path, value)
        for path in payload.delete:
            open_variable_repo.delete_path(path)
    except ValueError as exc:
        return fail("400", str(exc))
    except Exception as exc:
        logger.exception("open variables update failed")
        return JSONResponse(status_code=500, content=internal_error("更新开放变量失败", exc))
    return ok(open_variable_repo.load(), "更新成功")


@router.get("/api/ui/open-variables")
def ui_list_open_variables(prefix: str = "") -> dict:
    """UI 列表：按叶子返回开放变量行，保持页面接口既有格式。"""
    return {"code": 0, "data": open_variable_repo.list_rows(prefix=prefix)}
