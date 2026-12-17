"""看板 WebSocket：设备状态推送、统计指标刷新与失效通知。"""

from __future__ import annotations

import asyncio
import logging
import queue
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from ... import db
from ...services import dashboard as dashboard_services

logger = logging.getLogger(__name__)


class DashboardEventHub:
    """管理看板 WebSocket 连接和线程安全的失效事件。"""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self._pending: queue.Queue[dict[str, Any]] = queue.Queue()

    @property
    def has_clients(self) -> bool:
        """当前是否存在已连接的看板客户端。"""
        return bool(self._clients)

    def notify(self, topic: str) -> None:
        """从同步路由或线程通知看板数据已变化。"""
        self._pending.put({
            "type": "dashboard.invalidate",
            "topics": [topic],
            "at": db.utc_now_iso(),
        })

    async def connect(self, websocket: WebSocket) -> bool:
        """接受连接并立即发送首屏快照；连接已断开时返回 False。"""
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)
        try:
            snapshot = await asyncio.to_thread(dashboard_services.dashboard_live_snapshot)
            await websocket.send_json({"type": "dashboard.live", "data": snapshot})
            return True
        except (WebSocketDisconnect, RuntimeError):
            await self.disconnect(websocket)
            return False
        except Exception:
            logger.exception("dashboard websocket initial snapshot failed")
            await self.disconnect(websocket)
            return False

    async def disconnect(self, websocket: WebSocket) -> None:
        """移除断开或发送失败的客户端。"""
        async with self._lock:
            self._clients.discard(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        """向所有看板客户端广播一条消息。"""
        async with self._lock:
            clients = list(self._clients)
        dead: list[WebSocket] = []
        for websocket in clients:
            try:
                await websocket.send_json(payload)
            except Exception:
                dead.append(websocket)
        if dead:
            async with self._lock:
                for websocket in dead:
                    self._clients.discard(websocket)

    async def broadcast_devices(self) -> None:
        """推送轻量设备状态和载具条码卡片。"""
        if not self.has_clients:
            return
        data = await asyncio.to_thread(dashboard_services.dashboard_device_snapshot)
        await self.broadcast({"type": "dashboard.devices", "data": data})

    async def broadcast_metrics(self) -> None:
        """推送今日卡片指标和工序汇总。"""
        if not self.has_clients:
            return
        data = await asyncio.to_thread(dashboard_services.dashboard_metrics_snapshot)
        await self.broadcast({"type": "dashboard.metrics", "data": data})

    async def drain_events(self) -> None:
        """把同步通知队列转成 WebSocket 失效事件并刷新对应数据。"""
        topics: set[str] = set()
        while True:
            try:
                event = self._pending.get_nowait()
            except queue.Empty:
                break
            topics.update(str(topic) for topic in event.get("topics") or [])
        if not topics:
            return
        await self.broadcast({
            "type": "dashboard.invalidate",
            "topics": sorted(topics),
            "at": db.utc_now_iso(),
        })
        if "devices" in topics:
            await self.broadcast_devices()
        if "statistics" in topics or "metrics" in topics:
            await self.broadcast_metrics()


dashboard_events = DashboardEventHub()


async def dashboard_websocket(websocket: WebSocket) -> None:
    """看板 WebSocket 入口。"""
    if not await dashboard_events.connect(websocket):
        return
    try:
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                await websocket.send_json({"type": "pong", "at": db.utc_now_iso()})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await dashboard_events.disconnect(websocket)


async def run_dashboard_broadcaster() -> None:
    """周期推送设备状态，并每 5 秒刷新一次卡片和工序指标。"""
    tick = 0
    while True:
        try:
            await dashboard_events.drain_events()
            if dashboard_events.has_clients:
                await dashboard_events.broadcast_devices()
                if tick % 5 == 0:
                    await dashboard_events.broadcast_metrics()
            tick += 1
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("dashboard broadcaster tick failed")
        await asyncio.sleep(1)
