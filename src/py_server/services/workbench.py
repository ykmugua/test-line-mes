"""工位配方和手动入站用例。"""

from __future__ import annotations

from .. import constants, db
from ..application import station_workbench as _station_workbench_uc
from ..repositories import active_product_repo, master_data_repo, process_resource_repo
from ..repositories.base import Conn
from typing import Iterable
from .common import ConflictError, NotFoundError, ValidationError, _clean_text, _read
from .feature_modules import require_enabled as require_feature


def _route_sort_key(route: dict) -> tuple[int, int | str]:
    """执行 route_sort_key。"""
    sequence_no = route.get("sequence_no")
    if sequence_no not in (None, ""):
        try:
            return (0, int(sequence_no))
        except TypeError, ValueError:
            pass
    step_no = str(route.get("step_no") or "")
    return (0, int(step_no)) if step_no.isdigit() else (1, step_no)


def _next_step_after_route(routes: list[dict], step_no: str) -> str:
    """串行工艺路线：下一工序按顺序号推导，末道工序为 END。"""
    ordered = sorted(routes, key=_route_sort_key)
    for index, route in enumerate(ordered):
        if str(route.get("step_no")) == str(step_no):
            return (
                str(ordered[index + 1]["step_no"])
                if index + 1 < len(ordered)
                else constants.NEXT_END
            )
    return constants.NEXT_END


def _workbench_recipe(
    conn: Conn, component_code: str, process_code: str | None = None
) -> dict:
    """执行 workbench_recipe。"""
    product = next(
        (
            item
            for item in master_data_repo.list_products(conn)
            if str(item.get("component_code")) == component_code
        ),
        None,
    )
    if product is None:
        raise NotFoundError(f"产品型号 {component_code} 不存在")
    if not bool(product.get("enabled")):
        raise ValidationError(f"产品型号 {component_code} 已停用")

    processes = process_resource_repo.usable_processes_for_component(conn, component_code)
    if not processes:
        raise ValidationError(
            f"产品型号 {component_code} 没有满足全部工序组件程序绑定的启用工艺"
        )
    process = None
    if process_code:
        process = next(
            (
                item
                for item in processes
                if str(item.get("process_code")) == str(process_code)
            ),
            None,
        )
        if process is None:
            raise ValidationError(
                f"工艺 {process_code} 对产品型号 {component_code} 不可用或未启用"
            )
    elif len(processes) == 1:
        process = processes[0]
    else:
        codes = "、".join(str(item["process_code"]) for item in processes)
        raise ValidationError(
            f"产品型号 {component_code} 可用多个启用工艺，请选择工艺：{codes}"
        )

    selected_process_code = str(process["process_code"])
    routes = sorted(
        [
            row
            for row in master_data_repo.list_process_routes(conn)
            if str(row.get("process_code")) == selected_process_code
        ],
        key=_route_sort_key,
    )
    if not routes:
        raise ValidationError(f"工艺 {selected_process_code} 未配置工序路线")

    tray_rows = [
        row
        for row in process_resource_repo.list_process_step_tray_models(conn)
        if str(row.get("process_code")) == selected_process_code
    ]
    tray_models_by_step: dict[str, list[str]] = {}
    tray_models: list[str] = []
    for row in tray_rows:
        step_no = str(row.get("step_no") or "")
        model = str(row.get("tray_model") or "").strip()
        if not model:
            continue
        tray_models_by_step.setdefault(step_no, [])
        if model not in tray_models_by_step[step_no]:
            tray_models_by_step[step_no].append(model)
        if model not in tray_models:
            tray_models.append(model)
    step_names = {
        str(step["step_no"]): str(step.get("step_name") or "")
        for step in master_data_repo.list_steps(conn)
    }
    route_details = [
        {
            **route,
            "step_name": step_names.get(str(route.get("step_no")), ""),
            "tray_models": tray_models_by_step.get(str(route.get("step_no")), []),
        }
        for route in routes
    ]
    return {
        "product": product,
        "process": process,
        "routes": route_details,
        "steps": route_details,
        "tray_models": tray_models,
        "first_step": str(routes[0]["step_no"]),
        "first_success_next_step": str(
            routes[1]["step_no"] if len(routes) > 1 else constants.NEXT_END
        ),
    }


def workbench_recipe(component_code: str, process_code: str | None = None) -> dict:
    """按产品型号倒查启用工艺、路线和允许的载具型号。"""
    component_code = _clean_text(component_code, "产品型号")
    process_code = str(process_code).strip() if process_code else None
    with _read() as conn:
        return _workbench_recipe(conn, component_code, process_code)


def workbench_processes(component_code: str) -> list[dict]:
    """列出产品型号下已启用的工艺。"""
    component_code = _clean_text(component_code, "产品型号")
    with _read() as conn:
        product = next(
            (
                item
                for item in master_data_repo.list_products(conn)
                if str(item.get("component_code")) == component_code
            ),
            None,
        )
        if product is None:
            raise NotFoundError(f"产品型号 {component_code} 不存在")
        return [
            {
                "process_code": str(item.get("process_code") or ""),
                "process_name": str(item.get("process_name") or ""),
            }
            for item in process_resource_repo.usable_processes_for_component(conn, component_code)
        ]


