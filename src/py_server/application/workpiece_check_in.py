"""产品进站校验用例：只读判定，不产生任何状态变更。

首批将两项业务校验拆成可配置模块：
- ``checkin.flow_route``：产品/工艺/工序/路线/工位资源/载具/联锁等流程相关判定；
- ``checkin.fixture_usage_limit``：治具测试单元使用次数上限。

基础请求格式（工位号、治具测试单元号）不可关闭；所有已启用业务校验关闭时，
接口在格式校验通过后直接放行且不写任何业务状态。
"""

from __future__ import annotations

from dataclasses import dataclass

from .. import constants
from ..domain.interlock.policy import InterlockPolicy, InterlockReason
from ..domain.trust.verdict import TrustVerdict
from ..domain.workpiece.model import Workpiece
from ..repositories import (
    device_station_repo,
    fixture_testunit_repo,
    process_resource_repo,
    workpiece_checkin_repo,
)
from ..repositories.base import Conn, with_read_conn
from . import feature_modules as feature_uc


@dataclass(frozen=True)
class CheckInRequest:
    """application 层输入，不依赖 FastAPI。"""

    barcode: str
    devicecode: str
    stationunit: str
    fixturecode: str
    fixtureunit: str
    traycode: str


@dataclass(frozen=True)
class CheckInResult:
    """application 层输出，不依赖 FastAPI。"""

    success: bool
    code: str
    message: str
    processcode: str = ""
    stepon: str = ""

    def envelope(self) -> dict:
        """转换成接口业务信封。"""
        return {
            "success": self.success,
            "code": self.code,
            "message": self.message,
            "data": (
                {"processcode": self.processcode, "stepon": self.stepon}
                if self.success
                else None
            ),
        }


@dataclass(frozen=True)
class _CheckInContext:
    active: dict | None
    componentcode: str
    processcode: str
    stepon: str


def _reject(message: str) -> CheckInResult:
    """构造统一失败结果。"""
    return CheckInResult(False, "400", f"产品进站失败：{message}")


def _basic_request_format(request: CheckInRequest) -> tuple[int | None, int | None, CheckInResult | None]:
    """校验不可关闭的请求格式，返回工位号、治具测试单元号或失败结果。"""
    raw_station = str(request.stationunit or "").strip()
    try:
        station_no = int(raw_station)
    except (TypeError, ValueError):
        return None, None, _reject(f"工位号 {request.stationunit} 不合法")
    if station_no < 0:
        return None, None, _reject(f"工位号 {request.stationunit} 必须为非负整数")

    raw_fixture_unit = str(request.fixtureunit or "").strip()
    if raw_fixture_unit in ("", constants.MISSING_VALUE):
        fixture_unit_no = None
    else:
        try:
            fixture_unit_no = int(raw_fixture_unit)
        except (TypeError, ValueError):
            return station_no, None, _reject(f"治具测试单元号 {request.fixtureunit} 不合法")
        if fixture_unit_no < 0:
            return station_no, None, _reject(
                f"治具测试单元号 {request.fixtureunit} 必须为非负整数"
            )
    return station_no, fixture_unit_no, None


def _discover_context(flow_conn: Conn, mes_conn: Conn, request: CheckInRequest) -> _CheckInContext:
    """只读读取当前产品上下文，用于选择工艺/工序作用域覆盖。"""
    active = workpiece_checkin_repo.find_active_product(flow_conn, request.barcode)
    componentcode = str((active or {}).get("componentcode") or "")
    if not componentcode:
        componentcode = workpiece_checkin_repo.find_component_code(flow_conn, request.barcode)
    processcode = str((active or {}).get("process_code") or "")
    stepon = str((active or {}).get("current_step") or "")
    if componentcode and not processcode:
        usable_processes = process_resource_repo.usable_processes_for_component(
            mes_conn, componentcode
        )
        if usable_processes:
            processcode = str(usable_processes[0].get("process_code") or "")
    return _CheckInContext(
        active=active,
        componentcode=componentcode,
        processcode=processcode,
        stepon=stepon,
    )


def _check_interlock(
    flow_conn: Conn,
    mes_conn: Conn,
    request: CheckInRequest,
    componentcode: str,
) -> str:
    """复用现有锁定、FAIL 和前道放行规则；不检查当前设备程序。"""
    from ..repositories import flow_store, workpiece_repo

    wp_row = workpiece_repo.get_workpiece(flow_conn, request.barcode)
    workpiece = Workpiece.from_row(wp_row) if wp_row else None
    last_unlock = flow_store.last_unlock(flow_conn, request.barcode)
    if workpiece is not None and last_unlock:
        workpiece.manual_release_at = last_unlock["unlocked_at"]
        workpiece.unlock_by = last_unlock["operator"]
        workpiece.unlock_reason = last_unlock["reason"]
    upstreams = tuple(workpiece_checkin_repo.upstream_devices(mes_conn, componentcode, request.devicecode))
    trusted_pass = tuple(
        upstream
        for upstream in upstreams
        if workpiece_checkin_repo.has_trusted_pass(
            mes_conn,
            barcode=request.barcode,
            device_id=upstream,
            componentcode=componentcode,
        )
    )
    decision = InterlockPolicy.evaluate(
        workpiece=workpiece,
        device_id=request.devicecode,
        product=componentcode,
        trust=TrustVerdict.ok(),
        upstreams=upstreams,
        trusted_pass_upstreams=trusted_pass,
        trust_detail="",
    )
    if decision.allowed:
        return ""
    if decision.reason is InterlockReason.WORKPIECE_LOCKED:
        return "该产品当前处于锁定状态，测试结果为FAIL"
    if decision.reason is InterlockReason.WORKPIECE_FAILED:
        return "该产品测试结果为FAIL"
    if decision.reason is InterlockReason.UPSTREAM_MISSING:
        return "前道工序未完成：" + "、".join(decision.upstream_missing)
    return decision.detail or "产品状态不允许进站"


