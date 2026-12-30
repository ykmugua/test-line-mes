"""功能模块目录与作用域解析（纯领域规则，不依赖框架或数据库）。

- 能力模块（capability）只有全局作用域；
- 校验模块（validation）与动作模块（action）支持 global/process/step；
- 优先级：工序覆盖 > 工艺覆盖 > 全局覆盖 > 代码默认值；
- 任一依赖模块生效值为关闭时，当前模块强制关闭。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Mapping


class FeatureModuleCategory(str, Enum):
    """功能模块分类。"""

    CAPABILITY = "capability"
    VALIDATION = "validation"
    ACTION = "action"


CATEGORY_LABELS = {
    FeatureModuleCategory.CAPABILITY.value: "能力模块",
    FeatureModuleCategory.VALIDATION.value: "校验模块",
    FeatureModuleCategory.ACTION.value: "动作模块",
}

SCOPE_LABELS = {
    "global": "全局",
    "process": "工艺",
    "step": "工序",
}


@dataclass(frozen=True)
class FeatureModuleDefinition:
    """代码注册表中的模块定义。"""

    key: str
    name: str
    category: FeatureModuleCategory
    default_enabled: bool
    supported_scopes: tuple[str, ...]
    dependencies: tuple[str, ...]
    description: str


@dataclass(frozen=True)
class ModuleResolution:
    """一个模块在指定上下文中的解析结果。"""

    key: str
    base_value: bool
    base_source: str
    effective: bool
    effective_source: str
    blocked_by: tuple[str, ...]


# 注册顺序即页面展示顺序。首批只注册已经实现真实行为的模块，
# 其他能力（如 station_monitor / workbench / open_variables）只在设计文档中列为路线图。
_MODULE_DEFINITIONS: tuple[FeatureModuleDefinition, ...] = (
    FeatureModuleDefinition(
        key="test_report",
        name="测试报告",
        category=FeatureModuleCategory.CAPABILITY,
        default_enabled=True,
        supported_scopes=("global",),
        dependencies=(),
        description="控制测试报告上传与落库、报告查询、测试履历、看板统计以及报告 CSV 导出。",
    ),
    FeatureModuleDefinition(
        key="flow",
        name="工件流转",
        category=FeatureModuleCategory.CAPABILITY,
        default_enabled=True,
        supported_scopes=("global",),
        dependencies=(),
        description="启用工件流转核心账本、流转查询与工位流转操作。",
    ),
    FeatureModuleDefinition(
        key="program_manage",
        name="程序管理",
        category=FeatureModuleCategory.CAPABILITY,
        default_enabled=True,
        supported_scopes=("global",),
        dependencies=(),
        description="允许维护程序主数据、版本与程序计划；关闭后程序管理写接口不可用。",
    ),
    FeatureModuleDefinition(
        key="program_download",
        name="程序下载",
        category=FeatureModuleCategory.CAPABILITY,
        default_enabled=True,
        supported_scopes=("global",),
        dependencies=("program_manage",),
        description="允许设备查询程序并下载程序压缩包；关闭后设备端程序获取接口返回业务失败。",
    ),
    FeatureModuleDefinition(
        key="checkin.product_route",
        name="产品与工艺路线校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("flow",),
        description="进站时校验产品、可用工艺、当前工序、工艺路线与工序资源配置。",
    ),
    FeatureModuleDefinition(
        key="checkin.device_station",
        name="设备与工位校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("flow",),
        description="进站时校验设备注册、启用、设备型号、工位范围与状态及工位治具分配。",
    ),
    FeatureModuleDefinition(
        key="checkin.fixture",
        name="治具与治具测试单元校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("flow",),
        description="进站时校验治具要求、注册、型号、启用状态及治具测试单元范围和启用状态。",
    ),
    FeatureModuleDefinition(
        key="checkin.tray",
        name="载具校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("flow",),
        description="进站时校验载具注册、型号及与在制工件绑定载具的一致性。",
    ),
    FeatureModuleDefinition(
        key="checkin.interlock",
        name="联锁校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("flow",),
        description="进站时校验工件锁定、FAIL 与前道设备放行条件。",
    ),
    FeatureModuleDefinition(
        key="checkin.fixture_usage_limit",
        name="治具测试单元使用上限校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("fixture_usage.track",),
        description="进站时校验收到的治具测试单元是否已达到使用次数上限。",
    ),
    FeatureModuleDefinition(
        key="checkin.program.registered",
        name="进站程序注册校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("program_manage",),
        description="进站时校验上报程序、版本、计划存在且从属关系一致。",
    ),
    FeatureModuleDefinition(
        key="checkin.program.enabled",
        name="进站程序启用校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=False,
        supported_scopes=("global", "process", "step"),
        dependencies=("program_manage",),
        description="严格校验进站上报的程序与版本处于启用状态，计划未删除。",
    ),
    FeatureModuleDefinition(
        key="checkin.program.binding_match",
        name="进站程序绑定匹配校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=False,
        supported_scopes=("global", "process", "step"),
        dependencies=("program_manage", "flow"),
        description="严格校验进站上报的程序/版本/计划匹配当前工序设备型号与组件的程序绑定。",
    ),
    FeatureModuleDefinition(
        key="program.report.registered",
        name="报告程序注册校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("program_manage",),
        description="上传报告时校验程序、版本、计划存在且从属关系一致。",
    ),
    FeatureModuleDefinition(
        key="program.report.enabled",
        name="报告程序启用校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=False,
        supported_scopes=("global", "process", "step"),
        dependencies=("program_manage",),
        description="严格校验上传报告引用的程序与版本处于启用状态，计划未删除。",
    ),
    FeatureModuleDefinition(
        key="program.report.binding_match",
        name="报告程序绑定匹配校验",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=False,
        supported_scopes=("global", "process", "step"),
        dependencies=("program_manage", "flow"),
        description="严格校验上传报告的程序/版本/计划匹配当前工序设备型号下的组件程序绑定。",
    ),
    FeatureModuleDefinition(
        key="fixture_usage.track",
        name="治具测试单元使用次数计量",
        category=FeatureModuleCategory.ACTION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("test_report",),
        description="测试报告事实落库后，为对应治具测试单元累计一次使用次数；独立于工件流转。",
    ),
    FeatureModuleDefinition(
        key="program.download.resolve_by_binding",
        name="程序下载按绑定解析",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=False,
        supported_scopes=("global", "process", "step"),
        dependencies=("program_download",),
        description="按显式程序标识、组件程序绑定、条码当前流程、唯一绑定顺序解析设备要下载的程序。",
    ),
    FeatureModuleDefinition(
        key="program.download.enabled_only",
        name="程序下载仅启用版本",
        category=FeatureModuleCategory.VALIDATION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("program_download",),
        description="程序查询仅返回未删除且启用的程序与版本；关闭后允许查询到停用版本。",
    ),
    FeatureModuleDefinition(
        key="upload.fail_lock",
        name="失败结果锁定工件",
        category=FeatureModuleCategory.ACTION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("test_report", "flow"),
        description="整单测试结果为 FAIL 时设置工件锁定标记；关闭后仍写入 FAIL 状态。",
    ),
    FeatureModuleDefinition(
        key="upload.fail_offline",
        name="失败结果标记流转离线",
        category=FeatureModuleCategory.ACTION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("test_report", "flow"),
        description="整单测试结果为 FAIL 时将流转快照标记为 OFFLINE，保留在制位置和载具。",
    ),
    FeatureModuleDefinition(
        key="upload.pass_advance_step",
        name="PASS 结果推进工序",
        category=FeatureModuleCategory.ACTION,
        default_enabled=True,
        supported_scopes=("global", "process", "step"),
        dependencies=("test_report", "flow"),
        description="最终报告 PASS 时按工艺路线推进工序，末道工序完成时标记 COMPLETED。",
    ),
)

_MODULE_BY_KEY = {item.key: item for item in _MODULE_DEFINITIONS}


def catalog() -> tuple[FeatureModuleDefinition, ...]:
    """返回代码注册表中的全部首批模块定义。"""

    return _MODULE_DEFINITIONS


def get_definition(key: str) -> FeatureModuleDefinition | None:
    """按 key 获取模块定义。"""

    return _MODULE_BY_KEY.get(str(key))


def validate_dependencies() -> None:
    """启动/测试时校验注册表依赖均存在且无环。"""

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(key: str) -> None:
        if key in visited:
            return
        if key in visiting:
            raise ValueError(f"功能模块依赖存在环：{key}")
        definition = _MODULE_BY_KEY.get(key)
        if definition is None:
            raise ValueError(f"未知功能模块：{key}")
        visiting.add(key)
        for dependency in definition.dependencies:
            if dependency not in _MODULE_BY_KEY:
                raise ValueError(f"功能模块 {key} 依赖未知模块 {dependency}")
            visit(dependency)
        visiting.remove(key)
        visited.add(key)

    for definition in _MODULE_DEFINITIONS:
        visit(definition.key)


def _normalize_overrides(
    overrides: Mapping[tuple[str, str, str], bool] | Iterable[Mapping[str, object]],
) -> dict[tuple[str, str, str], bool]:
    if isinstance(overrides, Mapping):
        return {tuple(key): bool(value) for key, value in overrides.items()}
    normalized: dict[tuple[str, str, str], bool] = {}
    for row in overrides:
        key = (
            str(row.get("module_key") or ""),
            str(row.get("scope_type") or ""),
            str(row.get("scope_id") or ""),
        )
        if key[0]:
            normalized[key] = bool(row.get("enabled"))
    return normalized


def resolve_modules(
    overrides: Mapping[tuple[str, str, str], bool] | Iterable[Mapping[str, object]] = (),
    *,
    process_code: str = "",
    step_no: str = "",
) -> dict[str, ModuleResolution]:
    """按作用域优先级与依赖关系解析全部模块。"""

    override_map = _normalize_overrides(overrides)
    process_code = str(process_code or "").strip()
    step_no = str(step_no or "").strip()

    base: dict[str, tuple[bool, str]] = {}
    for definition in _MODULE_DEFINITIONS:
        scopes = set(definition.supported_scopes)
        value: bool | None = None
        source = "default"
        candidates: list[tuple[str, str]] = []
        if step_no and "step" in scopes:
            candidates.append(("step", step_no))
        if process_code and "process" in scopes:
            candidates.append(("process", process_code))
        if "global" in scopes:
            candidates.append(("global", ""))
        for scope_type, scope_id in candidates:
            key = (definition.key, scope_type, scope_id)
            if key in override_map:
                value = override_map[key]
                source = scope_type
                break
        if value is None:
            value = definition.default_enabled
        base[definition.key] = (bool(value), source)

    resolved_cache: dict[str, ModuleResolution] = {}

    def resolve_one(key: str, stack: tuple[str, ...] = ()) -> ModuleResolution:
        cached = resolved_cache.get(key)
        if cached is not None:
            return cached
        if key in stack:
            raise ValueError(f"功能模块依赖存在环：{' -> '.join(stack + (key,))}")
        definition = _MODULE_BY_KEY[key]
        base_value, base_source = base[key]
        blocked_by = tuple(
            dependency
            for dependency in definition.dependencies
            if not resolve_one(dependency, stack + (key,)).effective
        )
        effective = bool(base_value and not blocked_by)
        result = ModuleResolution(
            key=key,
            base_value=base_value,
            base_source=base_source,
            effective=effective,
            effective_source="dependency" if blocked_by else base_source,
            blocked_by=blocked_by,
        )
        resolved_cache[key] = result
        return result

    for definition in _MODULE_DEFINITIONS:
        resolve_one(definition.key)
    return {definition.key: resolved_cache[definition.key] for definition in _MODULE_DEFINITIONS}


validate_dependencies()
