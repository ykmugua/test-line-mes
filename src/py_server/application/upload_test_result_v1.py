"""用例：MES V1.3 整单测试结果上报。

写入 TestRecord（整单主表）与 TestRecordDetail（明细子表），通过 RecordId 关联；
幂等键为 ``barcode|devicecode|testexecutetime``，重复上传一律拒绝。

本用例把报告事实作为核心事务：核心报告、明细、治具使用次数计量与已启用的
流转动作在同一数据库事务内提交，任一动作失败则整单回滚。整单 ``payload.result``
是工件 PASS/FAIL 的唯一来源，明细 ``TestResult`` 只记录细节和失败步骤。
"""

from __future__ import annotations

import time
from datetime import datetime

from .. import config, db
from ..constants import (
    BOARD_FINAL,
    BOARD_LOCK,
    BOARD_NORMAL,
    DETAIL_RESULT_FAIL,
    DETAIL_RESULT_PASS,
    FINAL_REPORT_FALSE,
    FINAL_REPORT_TRUE,
    FLOW_EVENT_TEST_FAIL,
    FLOW_EVENT_TEST_PASS,
    FLOW_STATUS_COMPLETED,
    FLOW_STATUS_IN_PROCESS,
    FLOW_STATUS_OFFLINE,
    MISSING_TRAYCODE,
    MISSING_VALUE,
    NEXT_END,
    NEXT_LOCK,
    RESULT_FAIL,
    RESULT_PASS,
    TEST_RESULT_FAIL,
    TEST_RESULT_PASS,
)
from ..domain import FeatureDisabledError
from ..repositories import (
    active_product_repo,
    fixture_testunit_repo,
    flow_store,
    master_data_repo,
    process_resource_repo,
    report_repo,
    workpiece_checkin_repo,
)
from ..repositories.base import with_conn
from . import feature_modules as feature_uc


class UploadValidationError(Exception):
    """请求数据不合法（对应业务码 40001/40002）。"""


class UploadConflictError(Exception):
    """重复提交但内容冲突（对应业务码 409）。"""


