"""测试结果上报路由：仅保留 V1.3 整单上传主接口。"""

from __future__ import annotations

import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ...device_response import DeviceEnvelope, fail, internal_error, ok
from ...websocket.dashboard import dashboard_events
from ....domain import FeatureDisabledError
from ....application.upload_test_result_v1 import (
    UploadConflictError,
    UploadValidationError,
    execute as upload_execute,
)
from ...schemas_v1 import TestResultUploadIn

router = APIRouter(tags=["test_result"])
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# V1.3：整单测试结果上传（机台主接口）
# ---------------------------------------------------------------------------
@router.post("/api/v1/test-results", response_model=DeviceEnvelope)
async def post_test_results_v1(
    payload: TestResultUploadIn,
):
    """整单测试结果上报；按协议返回 {success,code,message,data} 信封。"""
    try:
        body = payload.model_dump()
        upload_execute(payload=body)
    except FeatureDisabledError as exc:
        return JSONResponse(status_code=200, content=fail("403", str(exc)))
    except UploadValidationError as exc:
        reason = str(exc) or "测试报告上传失败"
        return JSONResponse(
            status_code=200,
            content=fail("400", f"测试报告上传失败：{reason}"),
        )
    except UploadConflictError:
        return JSONResponse(status_code=200, content=fail("400", "测试报告上传失败"))
    except Exception as exc:
        logger.exception("test result upload failed")
        return JSONResponse(
            status_code=500,
            content=internal_error("测试报告上传失败", exc),
        )

    dashboard_events.notify("statistics")
    return ok(None, "测试报告上传成功")
