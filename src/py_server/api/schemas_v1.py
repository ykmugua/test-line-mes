"""MES 测试结果上传接口 V1.4 的请求/响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from .. import constants


class TestDetailIn(BaseModel):
    """单条测试明细；所有字段均为字符串，服务端不解析。"""

    model_config = ConfigDict(populate_by_name=True)

    TestItem: str = Field(alias="TestItem")
    TestStep: str = Field(alias="TestStep")
    StandardValue: str = Field(alias="StandardValue")
    UpperValue: str = Field(alias="UpperValue")
    LowerValue: str = Field(alias="LowerValue")
    MeasureValue: str = Field(alias="MeasureValue")
    MeasureUnit: str = Field(default=constants.MISSING_VALUE, alias="MeasureUnit")
    TestResult: StrictInt = Field(alias="TestResult")
    TestBeginTime: str = Field(alias="TestBeginTime")
    TestEndTime: str = Field(alias="TestEndTime")


class TestResultUploadIn(BaseModel):
    """整单上报：devicecode/componentcode/barcode/..."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    barcode: str = Field(min_length=1)
    componentcode: str = Field(min_length=1)
    devicecode: str = Field(min_length=1)
    stationunit: str = Field(min_length=1)
    fixturecode: str = Field(min_length=1)
    fixtureunit: str = Field(min_length=1)
    programcode: str = Field(min_length=1)
    programversion: str = Field(min_length=1)
    programplanname: str = Field(min_length=1)
    testexecutetime: str = Field(min_length=1)
    testlongtime: str = Field(min_length=1)
    result: StrictInt
    details: list[TestDetailIn] = Field(min_length=1)
    isfinalreport: StrictInt


class ApiEnvelope(BaseModel):
    """统一响应信封。"""

    success: bool
    message: str
    code: str
    data: None = None
