"""测试辅助常量与请求封装。"""

from __future__ import annotations

import io
import stat

import py7zr
from fastapi.testclient import TestClient
from py7zr import py7zr as py7zr_module
from py7zr.py7zr import FILE_ATTRIBUTE_UNIX_EXTENSION
from py_server import db
from py_server.constants import (
    DETAIL_RESULT_FAIL,
    DETAIL_RESULT_PASS,
    FINAL_REPORT_FALSE,
    FINAL_REPORT_TRUE,
    TEST_RESULT_FAIL,
    TEST_RESULT_PASS,
)

SHA_A = "a" * 64
SHA_B = "b" * 64


def make_7z(
    entries: dict[str, bytes | str],
    *,
    symlinks: dict[str, str] | None = None,
    unsafe_names: bool = False,
) -> bytes:
    """在内存中构造测试用 .7z；可生成危险成员名和符号链接成员。"""
    buffer = io.BytesIO()
    original_check = py7zr_module.check_archive_path
    if unsafe_names:
        py7zr_module.check_archive_path = lambda _: True
    try:
        with py7zr.SevenZipFile(buffer, "w") as archive:
            for path, content in entries.items():
                archive.writestr(content, path)
            for path, target in (symlinks or {}).items():
                archive.writestr(target, path)
                archive.header.files_info.files[-1]["attributes"] = (
                    FILE_ATTRIBUTE_UNIX_EXTENSION | ((stat.S_IFLNK | 0o777) << 16)
                )
    finally:
        py7zr_module.check_archive_path = original_check
    return buffer.getvalue()


def _to_protocol_time(value: str | None) -> str:
    """把 ISO/任意测试时间转成 V1.3 协议时间；空值使用固定演示时间。"""
    if not value:
        from datetime import datetime

        now = datetime.now()
        return now.strftime("%Y/%m/%d %H:%M:%S.") + f"{now.microsecond // 1000:03d}"
    from datetime import datetime

    text = str(value).strip()
    for fmt in ("%Y/%m/%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y/%m/%d %H:%M:%S.%f")[:-3]
        except ValueError:
            pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.strftime("%Y/%m/%d %H:%M:%S.") + f"{dt.microsecond // 1000:03d}"
    except ValueError:
        return "2026/11/24 10:00:00.000"


def push_result(
    client: TestClient,
    workpiece: str,
    device_id: str,
    *,
    test_item: str = "电压",
    result: str = "PASS",
    program_version: str = "v1",
    sha256: str = SHA_A,
    product: str | None = "P-1001",
    measured_value: str | None = "1.0V",
    tested_at: str | None = None,
    is_final_report: bool = False,
    measure_unit: str = "/",
    stationunit: str = "0",
    fixturecode: str | None = None,
    fixtureunit: str = "0",
) -> dict:
    """通过 V1.3 整单接口上报一条测试结果（测试辅助）。"""
    passed = result == "PASS"
    submitted_at = tested_at or db.utc_now_iso()
    default_fixtures = {
        ("TEST-01", "0"): "F-NBA-1", ("TEST-01", "1"): "F-NBB-1",
        ("TEST-01B", "0"): "F-NBA-1",
        ("TEST-02", "0"): "F-NBB-1", ("TEST-02", "1"): "F-NBC-1",
        ("TEST-03", "0"): "F-NBC-1",
    }
    payload = {
        "barcode": workpiece,
        "componentcode": product or "P-1001",
        "devicecode": device_id,
        "stationunit": str(stationunit),
        "fixturecode": fixturecode or default_fixtures.get((device_id, str(stationunit)), "/"),
        "fixtureunit": str(fixtureunit),
        "programcode": "1",
        "programversion": "v1.2.0",
        "programplanname": "MAIN-PLAN",
        "testexecutetime": _to_protocol_time(submitted_at),
        "testlongtime": "00:00:01.000",
        "result": TEST_RESULT_PASS if passed else TEST_RESULT_FAIL,
        "isfinalreport": FINAL_REPORT_TRUE if is_final_report else FINAL_REPORT_FALSE,
        "details": [
            {
                "TestItem": test_item,
                "TestStep": test_item,
                "StandardValue": "1.00",
                "UpperValue": "2.00",
                "LowerValue": "0.00",
                "MeasureValue": str(measured_value or ""),
                "MeasureUnit": measure_unit,
                "TestResult": DETAIL_RESULT_PASS if passed else DETAIL_RESULT_FAIL,
                "TestBeginTime": "10:00:00.000",
                "TestEndTime": "10:00:01.000",
            }
        ],
    }
    response = client.post("/api/v1/test-results", json=payload)
    assert response.status_code == 200, response.text
    envelope = response.json()
    assert envelope.get("success") is True, envelope
    assert envelope.get("code") == "200", envelope
    return envelope