def _check_flow_route(
    flow_conn: Conn,
    mes_conn: Conn,
    request: CheckInRequest,
    context: _CheckInContext,
    station_no: int,
    fixture_unit_no: int | None,
) -> tuple[CheckInResult | None, str, str]:
    """执行 checkin.flow_route 的全部流程相关校验，不含使用次数上限。"""
    active = context.active
    componentcode = context.componentcode
    if not active and not componentcode:
        return _reject("产品不存在"), "", ""

    usable_processes = process_resource_repo.usable_processes_for_component(mes_conn, componentcode)
    active_process_code = str((active or {}).get("process_code") or "")
    if active_process_code:
        process = next(
            (item for item in usable_processes if str(item.get("process_code") or "") == active_process_code),
            None,
        )
        if process is None:
            return _reject(f"工艺 {active_process_code} 对产品型号 {componentcode} 不可用或未启用"), active_process_code, ""
    else:
        process = usable_processes[0] if usable_processes else None
    if process is None:
        return _reject("未找到产品对应的可用工艺配置"), "", ""

    processcode = str(process["process_code"])
    stepon = str((active or {}).get("current_step") or "")
    if not stepon:
        return _reject("缺少产品当前应执行工序"), processcode, ""
    if workpiece_checkin_repo.find_process_route(mes_conn, processcode, stepon) is None:
        return _reject(f"工艺 {processcode} 未配置工序 {stepon}"), processcode, stepon

    resource = workpiece_checkin_repo.find_step_configuration(mes_conn, processcode, stepon)
    if resource is None:
        return _reject(f"工艺 {processcode} 工序 {stepon} 的工序配置不存在"), processcode, stepon

    device = workpiece_checkin_repo.find_device(mes_conn, request.devicecode)
    if device is None:
        return _reject(f"当前设备 {request.devicecode} 未注册"), processcode, stepon
    if not bool(device.get("enabled")):
        return _reject(f"当前设备 {request.devicecode} 已禁用"), processcode, stepon
    station_count = max(1, int(device.get("station_count") or 1))
    if station_no >= station_count:
        return _reject(
            f"工位 {station_no + 1} 超出设备 {request.devicecode} 的工位数 {station_count}"
        ), processcode, stepon
    station_state = device_station_repo.get_station_state(request.devicecode, station_no, conn=mes_conn)
    if station_state is None:
        return _reject(f"当前设备 {request.devicecode} 工位 {station_no + 1} 不存在"), processcode, stepon
    if not station_state["enabled"]:
        return _reject(f"设备 {request.devicecode} 工位 {station_no + 1} 已禁用"), processcode, stepon

    device_model = str(device.get("device_model") or "")
    if not device_model:
        return _reject(f"当前设备 {request.devicecode} 缺少设备型号配置"), processcode, stepon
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
        return _reject(
            f"工艺 {processcode} 工序 {stepon} 未给设备型号 {device_model} 的工位 {station_no + 1} 配置治具"
        ), processcode, stepon
    assigned_fixture_model = str(assignment.get("fixture_model") or "").strip()
    if assigned_fixture_model:
        if request.fixturecode == constants.MISSING_VALUE:
            return _reject(
                f"当前设备工位要求治具型号 {assigned_fixture_model}，不能上报空治具"
            ), processcode, stepon
        fixture = workpiece_checkin_repo.find_fixture(mes_conn, request.fixturecode)
        if fixture is None:
            return _reject(f"当前治具 {request.fixturecode} 未注册"), processcode, stepon
        fixture_model = str(fixture.get("fixture_model") or "")
        if not fixture_model:
            return _reject(f"当前治具 {request.fixturecode} 缺少治具型号配置"), processcode, stepon
        if fixture_model != assigned_fixture_model:
            return _reject(
                f"当前治具 {request.fixturecode} 的型号为 {fixture_model}，"
                f"与设备工位要求的型号 {assigned_fixture_model} 不匹配"
            ), processcode, stepon
        if not bool(fixture.get("enabled")):
            return _reject(f"当前治具 {request.fixturecode} 已禁用"), processcode, stepon
        if fixture_unit_no is None:
            return _reject("当前设备工位要求治具测试单元，fixtureunit 不能为 /"), processcode, stepon
        unit_count = max(1, int(fixture.get("unit_count") or 1))
        if fixture_unit_no >= unit_count:
            return _reject(
                f"治具测试单元 {fixture_unit_no + 1} 超出当前治具 {request.fixturecode} 的单元数 {unit_count}"
            ), processcode, stepon
        unit_state = fixture_testunit_repo.get_fixture_testunit_state(
            request.fixturecode,
            fixture_unit_no,
            conn=mes_conn,
        )
        if unit_state is None:
            return _reject(
                f"当前治具 {request.fixturecode} 测试单元 {fixture_unit_no + 1} 不存在"
            ), processcode, stepon
        if not unit_state["testunit_enabled"]:
            return _reject(
                f"当前治具 {request.fixturecode} 测试单元 {fixture_unit_no + 1} 已禁用"
            ), processcode, stepon
    elif request.fixturecode != constants.MISSING_VALUE:
        return _reject(
            f"设备型号 {device_model} 工位 {station_no + 1} 未配置治具，治具码必须为 /"
        ), processcode, stepon
    elif str(request.fixtureunit or "").strip() != constants.MISSING_VALUE:
        return _reject(
            f"设备型号 {device_model} 工位 {station_no + 1} 未配置治具，fixtureunit 必须为 /"
        ), processcode, stepon

    if resource["tray_model_set"]:
        tray = workpiece_checkin_repo.find_tray(mes_conn, request.traycode)
        if tray is None:
            return _reject(f"当前载具 {request.traycode} 未注册"), processcode, stepon
        tray_model = str(tray.get("tray_model") or "")
        if not tray_model:
            return _reject(f"当前载具 {request.traycode} 缺少载具型号配置"), processcode, stepon
        if tray_model not in resource["tray_model_set"]:
            return _reject(
                f"当前载具 {request.traycode} 的型号为 {tray_model}，"
                f"与工序要求的型号 {'/'.join(resource['tray_model_set'])} 不匹配"
            ), processcode, stepon

    interlock_error = _check_interlock(flow_conn, mes_conn, request, componentcode)
    if interlock_error:
        return _reject(interlock_error), processcode, stepon

    if active and not constants.is_missing_traycode(request.traycode):
        bound_traycode = str(active.get("traycode") or "")
        if bound_traycode != request.traycode:
            return _reject(
                f"产品 {request.barcode} 当前绑定载具为 {bound_traycode or '/'}，"
                f"与请求载具 {request.traycode} 不匹配"
            ), processcode, stepon

    return None, processcode, stepon


