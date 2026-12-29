"""UI 会话鉴权辅助：服务端 Bearer token 校验与管理员权限判断。"""

from __future__ import annotations

from fastapi import Header, HTTPException

from .. import constants
from ..repositories import user_repo


def _bearer_token(authorization: str | None) -> str:
    text = str(authorization or "").strip()
    if not text:
        return ""
    parts = text.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return ""
    return parts[1].strip()


def current_session_user(authorization: str | None = Header(default=None)) -> dict:
    """解析 Authorization: Bearer <token>，无效会话返回 401。"""

    token = _bearer_token(authorization)
    user = user_repo.get_user_for_session(token) if token else None
    if user is None:
        raise HTTPException(status_code=401, detail="需要有效的管理员登录会话")
    return user


def require_admin_session(authorization: str | None = Header(default=None)) -> dict:
    """要求服务端会话有效且账号角色为 admin。"""

    user = current_session_user(authorization)
    if str(user.get("role") or "") != constants.ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="仅管理员可修改功能模块配置")
    return user


def bearer_token_from_header(authorization: str | None) -> str:
    """供注销接口提取 token。"""

    return _bearer_token(authorization)
