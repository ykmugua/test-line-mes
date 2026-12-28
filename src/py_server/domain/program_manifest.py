"""程序内容清单与 manifestHash 计算（仅标准库，可被服务端与设备端复用）。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

PROGRAM_MANIFEST_FILENAME = "manifest-sha256.json"
_READ_CHUNK_SIZE = 1024 * 1024


def _is_link(path: Path) -> bool:
    """判断路径是否为符号链接或 Windows 重解析点。"""
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction and is_junction())


def _file_sha256(path: Path) -> str:
    """按块计算文件 SHA-256，输出大写十六进制。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_READ_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest().upper()


def calculate_manifest(root: str | os.PathLike[str]) -> dict[str, Any]:
    """递归扫描程序目录并计算清单与 manifestHash。

    - 忽略程序根目录下的 `manifest-sha256.json`（如果存在）；
    - 路径统一使用 `/`，按 Python 默认 `sorted()`（区分大小写、按码点）排序；
    - 每个文件摘要为大写 SHA-256；
    - 拼接串为 `path:sha256` 以 `\\n` 连接且无末尾换行；
    - 返回 `{fileCount, manifestHash, files:[{path, sha256}]}`。
    """
    root_path = Path(root).resolve()
    if not root_path.is_dir():
        raise NotADirectoryError(f"程序目录不存在：{root_path}")

    entries: list[dict[str, str]] = []
    for current, dirnames, filenames in os.walk(root_path, topdown=True, followlinks=False):
        current_path = Path(current)
        for dirname in list(dirnames):
            candidate = current_path / dirname
            if _is_link(candidate):
                relative = candidate.relative_to(root_path).as_posix()
                raise ValueError(f"程序目录不支持符号链接：{relative}")
        for filename in filenames:
            path = current_path / filename
            relative = path.relative_to(root_path).as_posix()
            if _is_link(path):
                raise ValueError(f"程序目录不支持符号链接：{relative}")
            if relative == PROGRAM_MANIFEST_FILENAME:
                continue
            entries.append({"path": relative, "sha256": _file_sha256(path)})

    entries.sort(key=lambda item: item["path"])
    concat = "\n".join(f"{item['path']}:{item['sha256']}" for item in entries)
    manifest_hash = hashlib.sha256(concat.encode("utf-8")).hexdigest().upper()
    return {
        "fileCount": len(entries),
        "manifestHash": manifest_hash,
        "files": entries,
    }