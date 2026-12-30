"""FastAPI 应用实例：异常处理、静态目录挂载、路由注册。"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .. import config, db
from .websocket.dashboard import dashboard_websocket, run_dashboard_broadcaster
from .routers.common import interlock
from .routers.device import control, fixture, program, test_result, workpiece_check_in, workpiece_inbound
from .routers.device import open_variables
from .routers.device import workpiece_context
from .routers.ui import dashboard, dashboard_devices, feature_modules, master_data, product_query, users
from ..domain import FeatureDisabledError
from ..services.common import ServiceError


@asynccontextmanager
async def lifespan(_: FastAPI):
    """初始化数据库并启动看板 WebSocket 广播任务。"""
    db.init_db()
    config.program_dir()
    broadcaster = asyncio.create_task(run_dashboard_broadcaster())
    try:
        yield
    finally:
        broadcaster.cancel()
        await asyncio.gather(broadcaster, return_exceptions=True)


app = FastAPI(
    title="旁路式小型 MES · 设备接口",
    version="0.1.0",
    description="设备乙方内部使用：程序下发、测试结果上报、工序锁、开放变量。",
    lifespan=lifespan,
    docs_url=None,
)


def ui_page_response(path: Path) -> FileResponse:
    """返回 /ui/ 页面文件；统一禁用浏览器缓存，保证前端代码更新后立即生效。"""
    return FileResponse(path, headers={"Cache-Control": "no-cache"})


class NoCacheStaticFiles(StaticFiles):
    """静态文件挂载；响应统一带 Cache-Control: no-cache，浏览器每次校验版本（304 仍可用）。"""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response

app.mount("/static/swagger", StaticFiles(directory=config.swagger_static_dir()), name="swagger_static")
app.add_api_websocket_route("/ws/dashboard", dashboard_websocket)


@app.get("/", include_in_schema=False)
def root_redirect() -> RedirectResponse:
    """默认进入原生测试数据看板。"""
    return RedirectResponse(url="/ui/dashboard/")


@app.get("/ui/", include_in_schema=False)
def ui_root_redirect() -> RedirectResponse:
    """默认进入 UI 首页看板。"""
    return RedirectResponse(url="/ui/dashboard/")


@app.get("/ui/dashboard/", include_in_schema=False)
def dashboard_page() -> FileResponse:
    """返回原生测试数据看板 HTML。"""
    return ui_page_response(config.ui_dir() / "dashboard" / "index.html")


@app.get("/ui/workbench/", include_in_schema=False)
def workbench_page() -> FileResponse:
    """返回原生工位操作台 HTML。"""
    return ui_page_response(config.ui_dir() / "workbench" / "index.html")


@app.get("/ui/product-query/", include_in_schema=False)
def product_query_page() -> FileResponse:
    """返回原生产品查询 HTML。"""
    return ui_page_response(config.ui_dir() / "product-query" / "index.html")


@app.get("/ui/variables/", include_in_schema=False)
def variables_page() -> FileResponse:
    """返回原生开放性变量 HTML。"""
    return ui_page_response(config.ui_dir() / "variables" / "index.html")


@app.get("/ui/process-resources/", include_in_schema=False)
def process_resources_page() -> FileResponse:
    """返回原生工艺与资源 HTML。"""
    return ui_page_response(config.ui_dir() / "process-resources" / "index.html")


@app.get("/ui/feature-modules/", include_in_schema=False)
def feature_modules_page() -> FileResponse:
    """返回原生功能模块配置 HTML。"""
    return ui_page_response(config.ui_dir() / "feature-modules" / "index.html")


app.mount("/ui", NoCacheStaticFiles(directory=config.ui_dir(), html=True), name="ui")


@app.get("/docs", include_in_schema=False)
def swagger_docs():
    """本地 Swagger UI；JS/CSS/favicon 均由本服务提供，不依赖外网 CDN。"""
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=f"{app.title} - Swagger UI",
        swagger_js_url="/static/swagger/swagger-ui-bundle.js",
        swagger_css_url="/static/swagger/swagger-ui.css",
        swagger_favicon_url="/static/swagger/favicon.png",
    )


@app.exception_handler(ServiceError)
async def service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
    """执行 service_error_handler。"""
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(FeatureDisabledError)
async def feature_disabled_error_handler(_: Request, exc: FeatureDisabledError) -> JSONResponse:
    """功能模块关闭时统一返回 403 JSON。"""
    return JSONResponse(status_code=403, content={"detail": str(exc)})


# 设备接口
app.include_router(control.router)
app.include_router(fixture.router)
app.include_router(program.router)
app.include_router(test_result.router)
app.include_router(workpiece_check_in.router)
app.include_router(workpiece_inbound.router)
app.include_router(workpiece_context.router)
# 共同接口
app.include_router(interlock.router)
app.include_router(open_variables.router)
# UI 接口
app.include_router(dashboard.router)
app.include_router(feature_modules.router)
app.include_router(dashboard_devices.router)
app.include_router(master_data.router)
app.include_router(product_query.router)
app.include_router(users.router)
