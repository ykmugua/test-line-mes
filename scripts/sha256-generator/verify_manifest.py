#!/usr/bin/env python3
"""校验程序目录与 manifest-sha256.json 是否一致，复用服务端/设备端同一算法。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from py_server.domain.program_manifest import (  # noqa: E402
    PROGRAM_MANIFEST_FILENAME,
    calculate_manifest,
)


def _print_manifest_diff(expected: dict, actual: dict) -> None:
    """输出可读的校验差异。"""
    if expected.get("fileCount") != actual.get("fileCount"):
        print(
            f"文件数不一致：清单={expected.get('fileCount')}，实际={actual.get('fileCount')}",
            file=sys.stderr,
        )
    if expected.get("manifestHash") != actual.get("manifestHash"):
        print(
            f"manifestHash 不一致：清单={expected.get('manifestHash')}，实际={actual.get('manifestHash')}",
            file=sys.stderr,
        )
    expected_files = {
        str(item.get("path") or ""): str(item.get("sha256") or "").upper()
        for item in expected.get("files", [])
        if isinstance(item, dict)
    }
    actual_files = {
        str(item.get("path") or ""): str(item.get("sha256") or "").upper()
        for item in actual.get("files", [])
    }
    for path in sorted(set(expected_files) | set(actual_files)):
        if path not in actual_files:
            print(f"缺少文件：{path}", file=sys.stderr)
        elif path not in expected_files:
            print(f"多出文件：{path}", file=sys.stderr)
        elif expected_files[path] != actual_files[path]:
            print(f"文件内容不一致：{path}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """校验程序目录；一致返回 0，不一致返回 1。"""
    parser = argparse.ArgumentParser(description="校验程序目录与 manifest-sha256.json")
    parser.add_argument("program_dir", nargs="?", default=".", help="程序根目录（默认当前目录）")
    parser.add_argument(
        "manifest",
        nargs="?",
        help=f"清单文件（默认 <program_dir>/{PROGRAM_MANIFEST_FILENAME}）",
    )
    args = parser.parse_args(argv)
    program_dir = Path(args.program_dir).resolve()
    if not program_dir.is_dir():
        parser.error(f"程序目录不存在：{program_dir}")
    manifest_path = (
        Path(args.manifest).resolve()
        if args.manifest
        else program_dir / PROGRAM_MANIFEST_FILENAME
    )
    if not manifest_path.is_file():
        print(f"清单文件不存在：{manifest_path}", file=sys.stderr)
        return 1
    try:
        expected = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"无法读取清单文件：{exc}", file=sys.stderr)
        return 1
    if not isinstance(expected, dict):
        print("清单文件格式无效：顶层必须是 JSON 对象", file=sys.stderr)
        return 1
    actual = calculate_manifest(program_dir)
    if expected == actual:
        print(f"Manifest verified: {manifest_path}")
        print(f"File count: {actual['fileCount']}")
        print(f"Manifest hash: {actual['manifestHash']}")
        return 0
    _print_manifest_diff(expected, actual)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())