def _parse_testexecutetime(text: str) -> datetime:
    """解析 yyyy/M/d HH:mm:ss.SSS，校验协议时间格式。"""
    for fmt in ("%Y/%m/%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(str(text), fmt).replace(tzinfo=config.timezone())
        except ValueError:
            continue
    raise UploadValidationError(f"testexecutetime 格式不合法：{text}")


def _duration_seconds(text: str) -> int:
    """解析 HH:mm:ss.SSS 为整秒。"""
    try:
        parts = str(text).split(":")
        h, m = int(parts[0]), int(parts[1])
        sec = float(parts[2])
        return max(0, int(h * 3600 + m * 60 + sec))
    except (ValueError, IndexError):
        return 0

def _is_older_than_latest_report(conn, barcode: str, current_time: datetime) -> bool:
    """判断本次 testexecutetime 是否早于同条码已有最新报告时间。

    历史时间只按解析后的 datetime 比较，不能比较未补零字符串。
    """
    latest: datetime | None = None
    for raw_value in report_repo.list_test_execute_times(conn, barcode):
        try:
            parsed = _parse_testexecutetime(raw_value)
        except UploadValidationError:
            continue
        if latest is None or parsed > latest:
            latest = parsed
    return latest is not None and current_time < latest


def _lookup_component(conn, code: str) -> dict:
    code = str(code or "").strip()
    if code == MISSING_VALUE:
        raise UploadValidationError("componentcode 不能为 /")
    row = master_data_repo.find_component_by_code(conn, code)
    if row is None:
        raise UploadValidationError(f"componentcode 未注册：{code}")
    return row


def _lookup_device(conn, code: str) -> dict:
    code = str(code or "").strip()
    if code == MISSING_VALUE:
        raise UploadValidationError("devicecode 不能为 /")
    row = master_data_repo.find_device_by_code(conn, code)
    if row is None:
        raise UploadValidationError(f"devicecode 未注册：{code}")
    return row


def _lookup_fixture(conn, code: str) -> dict | None:
    code = str(code or "").strip()
    if code == MISSING_VALUE:
        return None
    row = master_data_repo.find_fixture_by_code(conn, code)
    if row is None:
        raise UploadValidationError(f"fixturecode 未注册：{code}")
    return row


def _resolve_flow_context(
    conn,
    *,
    barcode: str,
    component_code: str,
    device_model: str,
    station_no: int,
    fixturecode: str,
    fixtureunit: int | None,
    fixture_meta: dict | None,
) -> dict:
    """流动开启时解析当前工艺/工序上下文，并校验路线与工位治具配置。"""
    active = workpiece_checkin_repo.find_active_product(conn, barcode)
    process_code = str((active or {}).get("process_code") or "")
    current_step = str((active or {}).get("current_step") or "")
    overview = flow_store.get_overview_by_barcode(barcode, conn=conn) or {}
    if not active:
        # 非在制工件没有固定的当前工序：先按本次上报设备的工位反查工序，
        # 避免上一次非最终报告的工序快照干扰不同设备工位的测试。
        process_code = process_code or str(overview.get("process_code") or "")
        if not process_code:
            process = workpiece_checkin_repo.find_process_for_product(conn, component_code)
            process_code = str((process or {}).get("process_code") or "")
        if process_code:
            current_step = (
                workpiece_checkin_repo.find_step_for_station(conn, process_code, device_model, station_no)
                or str(overview.get("current_step") or "")
                or workpiece_checkin_repo.find_first_step(conn, process_code)
            )
    else:
        current_step = current_step or str(overview.get("current_step") or "")
        process_code = process_code or str(overview.get("process_code") or "")
    if not current_step and process_code:
        current_step = (
            workpiece_checkin_repo.find_step_for_station(conn, process_code, device_model, station_no)
            or workpiece_checkin_repo.find_first_step(conn, process_code)
        )
    route = (
        workpiece_checkin_repo.find_process_route(conn, process_code, current_step)
        if process_code and current_step
        else None
    )
    step_no = str(route.get("step_no") or current_step) if route else current_step
    if not process_code:
        raise UploadValidationError("process_code 未注册：（空值）")
    if not current_step:
        raise UploadValidationError("缺少产品当前应执行工序")
    if route is None:
        raise UploadValidationError(f"工艺 {process_code} 未配置工序 {current_step}")

    process_row = master_data_repo.find_process_by_code(conn, process_code)
    if process_row is None:
        raise UploadValidationError(f"process_code 未注册：{process_code}")
    step_row = master_data_repo.find_step_by_code(conn, step_no)
    if step_row is None:
        raise UploadValidationError(f"step_no 未注册：{step_no}")

    resource = workpiece_checkin_repo.find_step_configuration(conn, process_code, step_no)
    if resource is None:
        raise UploadValidationError(f"工艺 {process_code} 工序 {step_no} 的工序配置不存在")
    assignment = next(
        (
            item
            for item in resource.get("station_fixtures") or []
            if str(item.get("device_model") or "") == device_model
            and int(item.get("station_no") or 0) == station_no
        ),
        None,
    )
    if assignment is None:
        raise UploadValidationError(
            f"工艺 {process_code} 工序 {step_no} 未给设备型号 {device_model} 的工位 {station_no + 1} 配置治具"
        )
    assigned_fixture_model = str(assignment.get("fixture_model") or "").strip()
    if assigned_fixture_model:
        if fixturecode == MISSING_VALUE or fixture_meta is None:
            raise UploadValidationError(f"设备工位要求治具型号 {assigned_fixture_model}，fixturecode 不能为 /")
        actual_fixture_model = str(fixture_meta.get("fixture_model") or "").strip()
        if actual_fixture_model != assigned_fixture_model:
            raise UploadValidationError(
                f"治具 {fixturecode} 的型号 {actual_fixture_model or '/'} 与工位要求的型号 {assigned_fixture_model} 不匹配"
            )
        if fixtureunit is None:
            raise UploadValidationError("fixtureunit 不能为 /")
        unit_count = int(fixture_meta.get("unit_count") or 1)
        if fixtureunit >= unit_count:
            raise UploadValidationError(f"fixtureunit {fixtureunit} 超出治具 {fixturecode} 的测试单元数 {unit_count}")
    else:
        if fixturecode != MISSING_VALUE or fixtureunit is not None:
            raise UploadValidationError(
                f"设备型号 {device_model} 工位 {station_no + 1} 未配置治具，fixturecode/fixtureunit 必须为 /"
            )

    step_info = {
        "step_no": step_no,
        "step_name": f"{process_code}-{step_no}",
        "success_next_step": str(route.get("success_next_step") or ""),
        "fail_next_step": str(route.get("fail_next_step") or NEXT_LOCK),
    }
    return {
        "active": active,
        "process_code": process_code,
        "process_id": int(process_row["id"]),
        "step_no": step_no,
        "step_id": int(step_row["id"]),
        "step_info": step_info,
        "traycode": str((active or {}).get("traycode") or MISSING_TRAYCODE),
    }


def _resolve_backfill_context(
    conn,
    *,
    barcode: str,
    component_code: str,
    device_model: str,
    station_no: int,
) -> dict:
    """历史补传只读取当前流程上下文快照，不强制要求当前工位配置可用。"""
    active = workpiece_checkin_repo.find_active_product(conn, barcode)
    overview = flow_store.get_overview_by_barcode(barcode, conn=conn) or {}
    process_code = str((active or {}).get("process_code") or overview.get("process_code") or "")
    step_no = str((active or {}).get("current_step") or overview.get("current_step") or "")
    if not process_code:
        process = workpiece_checkin_repo.find_process_for_product(conn, component_code)
        process_code = str((process or {}).get("process_code") or "")
    if not step_no and process_code:
        step_no = (
            workpiece_checkin_repo.find_step_for_station(conn, process_code, device_model, station_no)
            or workpiece_checkin_repo.find_first_step(conn, process_code)
        )
    process_row = master_data_repo.find_process_by_code(conn, process_code) if process_code else None
    step_row = master_data_repo.find_step_by_code(conn, step_no) if step_no else None
    return {
        "active": active,
        "process_code": process_code,
        "process_id": int(process_row["id"]) if process_row is not None else None,
        "step_no": step_no,
        "step_id": int(step_row["id"]) if step_row is not None else None,
        "step_info": None,
        "traycode": str((active or {}).get("traycode") or MISSING_TRAYCODE),
    }


def _resolve_program_fields(
    conn,
    *,
    payload: dict,
    component_code: str,
    process_code: str,
    step_no: str,
    device_model: str,
    flow_enabled: bool,
    modules: dict,
) -> dict:
    """按已启用程序校验模块解析并校验报告的程序/版本/计划六字段。"""
    program_code_raw = str(payload["programcode"] or "").strip()
    program_version_raw = str(payload["programversion"] or "").strip()
    program_plan_name_raw = str(payload["programplanname"] or "").strip()

    # 1/0 与 "/" 组合属于不可关闭的协议底线。
    if program_code_raw == MISSING_VALUE:
        if program_version_raw != MISSING_VALUE or program_plan_name_raw != MISSING_VALUE:
            raise UploadValidationError("programcode 为 / 时，programversion 与 programplanname 也必须为 /")
    elif program_version_raw == MISSING_VALUE:
        raise UploadValidationError("programcode 非 / 时，programversion 不能为 /")

    program_row = None
    version_row = None
    plan_row = None
    if program_code_raw != MISSING_VALUE:
        program_row = master_data_repo.find_program_by_code_any(conn, program_code_raw)
        if program_row is not None:
            version_row = master_data_repo.find_program_version_any(
                conn, int(program_row["id"]), program_version_raw
            )
        if version_row is not None and program_plan_name_raw != MISSING_VALUE:
            plan_row = master_data_repo.find_program_plan_any(
                conn, int(version_row["id"]), program_plan_name_raw
            )

    registered_enabled = bool(modules["program.report.registered"].effective)
    program_enabled_check = bool(modules["program.report.enabled"].effective)
    binding_match_check = bool(modules["program.report.binding_match"].effective)

    if program_code_raw != MISSING_VALUE and registered_enabled:
        if program_row is None or int(program_row.get("deleted") or 0) != 0:
            raise UploadValidationError(f"programcode 未注册：{program_code_raw}")
        if version_row is None or int(version_row.get("deleted") or 0) != 0:
            raise UploadValidationError(
                f"programversion 未注册或不属于该程序：{program_code_raw} {program_version_raw}"
            )
        if program_plan_name_raw != MISSING_VALUE and (
            plan_row is None or int(plan_row.get("deleted") or 0) != 0
        ):
            raise UploadValidationError(
                f"programplanname 未注册或不属于该版本：{program_code_raw} {program_version_raw} {program_plan_name_raw}"
            )

    if program_code_raw != MISSING_VALUE and program_enabled_check:
        if program_row is None:
            raise UploadValidationError(f"programcode 未注册：{program_code_raw}")
        if int(program_row.get("deleted") or 0) != 0 or not int(program_row.get("enabled") or 0):
            raise UploadValidationError(f"programcode 未启用：{program_code_raw}")
        if version_row is None:
            raise UploadValidationError(
                f"programversion 未注册或不属于该程序：{program_code_raw} {program_version_raw}"
            )
        if int(version_row.get("deleted") or 0) != 0 or not int(version_row.get("enabled") or 0):
            raise UploadValidationError(f"programversion 未启用：{program_code_raw} {program_version_raw}")
        if program_plan_name_raw != MISSING_VALUE:
            if plan_row is None:
                raise UploadValidationError(
                    f"programplanname 未注册或不属于该版本：{program_code_raw} {program_version_raw} {program_plan_name_raw}"
                )
            if int(plan_row.get("deleted") or 0) != 0:
                raise UploadValidationError(
                    f"programplanname 已删除：{program_code_raw} {program_version_raw} {program_plan_name_raw}"
                )

    program_id = int(program_row["id"]) if program_row is not None else None
    program_version_id = int(version_row["id"]) if version_row is not None else None
    program_plan_id = (
        int(plan_row["id"])
        if plan_row is not None and program_plan_name_raw != MISSING_VALUE
        else None
    )

    if binding_match_check:
        if not flow_enabled:
            raise UploadValidationError("程序绑定匹配校验需要开启工件流转")
        binding = process_resource_repo.find_component_program_binding(
            conn,
            process_code=process_code,
            step_no=step_no,
            device_model=device_model,
            component_code=component_code,
        )
        if binding is None:
            raise UploadValidationError(
                f"未找到组件 {component_code} 在工艺 {process_code} 工序 {step_no} "
                f"设备型号 {device_model} 下的组件程序绑定"
            )
        if (
            program_id != int(binding.get("program_id") or 0)
            or program_version_id != int(binding.get("program_version_id") or 0)
            or program_plan_id != int(binding.get("program_plan_id") or 0)
        ):
            raise UploadValidationError("测试报告程序/版本/计划与当前工序组件程序绑定不匹配")

    return {
        "program_id": program_id,
        "program_version_id": program_version_id,
        "program_plan_id": program_plan_id,
        "program_code": program_code_raw,
        "program_version": program_version_raw,
        "program_plan_name": program_plan_name_raw,
    }


def _apply_flow_actions(
    conn,
    *,
    barcode: str,
    component_code: str,
    component_id: int,
    devicecode: str,
    result: int,
    is_final_report: int,
    flow_context: dict,
    test_record_id: int,
    modules: dict,
    now: str,
) -> None:
    """写入流程核心账本，并按已启用动作执行锁定、离线和工序推进。"""
    process_code = str(flow_context["process_code"])
    current_step = str(flow_context["step_info"]["step_no"])
    success_next_step = str(flow_context["step_info"].get("success_next_step") or NEXT_END)
    fail_next_step = str(flow_context["step_info"].get("fail_next_step") or NEXT_LOCK)
    active = flow_context.get("active")

    if result == TEST_RESULT_PASS:
        flow_store.set_workpiece_status(
            conn, barcode, status=RESULT_PASS, locked=False, now=now
        )
    elif bool(modules["upload.fail_lock"].effective):
        flow_store.set_workpiece_status(
            conn,
            barcode,
            status=RESULT_FAIL,
            locked=True,
            lock_reason=f"测试失败（FAIL，设备 {devicecode}）",
            lock_device_id=devicecode,
            now=now,
        )
    else:
        # 只写 FAIL 状态，不触碰既有 is_locked / 锁定字段。
        flow_store.set_workpiece_status(conn, barcode, status=RESULT_FAIL, now=now)

    pass_advance = bool(modules["upload.pass_advance_step"].effective)
    fail_offline = bool(modules["upload.fail_offline"].effective)
    final = is_final_report == FINAL_REPORT_TRUE

    if result == TEST_RESULT_PASS:
        event_type = FLOW_EVENT_TEST_PASS
        note = "test pass"
        if final and pass_advance and success_next_step == NEXT_END:
            flow_status = FLOW_STATUS_COMPLETED
            effective_current_step = current_step
            active_next_step = NEXT_END
            board_status = BOARD_FINAL
            route_to_step = NEXT_END
        elif final and pass_advance:
            flow_status = FLOW_STATUS_IN_PROCESS
            effective_current_step = success_next_step
            next_route = workpiece_checkin_repo.find_process_route(
                conn, process_code, effective_current_step
            )
            active_next_step = str((next_route or {}).get("success_next_step") or NEXT_END)
            board_status = BOARD_NORMAL
            route_to_step = success_next_step
        else:
            flow_status = FLOW_STATUS_IN_PROCESS
            effective_current_step = current_step
            active_next_step = success_next_step
            board_status = BOARD_NORMAL
            route_to_step = current_step
    else:
        event_type = FLOW_EVENT_TEST_FAIL
        note = "test fail"
        flow_status = FLOW_STATUS_OFFLINE if fail_offline else FLOW_STATUS_IN_PROCESS
        effective_current_step = current_step
        active_next_step = fail_next_step
        board_status = BOARD_LOCK if bool(modules["upload.fail_lock"].effective) else BOARD_NORMAL
        route_to_step = current_step

    flow_store.get_or_create_overview(
        conn,
        barcode=barcode,
        process_code=process_code,
        flow_status=flow_status,
        current_step=effective_current_step,
        next_step=active_next_step,
        now=now,
    )
    flow_store.append_route_log(
        conn,
        barcode=barcode,
        event_type=event_type,
        from_step=current_step,
        to_step=route_to_step,
        flow_status_after=flow_status,
        device_id=devicecode,
        test_record_id=test_record_id,
        note=note,
        occurred_at=now,
    )

    # Final-report active upsert follows the action switches:
    # PASS is driven only by pass_advance_step; FAIL still upserts when
    # any fail action stays enabled. With all switches off, skip the
    # upsert entirely and let check-in / station operations own state.
    fail_actions_enabled = bool(
        modules["upload.fail_lock"].effective
        or modules["upload.fail_offline"].effective
    )
    should_upsert_active = final and (
        pass_advance if result == TEST_RESULT_PASS else fail_actions_enabled
    )
    if should_upsert_active:
        # 当前在制适用时更新；下线/释放仍由工位操作台人工执行。
        active_product_repo.upsert(
            {
                "barcode": barcode,
                "componentcode": component_code,
                "component_id": component_id,
                "traycode": flow_context.get("traycode") or MISSING_TRAYCODE,
                "tray_slot": (
                    str((active or {}).get("tray_slot"))
                    if (active or {}).get("tray_slot") is not None
                    else MISSING_VALUE
                ),
                "board_status": board_status,
                "process_code": process_code,
                "current_step": effective_current_step,
                "next_step": active_next_step,
                "last_report_device": devicecode,
                "last_report_note": note,
                "updated_at": now,
            },
            conn=conn,
        )


def execute(
    *,
    payload: dict,
    headers: dict | None = None,
    report_one=None,
) -> dict:
    """整单入库（主子表）+ 治具计量 + 可选流转动作；同一事务提交。"""
    del headers, report_one  # 保留旧签名兼容；整单上传不再调用逐明细 report_one。

    # ------------------------------------------------------------------
    # 不可关闭的协议格式与必填字段校验
    # ------------------------------------------------------------------
    barcode = str(payload["barcode"]).strip()
    devicecode = str(payload["devicecode"]).strip()
    if not barcode:
        raise UploadValidationError("barcode 不能为空")
    if not devicecode:
        raise UploadValidationError("devicecode 不能为空")
    raw_station = payload.get("stationunit")
    station_raw = "" if raw_station is None else str(raw_station).strip()
    try:
        station_no = int(station_raw)
    except ValueError as exc:
        raise UploadValidationError(f"stationunit 不合法：{station_raw}") from exc
    if station_no < 0:
        raise UploadValidationError(f"stationunit 必须为非负整数：{station_raw}")

    fixturecode = str(payload.get("fixturecode") or MISSING_VALUE).strip() or MISSING_VALUE
    raw_fixtureunit = payload.get("fixtureunit")
    fixtureunit_raw = "" if raw_fixtureunit is None else str(raw_fixtureunit).strip()
    if fixtureunit_raw in ("", MISSING_VALUE):
        fixtureunit = None
    else:
        try:
            fixtureunit = int(fixtureunit_raw)
        except ValueError as exc:
            raise UploadValidationError(f"fixtureunit 不合法：{fixtureunit_raw}") from exc
        if fixtureunit < 0:
            raise UploadValidationError(f"fixtureunit 必须为非负整数或 /：{fixtureunit_raw}")

    testexecutetime = str(payload["testexecutetime"]).strip()
    test_execute_dt = _parse_testexecutetime(testexecutetime)
    result = payload["result"]
    if isinstance(result, bool) or result not in (TEST_RESULT_PASS, TEST_RESULT_FAIL):
        raise UploadValidationError("result 只能是 1（PASS）或 0（FAIL）")
    is_final_report = payload["isfinalreport"]
    if isinstance(is_final_report, bool) or is_final_report not in (FINAL_REPORT_TRUE, FINAL_REPORT_FALSE):
        raise UploadValidationError("isfinalreport 只能是 1 或 0")
    details = payload["details"]
    if not details:
        raise UploadValidationError("details 不得为空")
    for detail in details:
        if detail["TestResult"] not in (DETAIL_RESULT_PASS, DETAIL_RESULT_FAIL):
            raise UploadValidationError("明细 TestResult 只能是 1 或 0")

    # 能力关闭时在格式校验之后返回明确 403，不进入任何写事务。
    if not feature_uc.is_feature_enabled("test_report"):
        raise FeatureDisabledError("测试报告功能已关闭")

    request_id = "|".join([barcode, devicecode, testexecutetime])
    component_code = str(payload["componentcode"]).strip()
    now_iso = db.utc_now_iso()
    duration = _duration_seconds(payload["testlongtime"])

    with with_conn() as conn:
        # 幂等检查放在同一写事务内；唯一约束仍是最后防线。
        if report_repo.get_by_request_id(conn, request_id) is not None:
            raise UploadValidationError("测试报告重复")
        is_historical_backfill = _is_older_than_latest_report(
            conn, barcode, test_execute_dt
        )

        component = _lookup_component(conn, component_code)
        component_id = int(component["id"])
        device = _lookup_device(conn, devicecode)
        device_id_internal = int(device["id"])
        device_model = str(device.get("device_model") or "")
        station_count = max(1, int(device.get("station_count") or 1))
        if station_no >= station_count:
            raise UploadValidationError(f"stationunit {station_no} 超出设备 {devicecode} 的工位数 {station_count}")
        fixture_meta = _lookup_fixture(conn, fixturecode)
        fixture_id = int(fixture_meta["id"]) if fixture_meta is not None else None

        # 全局能力里 flow 只有全局作用域；关闭时不读取、不写入任何 flow 表。
        global_modules = feature_uc.resolve_feature_modules(conn=conn)
        flow_enabled = bool(global_modules["flow"].effective)
        flow_context = None
        if flow_enabled:
            try:
                flow_context = _resolve_flow_context(
                    conn,
                    barcode=barcode,
                    component_code=component_code,
                    device_model=device_model,
                    station_no=station_no,
                    fixturecode=fixturecode,
                    fixtureunit=fixtureunit,
                    fixture_meta=fixture_meta,
                )
            except UploadValidationError:
                if not is_historical_backfill:
                    raise
                flow_context = _resolve_backfill_context(
                    conn,
                    barcode=barcode,
                    component_code=component_code,
                    device_model=device_model,
                    station_no=station_no,
                )
            process_code = str(flow_context.get("process_code") or "")
            step_no = str(flow_context.get("step_no") or "")
        else:
            process_code = ""
            step_no = ""

        modules = feature_uc.resolve_feature_modules(
            process_code=process_code,
            step_no=step_no,
            conn=conn,
        )
        if not modules["flow"].effective and flow_enabled:
            raise FeatureDisabledError("工件流转功能已关闭")
        if not modules["test_report"].effective:
            raise FeatureDisabledError("测试报告功能已关闭")

        program_fields = _resolve_program_fields(
            conn,
            payload=payload,
            component_code=component_code,
            process_code=process_code,
            step_no=step_no,
            device_model=device_model,
            flow_enabled=flow_enabled,
            modules=modules,
        )

        flow_workpiece_id = None
        bind_workpiece = False
        if flow_enabled:
            if is_historical_backfill:
                # 历史补传只复用已有工件关联，不创建新的 flow 工件，也不改当前状态。
                existing_workpiece = flow_store.get_workpiece(conn, barcode)
                if existing_workpiece is not None:
                    flow_workpiece_id = int(existing_workpiece["id"])
            else:
                flow_workpiece = flow_store.get_or_create_workpiece(
                    conn, barcode, component_code, now_iso
                )
                flow_workpiece_id = int(flow_workpiece["id"])
                bind_workpiece = True

        is_retest = report_repo.has_barcode(conn, barcode)
        report = {
            "request_id": request_id,
            "barcode": barcode,
            "componentcode": component_code,
            "component_id": component_id,
            "devicecode": devicecode,
            "device_id": device_id_internal,
            "stationunit": station_no,
            "fixturecode": fixturecode,
            "fixture_id": fixture_id,
            "program_version_id": program_fields["program_version_id"],
            "fixtureunit": fixtureunit,
            "program_id": program_fields["program_id"],
            "program_code": program_fields["program_code"],
            "program_plan_id": program_fields["program_plan_id"],
            "program_plan_name": program_fields["program_plan_name"],
            "program_version": program_fields["program_version"],
            "testexecutetime": testexecutetime,
            "testlongtime": payload["testlongtime"],
            "result": result,
            "isfinalreport": is_final_report,
            "step_no": step_no,
            "process_code": process_code,
            "process_id": flow_context.get("process_id") if flow_context else None,
            "step_id": flow_context.get("step_id") if flow_context else None,
            "traycode": str(flow_context["traycode"]) if flow_context else MISSING_TRAYCODE,
            "created_at": now_iso,
        }
        detail_rows = [
            {
                "TestItem": d["TestItem"],
                "TestStep": d["TestStep"],
                "StandardValue": d["StandardValue"],
                "UpperValue": d["UpperValue"],
                "LowerValue": d["LowerValue"],
                "MeasureValue": d["MeasureValue"],
                "MeasureUnit": d.get("MeasureUnit") or MISSING_VALUE,
                "TestResult": d["TestResult"],
                "TestBeginTime": d["TestBeginTime"],
                "TestEndTime": d["TestEndTime"],
            }
            for d in details
        ]

        test_record_id = report_repo.insert_report(
            conn,
            report=report,
            details=detail_rows,
            workpiece_id=flow_workpiece_id,
            bind_workpiece=bind_workpiece,
        )

        # 治具使用次数独立于 flow，只在报告事实写入后执行；幂等重复已在前方拒绝。
        if (
            modules["fixture_usage.track"].effective
            and fixture_id is not None
            and fixtureunit is not None
        ):
            fixture_testunit_repo.increment_usage(conn, fixture_id, fixtureunit)

        if flow_enabled and flow_context is not None and not is_historical_backfill:
            # 历史补传仍保留报告事实与治具计量，但不回写当前流程状态。
            _apply_flow_actions(
                conn,
                barcode=barcode,
                component_code=component_code,
                component_id=component_id,
                devicecode=devicecode,
                result=result,
                is_final_report=is_final_report,
                flow_context=flow_context,
                test_record_id=test_record_id,
                modules=modules,
                now=now_iso,
            )

    return {
        "success": True,
        "workpiece": barcode,
        "devicecode": devicecode,
        "result": result,
        "retest": is_retest,
        "request_id": request_id,
    }
