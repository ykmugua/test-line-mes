"""功能模块配置接口请求模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class FeatureModuleSettingIn(BaseModel):
    """写入一条作用域覆盖；enabled=null 表示清除该作用域覆盖。"""

    scope_type: Literal["global", "process", "step"]
    scope_id: str = ""
    enabled: bool | None = Field(...)
