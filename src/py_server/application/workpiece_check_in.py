"""产品进站校验用例：只读判定，不产生任何状态变更。

进站业务校验拆为独立可配置模块，并由 ``_execute`` 按固定顺序执行启用项：

- ``checkin.product_route``：产品、工艺、工序、路线与工序配置；
- ``checkin.device_station``：设备、工位与工位治具分配；
- ``checkin.fixture``：治具与治具测试单元；
- ``checkin.tray``：载具主数据及在制绑定一致性；
- ``checkin.interlock``：锁定、FAIL 与前道放行；
- ``checkin.fixture_usage_limit``：治具测试单元使用次数上限；
- ``checkin.program.registered`` / ``enabled`` / ``binding_match``：进站程序字段。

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
    master_data_repo,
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
    programcode: str | None = None
    programversion: str | None = None
    programplanname: str | None = None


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


@dataclass(frozen=True)
class _CheckInFacts:
    """一次进站判定共享的只读预取结果。"""

    request: CheckInRequest
    context: _CheckInContext
    connection: Conn
    station_no: int
    fixture_unit_no: int | None
    usable_processes: tuple[dict, ...]
    process_route: dict | None
    resource: dict | None
    device: dict | None
    station_state: dict | None
    device_model: str
    assignment: dict | None
    fixture: dict | None
    fixture_unit_state: dict | None
    program_code: str
    program_version_name: str
    program_plan_name: str
    program: dict | None
    program_version: dict | None
    program_plan: dict | None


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
    """只读读取当前产品上下文，用于选择工艺/工序作用域覆盖和返回 data。"""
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


def _normalize_program_field(value: str | None) -> str:
    """将缺省、空串和 null 统一为协议缺省值 ``/``。"""
    normalized = str(value or "").strip()
    return constants.MISSING_VALUE if normalized == "" else normalized


def _build_facts(
    mes_conn: Conn,
    request: CheckInRequest,
    context: _CheckInContext,
    station_no: int,
    fixture_unit_no: int | None,
) -> _CheckInFacts:
    """集中预取进站判定所需只读数据，供各校验单元独立消费。"""
    usable_processes = tuple(
        process_resource_repo.usable_processes_for_component(
            mes_conn, context.componentcode
        )
    )
    process_route = None
    resource = None
    if context.processcode and context.stepon:
        process_route = workpiece_checkin_repo.find_process_route(
            mes_conn, context.processcode, context.stepon
        )
        resource = workpiece_checkin_repo.find_step_configuration(
            mes_conn, context.processcode, context.stepon
        )

    device = workpiece_checkin_repo.find_device(mes_conn, request.devicecode)
    station_state = None
    if device is not None:
        station_state = device_station_repo.get_station_state(
            request.devicecode, station_no, conn=mes_conn
        )
    device_model = str((device or {}).get("device_model") or "")
    assignment = None
    if resource is not None and device_model:
        assignment = next(
            (
                item
                for item in resource.get("station_fixtures") or []
                if str(item.get("device_model") or "") == device_model
                and int(item.get("station_no") or 0) == station_no
            ),
            None,
        )

    fixture = None
    if request.fixturecode != constants.MISSING_VALUE:
        fixture = workpiece_checkin_repo.find_fixture(mes_conn, request.fixturecode)
    fixture_unit_state = None
    if fixture is not None and fixture_unit_no is not None:
        fixture_unit_state = fixture_testunit_repo.get_fixture_testunit_state(
            request.fixturecode,
            fixture_unit_no,
            conn=mes_conn,
        )

    program_code = _normalize_program_field(request.programcode)
    program_version_name = _normalize_program_field(request.programversion)
    program_plan_name = _normalize_program_field(request.programplanname)
    program = None
    program_version = None
    program_plan = None
    if program_code != constants.MISSING_VALUE:
        program = master_data_repo.find_program_by_code_any(mes_conn, program_code)
        if program is not None:
            program_version = master_data_repo.find_program_version_any(
                mes_conn, int(program["id"]), program_version_name
            )
        if program_version is not None and program_plan_name != constants.MISSING_VALUE:
            program_plan = master_data_repo.find_program_plan_any(
                mes_conn, int(program_version["id"]), program_plan_name
            )

    return _CheckInFacts(
        request=request,
        context=context,
        connection=mes_conn,
        station_no=station_no,
        fixture_unit_no=fixture_unit_no,
        usable_processes=usable_processes,
        process_route=process_route,
        resource=resource,
        device=device,
        station_state=station_state,
        device_model=device_model,
        assignment=assignment,
        fixture=fixture,
        fixture_unit_state=fixture_unit_state,
        program_code=program_code,
        program_version_name=program_version_name,
        program_plan_name=program_plan_name,
        program=program,
        program_version=program_version,
        program_plan=program_plan,
    )


def _check_product_route(facts: _CheckInFacts) -> CheckInResult | None:
    """校验产品存在、工艺可用、当前工序、工艺路线及工序资源配置。"""
    active = facts.context.active
    componentcode = facts.context.componentcode
    if not active and not componentcode:
        return _reject("产品不存在")

    active_process_code = str((active or {}).get("process_code") or "")
    if active_process_code:
        process = next(
            (
                item
                for item in facts.usable_processes
                if str(item.get("process_code") or "") == active_process_code
            ),
            None,
        )
        if process is None:
            return _reject(
                f"工艺 {active_process_code} 对产品型号 {componentcode} 不可用或未启用"
            )
    else:
        process = facts.usable_processes[0] if facts.usable_processes else None
    if process is None:
        return _reject("未找到产品对应的可用工艺配置")

    processcode = str(process["process_code"])
    stepon = str((active or {}).get("current_step") or "")
    if not stepon:
        return _reject("缺少产品当前应执行工序")
    if facts.process_route is None:
        return _reject(f"工艺 {processcode} 未配置工序 {stepon}")
    if facts.resource is None:
        return _reject(f"工艺 {processcode} 工序 {stepon} 的工序配置不存在")
    return None


def _check_device_station(facts: _CheckInFacts) -> CheckInResult | None:
    """校验设备注册/启用/型号、工位范围/状态及工位治具分配。"""
    request = facts.request
    device = facts.device
    if device is None:
        return _reject(f"当前设备 {request.devicecode} 未注册")
    if not bool(device.get("enabled")):
        return _reject(f"当前设备 {request.devicecode} 已禁用")
    station_count = max(1, int(device.get("station_count") or 1))
    if facts.station_no >= station_count:
        return _reject(
            f"工位 {facts.station_no + 1} 超出设备 {request.devicecode} 的工位数 {station_count}"
        )
    if facts.station_state is None:
        return _reject(
            f"当前设备 {request.devicecode} 工位 {facts.station_no + 1} 不存在"
        )
    if not facts.station_state["enabled"]:
        return _reject(
            f"设备 {request.devicecode} 工位 {facts.station_no + 1} 已禁用"
        )
    if not facts.device_model:
        return _reject(f"当前设备 {request.devicecode} 缺少设备型号配置")

    # resource 缺失属于 product_route；关闭 product_route 时不能因缺少上游配置
    # 误报成设备工位失败。resource 存在但分配缺失时仍由本模块拦截。
    if facts.resource is not None and facts.assignment is None:
        return _reject(
            f"工艺 {facts.context.processcode} 工序 {facts.context.stepon} "
            f"未给设备型号 {facts.device_model} 的工位 {facts.station_no + 1} 配置治具"
        )
    return None


def _check_fixture(facts: _CheckInFacts) -> CheckInResult | None:
    """校验治具要求、注册、型号、启用状态与治具测试单元。"""
    assignment = facts.assignment
    if assignment is None:
        return None

    request = facts.request
    assigned_fixture_model = str(assignment.get("fixture_model") or "").strip()
    if assigned_fixture_model:
        if request.fixturecode == constants.MISSING_VALUE:
            return _reject(
                f"当前设备工位要求治具型号 {assigned_fixture_model}，不能上报空治具"
            )
        fixture = facts.fixture
        if fixture is None:
            return _reject(f"当前治具 {request.fixturecode} 未注册")
        fixture_model = str(fixture.get("fixture_model") or "")
        if not fixture_model:
            return _reject(f"当前治具 {request.fixturecode} 缺少治具型号配置")
        if fixture_model != assigned_fixture_model:
            return _reject(
                f"当前治具 {request.fixturecode} 的型号为 {fixture_model}，"
                f"与设备工位要求的型号 {assigned_fixture_model} 不匹配"
            )
        if not bool(fixture.get("enabled")):
            return _reject(f"当前治具 {request.fixturecode} 已禁用")
        if facts.fixture_unit_no is None:
            return _reject("当前设备工位要求治具测试单元，fixtureunit 不能为 /")
        unit_count = max(1, int(fixture.get("unit_count") or 1))
        if facts.fixture_unit_no >= unit_count:
            return _reject(
                f"治具测试单元 {facts.fixture_unit_no + 1} 超出当前治具 "
                f"{request.fixturecode} 的单元数 {unit_count}"
            )
        unit_state = facts.fixture_unit_state
        if unit_state is None:
            return _reject(
                f"当前治具 {request.fixturecode} 测试单元 {facts.fixture_unit_no + 1} 不存在"
            )
        if not unit_state["testunit_enabled"]:
            return _reject(
                f"当前治具 {request.fixturecode} 测试单元 {facts.fixture_unit_no + 1} 已禁用"
            )
    elif request.fixturecode != constants.MISSING_VALUE:
        return _reject(
            f"设备型号 {facts.device_model} 工位 {facts.station_no + 1} 未配置治具，治具码必须为 /"
        )
    elif str(request.fixtureunit or "").strip() != constants.MISSING_VALUE:
        return _reject(
            f"设备型号 {facts.device_model} 工位 {facts.station_no + 1} 未配置治具，fixtureunit 必须为 /"
        )
    return None


def _check_tray(facts: _CheckInFacts) -> CheckInResult | None:
    """校验工序载具型号要求以及请求载具与在制绑定的一致性。"""
    request = facts.request
    resource = facts.resource
    tray_model_set = resource.get("tray_model_set") if resource is not None else None
    if tray_model_set:
        tray = workpiece_checkin_repo.find_tray(facts.connection, request.traycode)
        if tray is None:
            return _reject(f"当前载具 {request.traycode} 未注册")
        tray_model = str(tray.get("tray_model") or "")
        if not tray_model:
            return _reject(f"当前载具 {request.traycode} 缺少载具型号配置")
        if tray_model not in tray_model_set:
            return _reject(
                f"当前载具 {request.traycode} 的型号为 {tray_model}，"
                f"与工序要求的型号 {'/'.join(tray_model_set)} 不匹配"
            )

    active = facts.context.active
    if active and not constants.is_missing_traycode(request.traycode):
        bound_traycode = str(active.get("traycode") or "")
        if bound_traycode != request.traycode:
            return _reject(
                f"产品 {request.barcode} 当前绑定载具为 {bound_traycode or '/'}，"
                f"与请求载具 {request.traycode} 不匹配"
            )
    return None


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


def _check_interlock_module(
    flow_conn: Conn,
    mes_conn: Conn,
    request: CheckInRequest,
    componentcode: str,
) -> CheckInResult | None:
    """把既有联锁错误串统一为进站业务失败结果。"""
    error = _check_interlock(flow_conn, mes_conn, request, componentcode)
    return _reject(error) if error else None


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


def _check_program_registered(facts: _CheckInFacts) -> CheckInResult | None:
    """校验上报程序、版本、计划存在、从属关系一致且未删除。"""
    if facts.program_code == constants.MISSING_VALUE:
        return None
    if facts.program is None or int(facts.program.get("deleted") or 0) != 0:
        return _reject(f"programcode 未注册：{facts.program_code}")
    if facts.program_version is None or int(facts.program_version.get("deleted") or 0) != 0:
        return _reject(
            f"programversion 未注册或不属于该程序："
            f"{facts.program_code} {facts.program_version_name}"
        )
    if facts.program_plan_name != constants.MISSING_VALUE and (
        facts.program_plan is None or int(facts.program_plan.get("deleted") or 0) != 0
    ):
        return _reject(
            f"programplanname 未注册或不属于该版本："
            f"{facts.program_code} {facts.program_version_name} {facts.program_plan_name}"
        )
    return None


def _check_program_enabled(facts: _CheckInFacts) -> CheckInResult | None:
    """校验上报程序与版本启用且未删除，计划未删除。"""
    if facts.program_code == constants.MISSING_VALUE:
        return None
    if facts.program is None:
        return _reject(f"programcode 未注册：{facts.program_code}")
    if int(facts.program.get("deleted") or 0) != 0 or not int(facts.program.get("enabled") or 0):
        return _reject(f"programcode 未启用：{facts.program_code}")
    if facts.program_version is None:
        return _reject(
            f"programversion 未注册或不属于该程序："
            f"{facts.program_code} {facts.program_version_name}"
        )
    if (
        int(facts.program_version.get("deleted") or 0) != 0
        or not int(facts.program_version.get("enabled") or 0)
    ):
        return _reject(
            f"programversion 未启用：{facts.program_code} {facts.program_version_name}"
        )
    if facts.program_plan_name != constants.MISSING_VALUE:
        if facts.program_plan is None:
            return _reject(
                f"programplanname 未注册或不属于该版本："
                f"{facts.program_code} {facts.program_version_name} {facts.program_plan_name}"
            )
        if int(facts.program_plan.get("deleted") or 0) != 0:
            return _reject(
                f"programplanname 已删除："
                f"{facts.program_code} {facts.program_version_name} {facts.program_plan_name}"
            )
    return None


def _check_program_binding_match(facts: _CheckInFacts, mes_conn: Conn) -> CheckInResult | None:
    """校验上报程序标识与当前组件程序绑定一致。"""
    binding = process_resource_repo.find_component_program_binding(
        mes_conn,
        process_code=facts.context.processcode,
        step_no=facts.context.stepon,
        device_model=facts.device_model,
        component_code=facts.context.componentcode,
    )
    if binding is None:
        return _reject(
            f"未找到组件 {facts.context.componentcode} 在工艺 {facts.context.processcode} "
            f"工序 {facts.context.stepon} 设备型号 {facts.device_model} 下的组件程序绑定"
        )
    program_id = int(facts.program["id"]) if facts.program is not None else None
    program_version_id = (
        int(facts.program_version["id"]) if facts.program_version is not None else None
    )
    program_plan_id = (
        int(facts.program_plan["id"])
        if facts.program_plan is not None
        and facts.program_plan_name != constants.MISSING_VALUE
        else None
    )
    if (
        program_id != int(binding.get("program_id") or 0)
        or program_version_id != int(binding.get("program_version_id") or 0)
        or program_plan_id != int(binding.get("program_plan_id") or 0)
    ):
        return _reject("进站程序/版本/计划与当前工序组件程序绑定不匹配")
    return None


def execute(request: CheckInRequest, *, conn: Conn | None = None) -> CheckInResult:
    """执行只读进站资格校验。"""
    if conn is not None:
        return _execute(conn, conn, request)
    with with_read_conn() as own:
        return _execute(own, own, request)


def _execute(flow_conn: Conn, mes_conn: Conn, request: CheckInRequest) -> CheckInResult:
    """在只读连接中按固定顺序执行格式校验与已启用业务校验。"""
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
    facts = _build_facts(mes_conn, request, context, station_no, fixture_unit_no)

    ordered_checks = (
        ("checkin.product_route", lambda: _check_product_route(facts)),
        ("checkin.device_station", lambda: _check_device_station(facts)),
        ("checkin.fixture", lambda: _check_fixture(facts)),
        ("checkin.tray", lambda: _check_tray(facts)),
        (
            "checkin.interlock",
            lambda: _check_interlock_module(
                flow_conn, mes_conn, request, context.componentcode
            ),
        ),
        (
            "checkin.fixture_usage_limit",
            lambda: _check_fixture_usage_limit(mes_conn, request, fixture_unit_no),
        ),
        ("checkin.program.registered", lambda: _check_program_registered(facts)),
        ("checkin.program.enabled", lambda: _check_program_enabled(facts)),
        (
            "checkin.program.binding_match",
            lambda: _check_program_binding_match(facts, mes_conn),
        ),
    )
    for module_key, check in ordered_checks:
        if not modules[module_key].effective:
            continue
        error = check()
        if error is not None:
            return error

    return CheckInResult(
        True,
        "200",
        "产品允许进站",
        processcode=context.processcode,
        stepon=context.stepon,
    )
