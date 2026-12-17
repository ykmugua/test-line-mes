"""启动脚本服务配置测试。"""

from __future__ import annotations

import json
from ipaddress import IPv4Address
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_service_config_defines_valid_shared_listener():
    payload = json.loads((ROOT / "scripts" / "service.json").read_text(encoding="utf-8"))

    assert set(payload) == {"bindAddress", "port"}
    IPv4Address(payload["bindAddress"])
    assert isinstance(payload["port"], int)
    assert 1 <= payload["port"] <= 65535
