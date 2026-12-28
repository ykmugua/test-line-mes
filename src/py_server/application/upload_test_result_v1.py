"""用例：MES V1.3 整单测试结果上报。

入库写入 TestRecord（整单主表）与 TestRecordDetail（明细子表），
通过 RecordId 关联；幂等键 TestNo 在主表唯一。
"""

from __future__ import annotations

import time
from datetime import datetime

from sqlalchemy import select

from .. import config, db, engine as eg
from ..constants import MISSING_TRAYCODE, is_missing_traycode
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
    MISSING_VALUE,
    NEXT_END,
    NEXT_LOCK,
    RESULT_FAIL,
    RESULT_PASS,
    TEST_RESULT_FAIL,
    TEST_RESULT_PASS,
)
from ..repositories import (
    active_product_repo,
    fixture_testunit_repo,
    flow_store,
    product_flow_store,
    report_repo,
    report_route,
    workpiece_repo,
)
from ..repositories.base import (
    with_conn,
)


class UploadValidationError(Exception):
    """请求数据不合法（对应业务码 40001/40002）。"""


class UploadConflictError(Exception):
    """重复提交但内容冲突（对应业务码 409）。"""


def _parse_testexecutetime(text: str) -> datetime:
    """解析 yyyy/M/d HH:mm:ss.SSS；供将来按测试时间统计使用。"""
    for fmt in ("%Y/%m/%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=config.timezone())
        except ValueError:
            continue
    raise UploadValidationError(f"testexecutetime 格式不合法：{text}")


def _duration_seconds(text: str) -> int:
    """解析 HH:mm:ss.SSS 为整秒。"""
    try:
        parts = text.split(":")
        h, m = int(parts[0]), int(parts[1])
        sec = float(parts[2])
        return max(0, int(h * 3600 + m * 60 + sec))
    except (ValueError, IndexError):
        return 0


def execute(
    *,
    payload: dict,
    headers: dict,
    report_one,
) -> dict:
    """整单入库（主子表）+ 汇总维护；同一幂等键（test_no）重复提交幂等。"""
    barcode = payload["barcode"].strip()
    devicecode = payload["devicecode"].strip()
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
    # 幂等键（ADR-0036）：barcode|devicecode|testexecutetime，不含 testlongtime/stationunit/程序字段。
    idempotency_key = "|".join([
        barcode,
        devicecode,
        payload["testexecutetime"].strip(),
    ])
    request_id = idempotency_key
    result = payload["result"]
    if result not in (TEST_RESULT_PASS, TEST_RESULT_FAIL):
        raise UploadValidationError("result 只能是 1（PASS）或 0（FAIL）")
    is_final_report = payload["isfinalreport"]
    if is_final_report not in (FINAL_REPORT_TRUE, FINAL_REPORT_FALSE):
        raise UploadValidationError("isfinalreport 只能是 1 或 0")
    details = payload["details"]
    if not details:
        raise UploadValidationError("details 不得为空")
    for d in details:
        if d["TestResult"] not in (DETAIL_RESULT_PASS, DETAIL_RESULT_FAIL):
            raise UploadValidationError("明细 TestResult 只能是 1 或 0")

    # 幂等：主表按 request_id 查
    with with_conn() as conn:
        existing = report_repo.get_by_request_id(conn, request_id)
    if existing is not None:
        raise UploadValidationError("测试报告重复")

    # 严格解析：业务编号必须能反查到内部代理键；快照为 "/" 时视为无值，跳过反查。
    def _lookup_required(conn, table, code_field: str, code: str, label: str):
        code = str(code or "").strip()
        if code == MISSING_VALUE:
            return None
        row = conn.execute(select(table.c.id).where(table.c[code_field] == code)).fetchone()
        if row is None:
            raise UploadValidationError(f"{label} 未注册：{code}")
        return int(row["id"])

    with with_conn() as conn:
        component_id = _lookup_required(conn, eg.components, "component_code", payload["componentcode"], "componentcode")
        if component_id is None:
            raise UploadValidationError("componentcode 不能为 /")
        device_id_internal = _lookup_required(conn, eg.devices, "device_code", devicecode, "devicecode")
        if device_id_internal is None:
            raise UploadValidationError("devicecode 不能为 /")
        device_meta = conn.execute(
            select(eg.devices.c.device_model, eg.devices.c.station_count).where(eg.devices.c.id == device_id_internal)
        ).fetchone()
        device_model = str(device_meta["device_model"] or "") if device_meta is not None else ""
        station_count = max(1, int(device_meta.get("station_count") or 1)) if device_meta is not None else 1
        if station_no >= station_count:
            raise UploadValidationError(f"stationunit {station_no} 超出设备 {devicecode} 的工位数 {station_count}")
        fixture_id = _lookup_required(conn, eg.fixtures, "fixture_code", fixturecode, "fixturecode")
        fixture_meta = None
        if fixture_id is not None:
            fixture_meta = conn.execute(
                select(eg.fixtures.c.fixture_model, eg.fixtures.c.unit_count).where(
                    eg.fixtures.c.id == fixture_id
                )
            ).fetchone()

        # V1.4 程序协议：programcode/programversion/programplanname（"/" 表示空）。
        program_code_raw = str(payload["programcode"] or "").strip()
        program_version_raw = str(payload["programversion"] or "").strip()
        program_plan_name_raw = str(payload["programplanname"] or "").strip()
        program_id = None
        program_version_id = None
        program_plan_id = None
        if program_code_raw == MISSING_VALUE:
            if program_version_raw != MISSING_VALUE or program_plan_name_raw != MISSING_VALUE:
                raise UploadValidationError("programcode 为 / 时，programversion 与 programplanname 也必须为 /")
        else:
            if program_version_raw == MISSING_VALUE:
                raise UploadValidationError("programcode 非 / 时，programversion 不能为 /")
            program = conn.execute(
                select(eg.programs.c.id).where(
                    eg.programs.c.program_code == program_code_raw,
                    eg.programs.c.deleted == 0,
                )
            ).fetchone()
            if program is None:
                raise UploadValidationError(f"programcode 未注册：{program_code_raw}")
            program_id = int(program["id"])
            program_version = conn.execute(
                select(eg.program_versions.c.id).where(
                    eg.program_versions.c.program_id == program_id,
                    eg.program_versions.c.program_version == program_version_raw,
                    eg.program_versions.c.deleted == 0,
                )
            ).fetchone()
            if program_version is None:
                raise UploadValidationError(
                    f"programversion 未注册或不属于该程序：{program_code_raw} {program_version_raw}"
                )
            program_version_id = int(program_version["id"])
            if program_plan_name_raw != MISSING_VALUE:
                program_plan = conn.execute(
                    select(eg.program_plans.c.id).where(
                        eg.program_plans.c.program_version_id == program_version_id,
                        eg.program_plans.c.program_plan_name == program_plan_name_raw,
                        eg.program_plans.c.deleted == 0,
                    )
                ).fetchone()
                if program_plan is None:
                    raise UploadValidationError(
                        f"programplanname 未注册或不属于该版本：{program_code_raw} {program_version_raw} {program_plan_name_raw}"
                    )
                program_plan_id = int(program_plan["id"])

    resolved_component_id = component_id
    resolved_device_id = device_id_internal
    resolved_fixture_id = fixture_id
    resolved_program_id = program_id
    resolved_program_version_id = program_version_id
    resolved_program_plan_id = program_plan_id

    duration = _duration_seconds(payload["testlongtime"])
    now_ts = int(time.time())
    active = None
    from ..repositories import workpiece_checkin_repo

    with with_conn() as flow_conn:
        active = workpiece_checkin_repo.find_active_product(flow_conn, barcode)
        process_code = str((active or {}).get("process_code") or "")
        current_step = str((active or {}).get("current_step") or "")
        if not current_step:
            overview = flow_store.get_overview_by_barcode(barcode, conn=flow_conn) or {}
            process_code = process_code or str(overview.get("process_code") or "")
            current_step = str(overview.get("current_step") or "")
        step_info = None
        if process_code and current_step:
            route = workpiece_checkin_repo.find_process_route(flow_conn, process_code, current_step)
            if route is not None:
                step_info = {
                    "step_no": current_step,
                    "step_name": f"{process_code}-{current_step}",
                    "success_next_step": str(route.get("success_next_step") or ""),
                    "fail_next_step": str(route.get("fail_next_step") or NEXT_LOCK),
                }
        if not process_code:
            process = workpiece_checkin_repo.find_process_for_product(
                flow_conn, payload["componentcode"]
            )
            process_code = str((process or {}).get("process_code") or "")
        if not current_step and process_code:
            current_step = workpiece_checkin_repo.find_step_for_station(
                flow_conn,
                process_code,
                device_model,
                station_no,
            ) or workpiece_checkin_repo.find_first_step(flow_conn, process_code)
        if step_info is None and process_code and current_step:
            route = workpiece_checkin_repo.find_process_route(flow_conn, process_code, current_step)
            if route is not None:
                step_info = {
                    "step_no": current_step,
                    "step_name": f"{process_code}-{current_step}",
                    "success_next_step": str(route.get("success_next_step") or ""),
                    "fail_next_step": str(route.get("fail_next_step") or NEXT_LOCK),
                }
    traycode = str((active or {}).get("traycode") or MISSING_TRAYCODE)
    step_no = str(step_info["step_no"]) if step_info else ""
    if not step_no:
        step_no = current_step

    with with_conn() as conn:
        resolved_process_id = _lookup_required(conn, eg.processes, "process_code", process_code, "process_code")
        resolved_step_id = _lookup_required(conn, eg.steps, "step_no", step_no, "step_no")
        resource = workpiece_checkin_repo.find_step_configuration(conn, process_code, step_no)
        if resource is None:
            raise UploadValidationError(f"工艺 {process_code} 工序 {step_no} 的工序配置不存在")
        assignment = next(
            (
                item for item in resource.get("station_fixtures") or []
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

    # 复测判定：同一条码已有测试记录即为复测
    with with_conn() as conn:
        is_retest = report_repo.has_barcode(conn, barcode)

    # 每条明细作为一条内部结果上报（保留原有可信性/联锁链路）
    for detail in details:
        report_one(
            workpiece=barcode,
            device_id=devicecode,
            test_item=detail["TestItem"],
            result=detail["TestResult"],
            measured_value=detail["MeasureValue"],
            # V1.3 协议没有 SHA256 字段；可信性判定改用设备此前通过
            # /api/program/status 上报的指纹，避免“只有版本没有校验和”被误判为不可信。
            program_version=None,
            program_sha256=None,
            product=payload["componentcode"],
            tested_at=_parse_testexecutetime(payload["testexecutetime"]).isoformat(),
        )

    # 写主子表
    report = {
        "request_id": request_id,
        "barcode": barcode,
        "componentcode": payload["componentcode"],
            "component_id": resolved_component_id,
        "devicecode": devicecode,
        "device_id": resolved_device_id,
        "stationunit": station_no,
        "fixturecode": fixturecode,
        "fixture_id": resolved_fixture_id,
        "program_version_id": resolved_program_version_id,
        "fixtureunit": fixtureunit,
        "program_id": resolved_program_id,
        "program_code": program_code_raw,
        "program_plan_id": resolved_program_plan_id,
        "program_plan_name": program_plan_name_raw,
        "program_version": program_version_raw,
        "testexecutetime": payload["testexecutetime"],
        "testlongtime": payload["testlongtime"],
        "result": result,
        "isfinalreport": is_final_report,
        "step_no": step_no,
        "process_code": process_code,
        "process_id": resolved_process_id,
        "step_id": resolved_step_id,
        "traycode": traycode,
        "created_at": db.utc_now_iso(),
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
    flow_status_now = db.utc_now_iso()
    with with_conn() as conn:
        test_record_id = report_repo.insert_report(
            conn, report=report, details=detail_rows
        )
        if resolved_fixture_id is not None and fixtureunit is not None:
            fixture_testunit_repo.increment_usage(conn, resolved_fixture_id, fixtureunit)
        flow_store.refresh_overview_snapshot(conn, barcode=barcode)
        if step_info and is_final_report == FINAL_REPORT_TRUE:
            current_step = str(step_info["step_no"])
            next_step = (
                str(step_info.get("fail_next_step") or NEXT_LOCK)
                if result == TEST_RESULT_FAIL
                else str(step_info.get("success_next_step") or "")
            )
            board_status = (
                BOARD_LOCK
                if result == TEST_RESULT_FAIL
                else BOARD_FINAL
                if next_step == NEXT_END
                else BOARD_NORMAL
            )
            effective_current_step = (
                next_step if board_status == BOARD_NORMAL and next_step else current_step
            )
            active_next_step = next_step
            if board_status == BOARD_NORMAL and effective_current_step:
                next_route = workpiece_checkin_repo.find_process_route(
                    conn, process_code, effective_current_step
                )
                if next_route is not None:
                    active_next_step = str(next_route.get("success_next_step") or "")
            flow_store.set_workpiece_status(
                conn,
                barcode,
                status=RESULT_FAIL if result == TEST_RESULT_FAIL else RESULT_PASS,
                locked=(result == TEST_RESULT_FAIL),
                lock_reason=("测试失败" if result == TEST_RESULT_FAIL else None),
                lock_device_id=devicecode if result == TEST_RESULT_FAIL else None,
                now=flow_status_now,
            )
            flow_store.get_or_create_overview(
                conn,
                barcode=barcode,
                process_code=process_code,
                flow_status=(
                    FLOW_STATUS_COMPLETED if board_status == BOARD_FINAL
                    else FLOW_STATUS_IN_PROCESS if board_status == BOARD_NORMAL
                    else FLOW_STATUS_OFFLINE if board_status == BOARD_LOCK else FLOW_STATUS_IN_PROCESS
                ),
                current_step=effective_current_step,
                next_step=active_next_step,
                now=flow_status_now,
            )
            flow_store.append_route_log(
                conn,
                barcode=barcode,
                event_type=FLOW_EVENT_TEST_PASS if result == TEST_RESULT_PASS else FLOW_EVENT_TEST_FAIL,
                from_step=current_step,
                to_step=active_next_step or None,
                flow_status_after=(
                    FLOW_STATUS_COMPLETED if board_status == BOARD_FINAL
                    else FLOW_STATUS_IN_PROCESS if board_status == BOARD_NORMAL
                    else FLOW_STATUS_OFFLINE
                ),
                device_id=devicecode,
                test_record_id=test_record_id,
                note="test pass" if result == TEST_RESULT_PASS else "test fail",
                occurred_at=flow_status_now,
            )

    # 写产品流转库（当前状态 + 流转记录）
    if step_info and is_final_report == FINAL_REPORT_TRUE:
        active_product_repo.upsert({
            "barcode": barcode,
            "componentcode": payload["componentcode"],
            "component_id": resolved_component_id,
            "traycode": traycode,
            "tray_slot": str((active or {}).get("tray_slot")) if (active or {}).get("tray_slot") is not None else MISSING_VALUE,
            "board_status": board_status,
            "process_code": str((active or {}).get("process_code") or ""),
            "current_step": effective_current_step,
            "next_step": active_next_step,
            "last_report_device": devicecode,
            "last_report_note": "test pass" if result == TEST_RESULT_PASS else "test fail",
            "updated_at": db.utc_now_iso(),
        })
        # 新版规则：工艺完成只更新流转状态，不等同物理下线；FAIL 也保留工序位置。

    return {
        "success": True,
        "workpiece": barcode,
        "devicecode": devicecode,
        "result": result,
        "retest": is_retest,
        "request_id": request_id,
    }
