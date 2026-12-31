"""Pydantic 请求/响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class ProgramStatusIn(BaseModel):
    """ProgramStatusIn 类。"""
    device_id: str = Field(min_length=1)
    product: str | None = None
    program_version: str | None = Field(
        default=None,
        validation_alias=AliasChoices("program_version", "version", "reported_version"),
    )
    sha256: str | None = Field(
        default=None,
        validation_alias=AliasChoices("sha256", "program_sha256", "reported_sha256"),
    )
    manifest_hash: str | None = Field(
        default=None,
        validation_alias=AliasChoices("manifest_hash", "manifestHash", "reported_manifest_hash"),
    )
    sha256_ok: bool | None = Field(
        default=None,
        validation_alias=AliasChoices("sha256_ok", "checksum_ok", "verified"),
    )
    reported_at: datetime | None = Field(
        default=None,
        validation_alias=AliasChoices("reported_at", "timestamp", "loaded_at"),
    )


class ProgramVersionPatch(BaseModel):
    """程序版本说明或启用状态更新。"""
    version_description: str | None = None
    enabled: bool | None = None


class ProgramPlanIn(BaseModel):
    """新增程序计划请求。"""
    program_plan_name: str = Field(min_length=1)


class ProgramPlanPatch(BaseModel):
    """修改程序计划名称请求。"""
    program_plan_name: str = Field(min_length=1)


class DeviceHeartbeatIn(BaseModel):
    """设备工位心跳上报。"""
    device_id: str = Field(min_length=1)
    stationunit: int | None = Field(default=None, ge=0)


class DeviceTestStartIn(BaseModel):
    """单个治具测试单元的测试开始上报。"""
    device_id: str = Field(min_length=1)
    stationunit: int = Field(ge=0)
    fixtureunit: int = Field(ge=0)
    barcode: str = Field(min_length=1)


class DeviceTestEndIn(BaseModel):
    """单个治具测试单元的测试结束上报。result: 1=通过、0=失败、-1=取消。"""
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1)
    stationunit: int = Field(ge=0)
    fixtureunit: int = Field(ge=0)
    barcode: str = Field(min_length=1)
    result: Literal[-1, 0, 1]


class VariableWriteIn(BaseModel):
    """VariableWriteIn 类。"""
    value: Any = None
    device_id: str = Field(
        min_length=1,
        validation_alias=AliasChoices("device_id", "device", "writer"),
    )


class BindingsIn(BaseModel):
    """BindingsIn 类。"""
    rows: list[dict] = Field(default_factory=list)


class UpstreamRulesIn(BaseModel):
    """UpstreamRulesIn 类。"""
    rows: list[dict] = Field(default_factory=list)


class VariableCreateIn(BaseModel):
    """VariableCreateIn 类。"""
    name: str = Field(min_length=1)
    type: str = Field(min_length=1)
    value: Any = None


class UnlockIn(BaseModel):
    """UnlockIn 类。"""
    workpiece: str = Field(min_length=1)
    operator: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    target_step: str | None = None
    note: str | None = None
    confirmed: bool = False

class UnlockBatchIn(BaseModel):
    """工位操作台批量解锁请求。"""
    workpieces: list[str] = Field(default_factory=list)
    operator: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    target_step: str | None = None
    note: str | None = None
    confirmed: bool = False


class WorkpieceReleaseBatchIn(BaseModel):
    """批量工件解绑（释放载具仓位）请求。"""
    barcodes: list[str] = Field(default_factory=list)
    operator: str = Field(min_length=1)
    confirmed: bool = False


class WorkpieceDownlineBatchIn(BaseModel):
    """批量无载具工件下线请求。"""
    barcodes: list[str] = Field(default_factory=list)
    operator: str = Field(min_length=1)
    confirmed: bool = False


class TrayUnbindBatchIn(BaseModel):
    """批量载具解绑请求。"""
    traycodes: list[str] = Field(default_factory=list)
    operator: str = Field(min_length=1)
    confirmed: bool = False

class MasterDataIn(BaseModel):
    """MasterDataIn 类。"""
    rows: list[dict] = Field(default_factory=list)


class MasterEnabledPatch(BaseModel):
    """主数据单条启用状态更新。"""
    record_id: str = Field(min_length=1)
    enabled: bool


class WorkbenchInboundIn(BaseModel):
    """WorkbenchInboundIn 类。"""
    product: str = Field(min_length=1)
    process_code: str | None = None
    step_no: str = Field(min_length=1)
    traycode: str = ""
    barcodes: list[str] = Field(default_factory=list)
    tray_slots: list[str] = Field(default_factory=list)
    operator: str = Field(min_length=1)


class WorkbenchTrayUnbindIn(BaseModel):
    """WorkbenchTrayUnbindIn 类。"""
    traycode: str = Field(min_length=1)
    operator: str = Field(min_length=1)
    confirmed: bool = False


class VariableRenameIn(BaseModel):
    """VariableRenameIn 类。"""
    name: str = Field(min_length=1)


class VariableUpdateIn(BaseModel):
    """VariableUpdateIn 类。"""
    type: str | None = None
    value: Any = None


class LoginIn(BaseModel):
    """UI 登录请求。"""
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class UserCreateIn(BaseModel):
    """创建账号请求。"""
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)
    role: str = Field(min_length=1)
    display_name: str = ""


class UserRoleIn(BaseModel):
    """设置账号角色请求。"""
    role: str = Field(min_length=1)


class UserPasswordIn(BaseModel):
    """重置密码请求。"""
    password: str = Field(min_length=1)


class StationEnabledIn(BaseModel):
    """工位启用/禁用切换。"""
    enabled: bool


class FixtureTestUnitEnabledIn(BaseModel):
    """治具测试单元启用/禁用切换。"""
    enabled: bool


class FixtureTestUnitUsageLimitIn(BaseModel):
    """治具测试单元使用次数上限；None 表示不限次数。"""
    max_usage_count: int | None = Field(default=None, ge=1)


class DashboardFailureMultidimIn(BaseModel):
    """统计页不良多维分析请求。"""
    model_config = ConfigDict(extra="forbid")

    start: str | None = None
    end: str | None = None
    process_code: str | None = None
    component_code: str | None = None
    step_no: str | None = None
    device_code: str | None = None
    unit: str = "device"
    station_no: int | None = None
    dimensions: list[str] = Field(default_factory=list)
    values: dict[str, list[str]] = Field(default_factory=dict)


class DashboardSettingsIn(BaseModel):
    """看板阈值配置。"""
    heartbeat_timeout_seconds: int = Field(ge=1)
    idle_threshold_seconds: int = Field(ge=1)