def _check_fixture_usage_limit(
    mes_conn: Conn,
    request: CheckInRequest,
    fixture_unit_no: int | None,
) -> CheckInResult | None:
    """执行 checkin.fixture_usage_limit；只判定上限，不重复其他治具校验。"""
    if request.fixturecode == constants.MISSING_VALUE or fixture_unit_no is None:
        return None
    fixture = workpiece_checkin_repo.find_fixture(mes_conn, request.fixturecode)
    if fixture is None:
        return None
    unit_state = fixture_testunit_repo.get_fixture_testunit_state(
        request.fixturecode,
        fixture_unit_no,
        conn=mes_conn,
    )
    if unit_state is None or not unit_state["usage_limit_reached"]:
        return None
    return _reject(
        f"当前治具 {request.fixturecode} 测试单元 {fixture_unit_no + 1} 已达到使用次数上限"
        f"（{unit_state['usage_count']}/{unit_state['max_usage_count']}）"
    )


def execute(request: CheckInRequest, *, conn: Conn | None = None) -> CheckInResult:
    """执行只读进站资格校验。"""
    if conn is not None:
        return _execute(conn, conn, request)
    with with_read_conn() as own:
        return _execute(own, own, request)


def _execute(flow_conn: Conn, mes_conn: Conn, request: CheckInRequest) -> CheckInResult:
    """在只读连接中执行格式校验与已启用业务校验。"""
    station_no, fixture_unit_no, format_error = _basic_request_format(request)
    if format_error is not None:
        return format_error
    assert station_no is not None

    context = _discover_context(flow_conn, mes_conn, request)
    modules = feature_uc.resolve_feature_modules(
        process_code=context.processcode,
        step_no=context.stepon,
        conn=mes_conn,
    )
    flow_route_enabled = bool(modules["checkin.flow_route"].effective)
    fixture_limit_enabled = bool(modules["checkin.fixture_usage_limit"].effective)

    processcode = context.processcode if flow_route_enabled else ""
    stepon = context.stepon if flow_route_enabled else ""

    if flow_route_enabled:
        error, checked_process, checked_step = _check_flow_route(
            flow_conn,
            mes_conn,
            request,
            context,
            station_no,
            fixture_unit_no,
        )
        if error is not None:
            return error
        processcode = checked_process
        stepon = checked_step

    if fixture_limit_enabled:
        limit_error = _check_fixture_usage_limit(mes_conn, request, fixture_unit_no)
        if limit_error is not None:
            return limit_error

    return CheckInResult(
        True,
        "200",
        "产品允许进站",
        processcode=processcode,
        stepon=stepon,
    )
