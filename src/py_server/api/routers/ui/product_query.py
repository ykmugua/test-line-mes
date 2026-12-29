"""产品查询、追溯与工位操作台接口。

路由保持很薄：参数声明 + 调用 service/repository；跨库扫描与数据组装在
repositories/report_query_store.py，业务校验在 services/application。
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Query

from ...websocket.dashboard import dashboard_events
from .... import config, report_csv_export, services
from ....repositories import active_product_repo, master_data_repo, product_flow_store, report_query_store
from ....services.common import NotFoundError, ValidationError
from ....services.feature_modules import require_enabled as require_feature
from ...schemas_workbench import WorkpieceDownlineIn, WorkpieceReleaseIn
from ..common.batch import batch_response, validate_batch_keys
from ...schemas import (WorkbenchInboundIn, TrayUnbindBatchIn, WorkbenchTrayUnbindIn, WorkpieceDownlineBatchIn, WorkpieceReleaseBatchIn)

router = APIRouter(tags=["product_query"])


@router.get("/api/ui/product/options")
def ui_product_options() -> list[str]:
    """执行 ui_product_options。"""
    return services.distinct_products()


@router.get("/api/ui/product/workpieces")
def ui_query_workpieces(
    product: str | None = Query(default=None),
    workpiece: str | None = Query(default=None),
    device: str | None = Query(default=None),
    board_status: str | None = Query(default=None),
    current_step: str | None = Query(default=None),
    test_step: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    limit: int = Query(default=200),
) -> list[dict]:
    """执行 ui_query_workpieces。"""
    require_feature("flow")
    return services.query_workpieces(
        product=product, workpiece=workpiece, device=device,
        board_status=board_status, current_step=current_step, test_step=test_step,
        date_from=date_from, date_to=date_to, limit=limit,
    )


@router.get("/api/ui/product/workpiece/{workpiece}/detail")
def ui_workpiece_detail(workpiece: str) -> dict:
    """执行 ui_workpiece_detail。"""
    require_feature("flow")
    data = services.workpiece_detail(workpiece)
    if data is None:
        raise NotFoundError(f"工件 {workpiece} 不存在")
    return data


@router.get("/api/ui/product/workpiece/{workpiece}/history")
def ui_workpiece_history(workpiece: str) -> dict:
    """执行 ui_workpiece_history。"""
    require_feature("flow")
    return {
        "tests": services.workpiece_test_history(workpiece),
        "unlocks": services.workpiece_unlock_history(workpiece),
    }


@router.get("/api/ui/product/route/{component_code}")
def ui_product_route(component_code: str) -> dict:
    """执行 ui_product_route。"""
    require_feature("flow")
    return services.product_route_detail(component_code)


@router.get("/api/ui/product/report-index")
def ui_report_index(
    barcode: str | None = Query(default=None),
    step_no: str | None = Query(default=None),
) -> list[dict]:
    """执行 ui_report_index。"""
    require_feature("test_report")
    from ....repositories import flow_store

    if barcode:
        record_ids = flow_store.list_test_record_ids(barcode)
        return report_query_store.list_report_index_by_ids(record_ids, step_no=step_no)
    return []


@router.get("/api/ui/product/report-csv/templates")
def ui_report_csv_templates() -> dict:
    """列出测试报告 CSV 模板。"""
    require_feature("test_report")
    return {"templates": [path.name for path in report_csv_export.list_templates()]}


@router.get("/api/ui/product/report-csv")
def ui_report_csv(
    record_id: int = Query(..., ge=1),
    template: str = Query(min_length=1),
    step_no: str | None = Query(default=None),
) -> dict:
    """按模板生成指定测试报告的 CSV 内容。"""
    require_feature("test_report")
    report = report_query_store.get_report(record_id)
    if report is None:
        raise NotFoundError(f"测试记录 {record_id} 不存在")
    templates = {path.name: path for path in report_csv_export.list_templates()}
    template_path = templates.get(Path(template).name)
    if template_path is None:
        raise ValidationError(f"CSV 模板不存在：{template}")
    details = report_query_store.list_details(str(record_id), step_no=step_no)
    content = report_csv_export.render_csv(report, details, template_path)
    return {
        "filename": report_csv_export.csv_download_name(report),
        "content": content,
    }


@router.get("/api/ui/product/report-details")
def ui_report_details(
    record_id: int = Query(..., ge=1),
    step_no: str | None = Query(default=None),
) -> list[dict]:
    """按 test_records 主键读取 test_record_details。"""
    require_feature("test_report")
    return report_query_store.list_details(str(record_id), step_no=step_no)


@router.get("/api/ui/product/report-traycodes")
def ui_report_traycodes() -> list[dict]:
    """按产品条码返回最后一次测试上报的托盘码（产品查询展示用）。"""
    require_feature("test_report")
    return report_query_store.latest_traycodes()


@router.get("/api/ui/product/report-filter-options")
def ui_report_filter_options() -> dict:
    """测试报告筛选选项：产品/条码/设备/治具/工序来自 test_records。"""
    require_feature("test_report")
    return report_query_store.filter_options()


@router.get("/api/ui/product/report-query")
def ui_report_query(
    barcode: str | None = Query(default=None),
    component_code: str | None = Query(default=None),
    process_code: str | None = Query(default=None),
    step_no: str | None = Query(default=None),
    device_code: str | None = Query(default=None),
    fixture_code: str | None = Query(default=None),
    result: int | None = Query(default=None, ge=0, le=1),
    is_final_report: int | None = Query(default=None, ge=0, le=1),
    quick_search: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=0),
) -> list[dict]:
    """按新版 test_records 业务快照字段查询测试报告。"""
    require_feature("test_report")
    try:
        return report_query_store.query_reports(
            barcode=barcode,
            component_code=component_code,
            process_code=process_code,
            step_no=step_no,
            device_code=device_code,
            fixture_code=fixture_code,
            result=result,
            is_final_report=is_final_report,
            quick_search=quick_search,
            limit=limit,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


@router.get("/api/ui/product/flow-filter-options")
def ui_flow_filter_options() -> dict:
    """工件流转筛选选项：条码/产品/工艺/载具号均来自全库去重。"""
    require_feature("flow")
    return product_flow_store.filter_options()


@router.get("/api/ui/product/flow-overview")
def ui_product_flow_overview(
    barcode: str | None = Query(default=None),
    component_code: str | None = Query(default=None),
    tray_code: str | None = Query(default=None),
    tray_slot: str | None = Query(default=None),
    last_test_device_id: str | None = Query(default=None),
    last_test_device_code: str | None = Query(default=None),
    flow_status: str | None = Query(default=None),
    current_step: str | None = Query(default=None),
    process_code: str | None = Query(default=None),
    quick_search: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=0),
) -> list[dict]:
    """查询工件流转台账；无条件默认最近 50 条，有条件返回全部匹配。"""
    require_feature("flow")
    try:
        return product_flow_store.list_overview(
            barcode=barcode,
            componentcode=component_code,
            traycode=tray_code,
            device=last_test_device_code or last_test_device_id,
            board_status=flow_status,
            current_step=current_step,
            tray_slot=tray_slot, process_code=process_code,
            quick_search=quick_search,
            limit=limit,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


@router.get("/api/ui/product/active-products")
def ui_list_active_products(
    barcode: str | None = Query(default=None),
    traycode: str | None = Query(default=None),
) -> list[dict]:
    """列出 flow_active_products 中维护的当前在制产品。"""
    require_feature("flow")
    return active_product_repo.list_active(barcode=barcode, traycode=traycode)


@router.get("/api/ui/product/flow-details")
def ui_product_flow_details(barcode: str = Query(min_length=1)) -> list[dict]:
    """执行 ui_product_flow_details。"""
    require_feature("flow")
    return product_flow_store.list_flow(barcode)


@router.delete("/api/ui/product/flow")
def ui_delete_product_flow(barcode: str = Query(min_length=1)) -> dict:
    """执行 ui_delete_product_flow。"""
    require_feature("flow")
    return services.delete_product_flow(barcode=barcode)


@router.delete("/api/ui/product/tray-flow")
def ui_delete_tray_flow(traycode: str = Query(min_length=1)) -> dict:
    """执行 ui_delete_tray_flow。"""
    require_feature("flow")
    return services.delete_tray_flow(traycode=traycode)


@router.post("/api/ui/product/repair-tray-report-fields")
def ui_repair_tray_report_fields() -> dict:
    """执行 ui_repair_tray_report_fields。"""
    return services.repair_tray_operation_report_fields()


@router.get("/api/ui/product/step-options")
def ui_step_options() -> list[dict]:
    """执行 ui_step_options。"""
    return master_data_repo.list_steps()


@router.get("/api/ui/workbench/recipe")
def ui_workbench_recipe(product: str = Query(min_length=1), process_code: str | None = Query(default=None)) -> dict:
    """执行 ui_workbench_recipe。"""
    require_feature("flow")
    return services.workbench_recipe(product, process_code)


@router.get("/api/ui/workbench/processes")
def ui_workbench_processes(product: str = Query(min_length=1)) -> list[dict]:
    """列出产品型号下已启用的工艺。"""
    require_feature("flow")
    return services.workbench_processes(product)


@router.post("/api/ui/workbench/inbound")
def ui_workbench_inbound(payload: WorkbenchInboundIn) -> dict:
    """执行 ui_workbench_inbound。"""
    require_feature("flow")
    result = services.manual_inbound(
        product=payload.product,
        process_code=payload.process_code,
        step_no=payload.step_no,
        traycode=payload.traycode,
        barcodes=payload.barcodes,
        tray_slots=payload.tray_slots,
        operator=payload.operator,
    )
    dashboard_events.notify("devices")
    return result


@router.post("/api/ui/workbench/workpiece-downline/batch")
def ui_workpiece_downline_batch(payload: WorkpieceDownlineBatchIn) -> dict:
    """批量无载具工件下线；逐条独立事务，单条失败不影响其余。"""
    require_feature("flow")
    barcodes = validate_batch_keys(payload.barcodes, "工件条码列表")
    results: list[dict] = []
    for barcode in barcodes:
        try:
            data = services.downline_workpiece(
                barcode=barcode,
                operator=payload.operator,
                confirmed=payload.confirmed,
            )
            results.append({"key": barcode, "ok": True, "data": data})
        except (ValidationError, NotFoundError) as exc:
            results.append({"key": barcode, "ok": False, "error": str(exc)})
    dashboard_events.notify("devices")
    return batch_response(results)

@router.post("/api/ui/workbench/workpiece-downline")
def ui_workpiece_downline(payload: WorkpieceDownlineIn) -> dict:
    """执行 ui_workpiece_downline。"""
    require_feature("flow")
    result = services.downline_workpiece(
        barcode=payload.barcode,
        operator=payload.operator,
        confirmed=payload.confirmed,
    )
    dashboard_events.notify("devices")
    return result


@router.post("/api/ui/workbench/workpiece-release/batch")
def ui_workpiece_release_batch(payload: WorkpieceReleaseBatchIn) -> dict:
    """批量工件解绑（释放载具仓位）；逐条独立事务，单条失败不影响其余。"""
    require_feature("flow")
    barcodes = validate_batch_keys(payload.barcodes, "工件条码列表")
    results: list[dict] = []
    for barcode in barcodes:
        try:
            data = services.release_workpiece(
                barcode=barcode,
                operator=payload.operator,
                confirmed=payload.confirmed,
            )
            results.append({"key": barcode, "ok": True, "data": data})
        except (ValidationError, NotFoundError) as exc:
            results.append({"key": barcode, "ok": False, "error": str(exc)})
    dashboard_events.notify("devices")
    return batch_response(results)

@router.post("/api/ui/workbench/workpiece-release")
def ui_workpiece_release(payload: WorkpieceReleaseIn) -> dict:
    """执行 ui_workpiece_release。"""
    require_feature("flow")
    result = services.release_workpiece(
        barcode=payload.barcode,
        operator=payload.operator,
        confirmed=payload.confirmed,
    )
    dashboard_events.notify("devices")
    return result


@router.post("/api/ui/workbench/tray-unbind/batch")
def ui_workbench_tray_unbind_batch(payload: TrayUnbindBatchIn) -> dict:
    """批量载具解绑；逐条独立事务，单条失败不影响其余。"""
    require_feature("flow")
    traycodes = validate_batch_keys(payload.traycodes, "载具号列表")
    results: list[dict] = []
    for traycode in traycodes:
        try:
            data = services.unbind_tray(
                traycode=traycode,
                operator=payload.operator,
                confirmed=payload.confirmed,
            )
            results.append({"key": traycode, "ok": True, "data": data})
        except (ValidationError, NotFoundError) as exc:
            results.append({"key": traycode, "ok": False, "error": str(exc)})
    dashboard_events.notify("devices")
    return batch_response(results)

@router.post("/api/ui/workbench/tray-unbind")
def ui_workbench_tray_unbind(payload: WorkbenchTrayUnbindIn) -> dict:
    """执行 ui_workbench_tray_unbind。"""
    require_feature("flow")
    result = services.unbind_tray(
        traycode=payload.traycode,
        operator=payload.operator,
        confirmed=payload.confirmed,
    )
    dashboard_events.notify("devices")
    return result
