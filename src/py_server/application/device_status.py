"""工位状态计算：启用状态 + 心跳超时。"""

from __future__ import annotations

import time
from typing import Any

from .. import constants


def resolve_station_status(
    *,
    enabled: bool,
    last_seen_at: int | None,
    heartbeat_timeout: int = constants.DEVICE_HEARTBEAT_TIMEOUT_SECONDS,
    now_ts: int | None = None,
) -> dict[str, Any]:
    """按优先级计算工位状态：禁用 > 离线 > 在线。"""
    now = int(now_ts if now_ts is not None else time.time())
    if not enabled:
        return {"status": constants.STATION_STATUS_DISABLED, "enabled": False, "online": False}
    if last_seen_at is None or now - int(last_seen_at) > int(heartbeat_timeout):
        return {"status": constants.STATION_STATUS_OFFLINE, "enabled": True, "online": False}
    return {"status": constants.STATION_STATUS_ONLINE, "enabled": True, "online": True}
