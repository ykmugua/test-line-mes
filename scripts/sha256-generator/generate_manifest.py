#!/usr/bin/env python3
"""生成程序目录的 manifest-sha256.json，复用服务端/设备端同一算法。"""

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


def main(argv: list[str] | None = None) -> int:
    """计算并写出程序清单。"""
    parser = argparse.ArgumentParser(description="生成程序目录的 manifest-sha256.json")
    parser.add_argument("program_dir", nargs="?", default=".", help="程序根目录（默认当前目录）")
    parser.add_argument(
        "-o",
        "--output",
        help=f"输出文件（默认 <program_dir>/{PROGRAM_MANIFEST_FILENAME}）",
    )
    args = parser.parse_args(argv)
    program_dir = Path(args.program_dir).resolve()
    if not program_dir.is_dir():
        parser.error(f"程序目录不存在：{program_dir}")
    manifest = calculate_manifest(program_dir)
    output = Path(args.output).resolve() if args.output else program_dir / PROGRAM_MANIFEST_FILENAME
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Manifest generated: {output}")
    print(f"File count: {manifest['fileCount']}")
    print(f"Manifest hash: {manifest['manifestHash']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())