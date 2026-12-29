"""程序下发 / 可信性路由。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from .... import config, constants, db
from ....services import programs as services
from ....domain import FeatureDisabledError
from ....services.common import NotFoundError, ServiceError
from ...schemas import BindingsIn, ProgramStatusIn
from ...device_response import DeviceEnvelope, fail, from_service_error, internal_error, ok

router = APIRouter(tags=["program"])
logger = logging.getLogger(__name__)


@router.get("/api/health", response_model=DeviceEnvelope)
def health() -> dict:
    """返回 API 服务健康状态。"""
    return ok(
        {
            "status": "ok",
            "time": db.utc_now_iso(),
            "database": str(config.db_path()),
        },
        "服务在线",
    )


@router.get(f"{constants.PROGRAM_ROUTE_PREFIX}/{{filename}}", response_model=None)
def download_program_file(filename: str) -> FileResponse | JSONResponse:
    """下载程序文件；仅允许未删除且启用版本归属的文件。"""
    try:
        target = services.resolve_program_download(filename)
    except FeatureDisabledError as exc:
        return JSONResponse(status_code=403, content=fail("403", str(exc)))
    except ServiceError:
        raise
    return FileResponse(target, filename=target.name)


@router.get("/api/program", response_model=DeviceEnvelope)
def get_program(
    device_id: str = Query(..., min_length=1),
    product: str | None = Query(default=None),
    component_code: str | None = Query(default=None),
    process_code: str | None = Query(default=None),
    step_no: str | None = Query(default=None),
    barcode: str | None = Query(default=None),
    program_code: str | None = Query(default=None),
    program_version: str | None = Query(default=None),
    program_plan_name: str | None = Query(default=None),
) -> dict | JSONResponse:
    """返回设备当前可用程序信息；旧 product 参数保持兼容。"""
    try:
        info = services.get_program_for_device(
            device_id,
            product,
            component_code=component_code,
            process_code=process_code,
            step_no=step_no,
            barcode=barcode,
            program_code=program_code,
            program_version=program_version,
            program_plan_name=program_plan_name,
        )
    except FeatureDisabledError as exc:
        return JSONResponse(status_code=200, content=fail("403", str(exc)))
    except ServiceError as exc:
        return JSONResponse(status_code=200, content=from_service_error(exc))
    except Exception as exc:
        logger.exception("get program failed")
        return JSONResponse(status_code=500, content=internal_error("获取程序失败", exc))
    return ok(
        {
            "device_id": device_id,
            "product": info.get("product") or "",
            "program_code": info.get("program_code") or "",
            "program_plan_name": info.get("program_plan_name") or "",
            "program_version": info.get("program_version") or "",
            "download_url": info.get("download_url") or "",
            "sha256": info.get("sha256") or "",
            "manifest_hash": info.get("manifest_hash") or "",
            "manifest": info.get("manifest"),
            "server_time": db.utc_now_iso(),
        },
        "查询成功",
    )


@router.post("/api/program/status", response_model=DeviceEnvelope)
def post_program_status(payload: ProgramStatusIn) -> dict | JSONResponse:
    """接收设备程序状态上报并返回可信性判定结果。"""
    try:
        result = services.report_program_status(
            device_id=payload.device_id,
            product=payload.product,
            reported_version=payload.program_version,
            reported_manifest_hash=payload.manifest_hash,
            sha256_ok=payload.sha256_ok,
        )
    except ServiceError as exc:
        return JSONResponse(status_code=200, content=from_service_error(exc))
    except Exception as exc:
        logger.exception("program status report failed")
        return JSONResponse(status_code=500, content=internal_error("程序状态上报失败", exc))
    return ok(result, "程序状态上报成功")


# --- UI 只读/配置接口 ---
@router.get("/api/ui/bindings")
def ui_list_bindings() -> list[dict]:
    """执行 ui_list_bindings。"""
    return services.list_bindings()


@router.post("/api/ui/bindings")
def ui_replace_bindings(payload: BindingsIn) -> dict:
    """执行 ui_replace_bindings。"""
    return {"count": services.replace_bindings(payload.rows)}


@router.get("/api/ui/program/drift")
def ui_program_drift() -> list[dict]:
    """执行 ui_program_drift。"""
    return services.program_drift()


@router.get("/api/ui/program/pulls")
def ui_program_pulls(limit: int = 30) -> list[dict]:
    """执行 ui_program_pulls。"""
    return services.list_program_pulls(limit)


@router.get("/api/ui/program/status-logs")
def ui_program_status_logs(limit: int = 30) -> list[dict]:
    """执行 ui_program_status_logs。"""
    return services.list_program_status_logs(limit)


@router.post("/api/ui/programs")
def ui_create_program(
    program_code: str = Form(..., min_length=1),
    program_name: str = Form(..., min_length=1),
    enabled: bool = Form(True),
    remark: str = Form(""),
) -> dict:
    """新增程序主数据。"""
    return services.create_program(
        program_code=program_code,
        program_name=program_name,
        enabled=enabled,
        remark=remark,
    )


@router.post("/api/ui/program-versions")
async def ui_create_program_version(
    program_code: str = Form(..., min_length=1),
    program_version: str = Form(..., min_length=1),
    version_description: str = Form(""),
    enabled: bool = Form(True),
    file: UploadFile = File(...),
) -> dict:
    """新增程序版本：校验 .7z、计算清单并写入程序版本。"""
    content = await file.read()
    return services.publish_program_file(
        program_code=program_code,
        program_version=program_version,
        version_description=version_description,
        enabled=enabled,
        filename=file.filename or "program.bin",
        content=content,
    )
