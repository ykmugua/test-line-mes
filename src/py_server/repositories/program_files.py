"""程序压缩包校验、清单计算与存储（非 SQL 仓库能力）。"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

import py7zr

from .. import config, constants
from ..domain.program_manifest import calculate_manifest

MAX_EXTRACTED_TOTAL_BYTES = 500 * 1024 * 1024
MAX_EXTRACTED_FILE_BYTES = 200 * 1024 * 1024
MAX_EXTRACTED_FILES = 2000
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")


class ProgramFileError(ValueError):
    """程序压缩包或程序文件存储校验失败。"""


def _is_link(path: Path) -> bool:
    """判断路径是否为符号链接或 Windows 重解析点。"""
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction and is_junction())


def _validated_member_path(filename: str, *, is_directory: bool) -> str:
    """校验 7z 成员名，返回统一 `/` 的相对路径。"""
    raw = str(filename or "")
    if "\x00" in raw:
        raise ProgramFileError("程序压缩包包含非法文件名")
    normalized = raw.replace("\\", "/")
    if normalized.startswith("/") or _DRIVE_PREFIX_RE.match(normalized):
        raise ProgramFileError(f"程序压缩包包含绝对路径或盘符路径：{raw}")
    trimmed = normalized.rstrip("/") if is_directory else normalized
    if not trimmed:
        raise ProgramFileError(f"程序压缩包包含无效路径：{raw}")
    parts = trimmed.split("/")
    if any(part in ("", ".", "..") for part in parts) or any(":" in part for part in parts):
        raise ProgramFileError(f"程序压缩包包含危险路径：{raw}")
    return "/".join(parts)


def _validate_archive_members(members: list[Any]) -> None:
    """在解压前校验成员路径、类型和解压后大小限制。"""
    file_count = 0
    total_bytes = 0
    for member in members:
        filename = str(getattr(member, "filename", "") or "")
        is_directory = bool(getattr(member, "is_directory", False))
        is_symlink = bool(getattr(member, "is_symlink", False))
        is_file = bool(getattr(member, "is_file", False))
        _validated_member_path(filename, is_directory=is_directory)
        if is_symlink:
            raise ProgramFileError(f"程序压缩包包含符号链接：{filename}")
        if is_directory:
            continue
        if not is_file:
            raise ProgramFileError(f"程序压缩包包含不支持的成员类型：{filename}")
        size = int(getattr(member, "uncompressed", 0) or 0)
        if size < 0:
            raise ProgramFileError(f"程序文件大小无效：{filename}")
        file_count += 1
        if file_count > MAX_EXTRACTED_FILES:
            raise ProgramFileError(f"程序压缩包文件数不能超过 {MAX_EXTRACTED_FILES} 个")
        if size > MAX_EXTRACTED_FILE_BYTES:
            raise ProgramFileError(f"单个程序文件不能超过 200MB：{filename}")
        total_bytes += size
        if total_bytes > MAX_EXTRACTED_TOTAL_BYTES:
            raise ProgramFileError("程序压缩包解压后总大小不能超过 500MB")


def _validate_extracted_tree(root: Path) -> None:
    """对实际解压结果复查链接、路径越界和大小限制。"""
    resolved_root = root.resolve()
    file_count = 0
    total_bytes = 0
    for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        for dirname in list(dirnames):
            candidate = current_path / dirname
            if _is_link(candidate):
                raise ProgramFileError("程序压缩包解压结果包含符号链接或重解析点")
        for filename in filenames:
            path = current_path / filename
            if _is_link(path):
                raise ProgramFileError("程序压缩包解压结果包含符号链接或重解析点")
            try:
                path.resolve(strict=True).relative_to(resolved_root)
            except (OSError, ValueError) as exc:
                raise ProgramFileError("程序压缩包解压路径越界") from exc
            file_count += 1
            if file_count > MAX_EXTRACTED_FILES:
                raise ProgramFileError(f"程序压缩包文件数不能超过 {MAX_EXTRACTED_FILES} 个")
            try:
                size = path.stat().st_size
            except OSError as exc:
                raise ProgramFileError(f"无法读取解压后的程序文件：{filename}") from exc
            if size > MAX_EXTRACTED_FILE_BYTES:
                raise ProgramFileError(f"单个程序文件不能超过 200MB：{filename}")
            total_bytes += size
            if total_bytes > MAX_EXTRACTED_TOTAL_BYTES:
                raise ProgramFileError("程序压缩包解压后总大小不能超过 500MB")


def calculate_archive_manifest(content: bytes) -> dict[str, Any]:
    """在临时目录解压 .7z、校验安全与限制后计算清单，临时目录始终清理。"""
    if not content:
        raise ProgramFileError("程序压缩包不能为空")
    with tempfile.TemporaryDirectory(prefix="mes-program-") as temp_dir:
        work_dir = Path(temp_dir)
        archive_path = work_dir / f"upload{constants.PROGRAM_ARCHIVE_SUFFIX}"
        archive_path.write_bytes(content)
        extract_root = work_dir / "extracted"
        extract_root.mkdir()
        try:
            with py7zr.SevenZipFile(
                archive_path,
                mode="r",
                max_extract_size=MAX_EXTRACTED_TOTAL_BYTES,
            ) as archive:
                _validate_archive_members(archive.list())
                archive.extractall(path=extract_root, enable_symlink=False)
        except ProgramFileError:
            raise
        except py7zr.exceptions.DecompressionBombError as exc:
            raise ProgramFileError("程序压缩包解压后总大小不能超过 500MB") from exc
        except py7zr.exceptions.PasswordRequired as exc:
            raise ProgramFileError("不支持加密的 .7z 压缩包") from exc
        except py7zr.exceptions.Bad7zFile as exc:
            raise ProgramFileError("不是有效的 .7z 压缩包") from exc
        except Exception as exc:
            raise ProgramFileError(f"无法解压 .7z 压缩包：{exc}") from exc
        _validate_extracted_tree(extract_root)
        try:
            return calculate_manifest(extract_root)
        except Exception as exc:
            raise ProgramFileError(f"计算程序清单失败：{exc}") from exc


def _stored_program_name(program_code: str, program_name: str, program_version: str) -> str:
    """生成保存到 data/programs 的 .7z 文件名。"""
    prefix = re.sub(
        r"[^A-Za-z0-9._-]+",
        "_",
        f"{program_code}_{program_name}_{program_version}",
    )
    return f"{prefix or 'program'}{constants.PROGRAM_ARCHIVE_SUFFIX}"


def save_program_file(
    *,
    program_code: str,
    program_name: str,
    program_version: str,
    content: bytes,
) -> dict:
    """原子保存程序压缩包；返回覆盖前的备份路径供事务失败时回滚。"""
    stored_name = _stored_program_name(program_code, program_name, program_version)
    directory = config.program_dir()
    target = directory / stored_name
    temp_path = directory / f".{stored_name}.{uuid.uuid4().hex}.tmp"
    backup_path: Path | None = None
    try:
        temp_path.write_bytes(content)
        if target.exists():
            backup_path = directory / f".{stored_name}.{uuid.uuid4().hex}.bak"
            os.replace(target, backup_path)
        os.replace(temp_path, target)
    except Exception:
        temp_path.unlink(missing_ok=True)
        if backup_path is not None and backup_path.exists():
            if target.exists():
                target.unlink(missing_ok=True)
            os.replace(backup_path, target)
        raise

    sha256 = hashlib.sha256(content).hexdigest().lower()
    url = f"{config.api_public_base()}{constants.PROGRAM_ROUTE_PREFIX}/{quote(stored_name)}"
    return {
        "stored_name": stored_name,
        "stored_path": str(target),
        "url": url,
        "sha256": sha256,
        "_backup_path": str(backup_path) if backup_path is not None else None,
    }


def finalize_program_file(saved: dict) -> None:
    """数据库写入成功后清理覆盖前的备份文件。"""
    backup = saved.get("_backup_path")
    if backup:
        try:
            Path(str(backup)).unlink(missing_ok=True)
        except OSError:
            pass


def restore_program_file(saved: dict) -> None:
    """数据库写入失败时恢复覆盖前的程序文件或删除新文件。"""
    target = Path(str(saved["stored_path"]))
    backup = saved.get("_backup_path")
    if target.exists():
        target.unlink(missing_ok=True)
    if backup and Path(str(backup)).exists():
        os.replace(str(backup), target)


def resolve_download(filename: str) -> Path | None:
    """解析程序下载文件名，禁止目录穿越。"""
    root = config.program_dir().resolve()
    target = (root / Path(filename).name).resolve()
    if target.parent != root or not target.is_file():
        return None
    return target