def manual_inbound(
    *,
    product: str,
    process_code: str | None,
    step_no: str,
    traycode: str | None,
    barcodes: Iterable[str],
    tray_slots: list[str] | None = None,
    operator: str,
) -> dict:
    """手动入站：产品、载具与载具载荷内的一批条码同时建档。"""
    product = _clean_text(product, "产品型号")
    process_code = str(process_code).strip() if process_code else None
    step_no = _clean_text(step_no, "工序")
    raw_traycode = "" if traycode is None else str(traycode).strip()
    no_tray = constants.is_missing_traycode(raw_traycode)
    traycode = constants.MISSING_TRAYCODE if no_tray else raw_traycode
    operator = _clean_text(operator, "操作员", max_len=64)
    cleaned_barcodes = [
        _clean_text(value, f"第 {index} 个条码")
        for index, value in enumerate(barcodes, start=1)
    ]
    raw_slots = list(tray_slots or [])
    slots = [
        _clean_text(value, f"第 {index} 个仓位")
        for index, value in enumerate(raw_slots, start=1)
    ]
    if not cleaned_barcodes:
        raise ValidationError("入站条码不能为空")
    folded = [code.casefold() for code in cleaned_barcodes]
    if len(set(folded)) != len(folded):
        raise ValidationError("入站条码不能重复")

    with _read() as conn:
        recipe = _workbench_recipe(conn, product, process_code)
        route = next(
            (item for item in recipe["steps"] if str(item.get("step_no")) == step_no),
            None,
        )
        if route is None:
            raise ValidationError(
                f"工序 {step_no} 不属于产品 {product} 的工艺 "
                f"{recipe['process']['process_code']}"
            )
        allowed_models = {model.casefold() for model in route["tray_models"]}
        if not allowed_models:
            if not no_tray:
                raise ValidationError(
                    f"产品 {product} 的工序 {step_no} 未配置载具，不能扫描载具"
                )
        else:
            if no_tray:
                raise ValidationError("该工序配置了载具型号，请扫描载具号")
            else:
                tray = next(
                    (
                        item
                        for item in master_data_repo.list_trays(conn)
                        if str(item.get("traycode")) == traycode
                    ),
                    None,
                )
                if tray is None:
                    raise NotFoundError(f"载具 {traycode} 不存在")
                if not bool(tray.get("enabled")):
                    raise ValidationError(f"载具 {traycode} 已停用")
                if str(tray.get("tray_model") or "").casefold() not in allowed_models:
                    raise ValidationError(
                        f"载具 {traycode} 的型号 {tray.get('tray_model')} 不符合"
                        f"产品 {product}、工序 {step_no} 的允许范围"
                    )
                capacity = int(tray.get("capacity") or 0)
                if capacity <= 0:
                    raise ValidationError(f"载具 {traycode} 未配置有效载荷数量")
                if len(cleaned_barcodes) > capacity:
                    raise ValidationError(
                        f"载具 {traycode} 最多可填写 {capacity} 个条码"
                    )
        # 工件主表可能由测试上报产生，不能作为“当前入站占用”的判定依据。

    for barcode in cleaned_barcodes:
        exists = active_product_repo.list_active(barcode=barcode)
        if exists and exists[0].get("traycode") == traycode:
            raise ConflictError(f"条码 {barcode} 已存在，不能重复入站")

    if not no_tray and not slots and active_product_repo.list_active(traycode=traycode):
        raise ConflictError(
            f"载具 {traycode} 当前已绑定产品，请先解除载具绑定或指定仓位"
        )
    if not no_tray and slots:
        occupied = {
            "" if row.get("tray_slot") is None else str(row.get("tray_slot"))
            for row in active_product_repo.list_active(traycode=traycode)
        }
        for slot in slots:
            if slot in occupied:
                raise ConflictError(f"载具 {traycode} 的仓位 {int(slot) + 1} 已占用")
    now = db.utc_now_iso()
    resolved_process_code = str(recipe["process"]["process_code"])
    rows = [
        {
            "barcode": barcode,
            "componentcode": product,
            "traycode": traycode,
            "board_status": constants.BOARD_NORMAL,
            "process_code": resolved_process_code,
            "tray_slot": (
                slots[position] if position < len(slots) else str(position)
            ),
            "step_no": step_no,
            "next_step": _next_step_after_route(recipe["steps"], step_no),
            "device": "手动入站",
            "operator": operator,
            "note": "手动入站",
        }
        for position, barcode in enumerate(cleaned_barcodes, start=0)
    ]
    _station_workbench_uc.manual_inbound(rows=rows, now=now)
    return {
        "product": product,
        "traycode": constants.MISSING_TRAYCODE if no_tray else traycode,
        "process_code": resolved_process_code,
        "current_step": step_no,
        "next_step": _next_step_after_route(recipe["steps"], step_no),
        "count": len(cleaned_barcodes),
        "barcodes": cleaned_barcodes,
    }


