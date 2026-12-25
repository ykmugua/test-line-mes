"""治具码查询设备接口响应模型。"""

from __future__ import annotations

from pydantic import BaseModel


class FixtureTestunitStateOut(BaseModel):
    """单个治具测试单元的当前状态。"""

    fixture_unit_no: int
    enabled: bool
    usage_count: int
    max_usage_count: int | None
    usage_limit_reached: bool


class FixtureLookupData(BaseModel):
    """治具识别编号命中后的完整治具信息。"""

    fixture_code: str
    fixture_name: str
    fixture_number: str
    fixture_model: str | None
    unit_count: int
    enabled: bool
    remark: str
    testunit_states: list[FixtureTestunitStateOut]


class FixtureLookupOut(BaseModel):
    """设备端统一业务信封。"""

    success: bool
    code: str
    message: str
    data: FixtureLookupData | None = None