def device_inbound(
    *,
    barcodes: list[str],
    traycode: str,
    devicecode: str,
    componentcode: str,
    processcode: str,
    stepon: str | None = None,
) -> dict:
    """设备端首次入站：按载具载荷或免载具方式建立当前在制记录。"""
    require_feature("flow")

    def _required(value: object, field: str) -> str:
        text = "" if value is None else str(value).strip()
        if not text:
            raise ValidationError(f"{field}不能为空")
        return text

    component_code = _required(componentcode, "产品型号")
    process_code = _required(processcode, "工艺编号")
    device_code = _required(devicecode, "设备编号")
    raw_traycode = _required(traycode, "载具号")
    no_tray = raw_traycode == constants.MISSING_TRAYCODE
    resolved_traycode = constants.MISSING_TRAYCODE if no_tray else raw_traycode

    normalized_barcodes: list[str] = []
    for index, value in enumerate(barcodes, start=1):
        text = "" if value is None else str(value).strip()
        if not text:
            raise ValidationError(f"第 {index} 个条码不能为空")
        normalized_barcodes.append(text)

    barcode_positions = [
        (position, barcode)
        for position, barcode in enumerate(normalized_barcodes)
        if barcode != constants.MISSING_VALUE
    ]
    if not barcode_positions:
        raise ValidationError("入站条码至少需要 1 个非 / 条码")
    cleaned_barcodes = [barcode for _, barcode in barcode_positions]
    folded = [barcode.casefold() for barcode in cleaned_barcodes]
    if len(set(folded)) != len(folded):
        raise ValidationError("入站条码不能重复")

    with _read() as conn:
        try:
            recipe = _workbench_recipe(conn, component_code, process_code)
        except NotFoundError as exc:
            # 设备协议把产品不存在归入业务校验失败（400），与工位操作台 404 区分。
            raise ValidationError(str(exc)) from exc

        requested_step = str(stepon).strip() if stepon is not None else ""
        selected_step = requested_step or str(recipe["first_step"])
        route = next(
            (
                item
                for item in recipe["steps"]
                if str(item.get("step_no")) == selected_step
            ),
            None,
        )
        if route is None:
            raise ValidationError(
                f"工序 {selected_step} 不属于产品 {component_code} 的工艺 "
                f"{recipe['process']['process_code']}"
            )

        if not no_tray:
            allowed_models = {model.casefold() for model in route["tray_models"]}
            if not allowed_models:
                raise ValidationError(
                    f"产品 {component_code} 的工序 {selected_step} 未配置载具，不能扫描载具"
                )
            tray = next(
                (
                    item
                    for item in master_data_repo.list_trays(conn)
                    if str(item.get("traycode")) == resolved_traycode
                ),
                None,
            )
            if tray is None:
                raise NotFoundError(f"载具 {resolved_traycode} 不存在")
            if not bool(tray.get("enabled")):
                raise ValidationError(f"载具 {resolved_traycode} 已停用")
            try:
                capacity = int(tray.get("capacity") or 0)
            except (TypeError, ValueError):
                capacity = 0
            if capacity <= 0:
                raise ValidationError(f"载具 {resolved_traycode} 未配置有效载荷数量")
            if len(normalized_barcodes) != capacity:
                raise ValidationError(
                    f"载具 {resolved_traycode} 载荷为 {capacity}，"
                    f"barcodes 长度必须为 {capacity}"
                )
            tray_model = str(tray.get("tray_model") or "").casefold()
            if tray_model not in allowed_models:
                raise ValidationError(
                    f"载具 {resolved_traycode} 的型号 {tray.get('tray_model')} 不符合"
                    f"产品 {component_code}、工序 {selected_step} 的允许范围"
                )
            if active_product_repo.list_active(traycode=resolved_traycode, conn=conn):
                raise ConflictError(
                    f"载具 {resolved_traycode} 当前已有在制，设备端不能重复入站"
                )

        for _, barcode in barcode_positions:
            if active_product_repo.list_active(barcode=barcode, conn=conn):
                raise ConflictError(f"条码 {barcode} 已在制，不能重复入站")

        resolved_process_code = str(recipe["process"]["process_code"])
        next_step = _next_step_after_route(recipe["steps"], selected_step)

    rows = [
        {
            "barcode": barcode,
            "componentcode": component_code,
            "traycode": resolved_traycode,
            "board_status": constants.BOARD_NORMAL,
            "process_code": resolved_process_code,
            "tray_slot": str(filtered_position) if no_tray else str(position),
            "step_no": selected_step,
            "next_step": next_step,
            "last_report_device": device_code,
            "operator": "设备入站",
            "note": "设备入站",
        }
        for filtered_position, (position, barcode) in enumerate(barcode_positions)
    ]
    _station_workbench_uc.manual_inbound(rows=rows, now=db.utc_now_iso())
    return {
        "traycode": resolved_traycode,
        "componentcode": component_code,
        "processcode": resolved_process_code,
        "stepon": selected_step,
        "next_step": next_step,
        "count": len(cleaned_barcodes),
        "barcodes": cleaned_barcodes,
    }
