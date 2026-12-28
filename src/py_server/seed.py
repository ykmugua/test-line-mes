"""演示数据初始化脚本。

用法::

    python -m py_server.seed            # 空库初始化演示配置
    python -m py_server.seed --reset    # 清空后重建（仅用于本工具自己的数据库）
    python -m py_server.seed --demo     # 额外生成今天的测试数据，便于查看板

注意：--reset 会删除本系统全部业务数据，请勿对生产库执行。
"""

from __future__ import annotations

import argparse
import hashlib
import random
import sys
from pathlib import Path
from urllib.parse import quote

from . import config, constants, db, master_seed, services
from .repositories import dashboard_repo
from . import engine

VARIABLES = [
    ("line_mode", "str", "AUTO"),
    ("target_qty", "int", 1200),
    ("alarm_enabled", "bool", True),
    ("last_result", "str", ""),
]

# 设备、产品、程序版本、说明
PROGRAMS = [
    ("TEST-01", "P-1001", "v1.2.0"),
    ("TEST-02", "P-1001", "v1.2.0"),
    ("TEST-03", "P-1001", "v1.2.0"),
    ("AOI-01", "P-1001", "v2.0.1"),
    ("TEST-04", "P-1002", "v3.0.0"),
]

# 设备 -> 前道关键设备；产品留空表示对所有产品生效
UPSTREAM = [
    ("", "TEST-02", "TEST-01"),
    ("", "TEST-03", "TEST-02"),
    ("", "AOI-01", "TEST-03"),
]

# 设备上报的程序状态：前三个与绑定一致；TEST-03 故意制造漂移；AOI-01 未上报
REPORTED = {
    "TEST-01": ("v1.2.0", True),
    "TEST-02": ("v1.2.0", True),
    "TEST-03": ("v1.1.0", False),
}


def _clear_all() -> None:
    """演示脚本清库：通过 repository 的 delete 语句完成，不直接写 SQL。"""
    from sqlalchemy import delete

    from . import engine
    from .repositories.base import with_conn

    with with_conn() as conn:
        for table in (
            engine.test_record_details,
            engine.test_records,
            engine.flow_product_lock_logs,
            engine.flow_product_route_logs,
            engine.flow_active_components,
            engine.flow_product_overview,
            engine.flow_workpieces,
            engine.dashboard_devices,
            engine.dashboard_device_heartbeats,
            engine.station_test_states,
            engine.device_station_states,
            engine.fixture_testunit_states,
            engine.variables,
            engine.upstream_devices,
            engine.process_step_program_bindings,
            engine.process_step_station_fixtures,
            engine.process_step_device_models,
            engine.process_step_tray_models,
            engine.process_step_resources,
            engine.process_routes,
            engine.program_plans,
            engine.program_versions,
            engine.programs,
            engine.devices,
            engine.trays,
            engine.fixtures,
            engine.steps,
            engine.processes,
            engine.components,
        ):
            conn.execute(delete(table))
        return


def _write_program_file(device: str, product: str, version: str) -> tuple[str, str]:
    """写一个占位程序文件，返回 (URL, SHA256)。"""
    filename = f"fw_{device}_{product}_{version}.bin".replace(" ", "_")
    content = (
        f"DEMO PROGRAM\ndevice={device}\nproduct={product}\nversion={version}\n"
        + ("0123456789abcdef" * 64)
    ).encode()
    target = config.program_dir() / filename
    target.write_bytes(content)
    sha256 = hashlib.sha256(content).hexdigest()
    url = f"{config.api_public_base()}{constants.PROGRAM_ROUTE_PREFIX}/{quote(filename)}"
    return url, sha256





def seed_test_reports() -> None:
    """演示数据：10 个产品各走 S1/S2/S3 三道工序，每份报告 10 条明细。"""
    import copy
    import json
    from datetime import datetime, timezone, timedelta

    from . import config
    from sqlalchemy import text
    from .repositories import flow_store, report_repo
    from .repositories.base import with_conn

    template_path = config.upload_test_data_format_path()
    try:
        template = json.loads(template_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        template = {
            "station": "39C0-L2-1F-DIP16-FCT01",
            "componentcode": "L120201091", "barcode": "SN202611170001",
            "programcode": "ICT_Program", "programversion": "v1.0.0",
            "programplanname": "ICT-PLAN",
            "testexecutetime": "2025/4/22 13:55:35.123",
            "isfinalreport": constants.FINAL_REPORT_FALSE,
            "result": constants.TEST_RESULT_FAIL,
            "testlongtime": "00:00:06.300",
            "details": [{
                "TestItem": "测试温度", "TestStep": "SOC_HW_ID1", "StandardValue": "1.10",
                "UpperValue": "1.20", "LowerValue": "0.90", "MeasureValue": "1.12", "MeasureUnit": "℃",
                "TestResult": constants.DETAIL_RESULT_PASS,
                "TestBeginTime": "13:55:35.123",
                "TestEndTime": "13:55:37.123",
            }],
        }

    # 每道工序对应测试设备
    STEP_STATIONS = [("1", "TEST-01"), ("2", "TEST-02"), ("3", "TEST-03")]
    # 测试条目模板：10 个
    TEST_ITEMS = [
        "上电电压", "工作电流", "测试温度", "绝缘阻抗", "通信握手",
        "固件版本", "功能自检", "耐压测试", "信号强度", "外观检查",
    ]

    base_time = datetime(2026, 11, 18, 9, 0, 0, tzinfo=timezone.utc)
    reports: list[tuple[dict, list[dict]]] = []
    seq = 0
    for i in range(1, 11):  # 10 个产品
        barcode = f"SN20261118{i:04d}"
        componentcode = f"L1202010{(90 + i):02d}"
        traycode = f"T{2000 + i:05d}"  # 演示托盘码
        for step_index, (step_code, station) in enumerate(STEP_STATIONS, start=1):
            seq += 1
            data = copy.deepcopy(template)
            data["barcode"] = barcode
            data["componentcode"] = componentcode
            data["traycode"] = traycode
            data["station"] = station
            # 演示三种情况：有程序+有计划 / 有程序+无计划 / 无程序
            if step_code == "1":
                data["programcode"] = "ICT_Program"
                data["programversion"] = f"v1.0.0"
                data["programplanname"] = "ICT-PLAN"
            elif step_code == "2":
                data["programcode"] = "FCT_Program"
                data["programversion"] = "v2.0.1"
                data["programplanname"] = "/"
            else:
                data["programcode"] = "/"
                data["programversion"] = "/"
                data["programplanname"] = "/"
            t = base_time + timedelta(minutes=seq * 3, seconds=i)
            data["testexecutetime"] = t.strftime("%Y/%m/%d %H:%M:%S.") + f"{t.microsecond // 1000:03d}"
            data["testlongtime"] = f"00:00:{5 + i:02d}.{100 + i:03d}"
            # 10 条明细
            details = []
            for j, item_name in enumerate(TEST_ITEMS):
                d = copy.deepcopy(template["details"][0])
                d["TestItem"] = item_name
                d["TestStep"] = f"S{step_code}_{j + 1:02d}"
                d["StandardValue"] = f"{1.00 + j * 0.05:.2f}"
                d["UpperValue"] = f"{1.20 + j * 0.05:.2f}"
                d["LowerValue"] = f"{0.80 + j * 0.05:.2f}"
                measure = 1.05 + (i * 0.002) + (j * 0.01) + (step_index * 0.01)
                d["MeasureValue"] = f"{measure:.2f}"
                # 每份报告控制 1~2 条失败，其他通过
                fail_indexes = {(i + step_index) % 10, (i + step_index + 3) % 10}
                d["TestResult"] = constants.DETAIL_RESULT_FAIL if j in fail_indexes else constants.DETAIL_RESULT_PASS
                d["TestBeginTime"] = (t + timedelta(seconds=j)).strftime("%H:%M:%S.") + f"{t.microsecond // 1000:03d}"
                d["TestEndTime"] = (t + timedelta(seconds=j + 1)).strftime("%H:%M:%S.") + f"{t.microsecond // 1000:03d}"
                details.append(d)
            data["details"] = details
            data["result"] = constants.TEST_RESULT_FAIL if any(
                d["TestResult"] == constants.DETAIL_RESULT_FAIL for d in details
            ) else constants.TEST_RESULT_PASS
            data["isfinalreport"] = (
                constants.FINAL_REPORT_TRUE if step_code == "3" else constants.FINAL_REPORT_FALSE
            )

            report = {k: data[k] for k in (
                "station", "componentcode", "traycode", "barcode",
                "programcode", "programversion", "programplanname", "testexecutetime",
                "result", "testlongtime", "isfinalreport"
            )}
            report["step_no"] = step_code
            report["process_code"] = "PROC-001"
            report["request_id"] = f"demo{seq:032d}"
            report["created_at"] = t.astimezone(timezone.utc).isoformat(timespec="seconds")
            reports.append((report, details))

    from .repositories import report_details_store, workpiece_repo

    flow_store.reset_all()
    # 新版外键要求测试报告关联的工件档案先存在。
    with with_conn() as conn:
        component_codes = {str(report.get("componentcode") or "") for report, _ in reports}
        for component_code in sorted(component_codes):
            if not component_code:
                continue
            exists = conn.execute(
                text("SELECT id FROM components WHERE component_code = :code"),
                {"code": component_code},
            ).fetchone()
            if exists is None:
                conn.execute(
                    text(
                        "INSERT INTO components (component_code, component_name, remark, enabled) "
                        "VALUES (:code, :code, '', 1)"
                    ),
                    {"code": component_code},
                )
        for report, _details in reports:
            flow_store.get_or_create_workpiece(
                conn, report["barcode"], report["componentcode"], ""
            )
    with with_conn() as conn:
        for report, details in reports:
            record = dict(report)
            record["traycode"] = str(report.get("traycode") or constants.MISSING_VALUE)
            record["fixturecode"] = constants.MISSING_VALUE
            record["programcode"] = str(report.get("programcode") or "")
            record["programversion"] = str(report.get("programversion") or "")
            record["programplanname"] = str(report.get("programplanname") or "")
            report_repo.insert_report(
                conn,
                report=record,
                details=details,
            )

    for report, _details in reports:
        # 产品流转库：每个产品三次流转
        with with_conn() as conn:
            from .repositories import flow_store
            wp = flow_store.get_or_create_workpiece(conn, report["barcode"], report["componentcode"], report["created_at"])
            flow_store.set_workpiece_status(
                conn, report["barcode"],
                status=(
                    constants.RESULT_FAIL
                    if report["result"] == constants.TEST_RESULT_FAIL
                    else constants.RESULT_PASS
                ),
                locked=False,
                now=report["created_at"],
            )
            next_step = (
                str(int(report["step_no"]) + 1)
                if int(report["step_no"]) < len(STEP_STATIONS)
                else None
            )
            is_final = report.get("isfinalreport") == constants.FINAL_REPORT_TRUE
            flow_store.get_or_create_overview(
                conn,
                barcode=report["barcode"],
                process_code="PROC-001",
                flow_status=(
                    constants.FLOW_STATUS_COMPLETED
                    if is_final and report["result"] == constants.TEST_RESULT_PASS
                    else constants.FLOW_STATUS_IN_PROCESS
                ),
                current_step=str(report["step_no"]),
                next_step=next_step,
                now=report["created_at"],
            )
            if str(report["step_no"]) == "1":
                flow_store.append_route_log(
                    conn,
                    barcode=report["barcode"],
                    event_type=constants.FLOW_EVENT_INBOUND,
                    to_step="1",
                    flow_status_after=constants.FLOW_STATUS_IN_PROCESS,
                    device_id="手动入站",
                    note="演示数据入站",
                    occurred_at=report["created_at"],
                )


def seed(reset: bool = False, with_demo: bool = False) -> None:
    """执行 seed。"""
    db.init_db()
    existing = 0
    existing = dashboard_repo.business_data_count()
    if existing and not reset:
        print(
            f"数据库已有 {existing} 条程序绑定，未做修改。\n"
            "如需重建演示数据请加 --reset（会清空本系统全部数据）。",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if reset:
        _clear_all()

    # 程序绑定 + 占位程序文件
    bindings: dict[tuple[str, str], dict] = {}
    for device, product, version in PROGRAMS:
        url, sha = _write_program_file(device, product, version)
        bindings[(device, product)] = {
            "device_id": device,
            "component_code": product,
            "program_code": product,
            "product": product,
            "program_version": version,
            "download_url": url,
            "sha256": sha,
        }

    # 设备上报状态（部分一致、部分漂移、部分未上报）
    for device, product, version in PROGRAMS:
        info = REPORTED.get(device)
        if info is None:
            continue
        reported_version, sha_ok = info
        binding = bindings[(device, product)]
        services.report_program_status(
            device_id=device,
            product=product,
            reported_version=reported_version,
            reported_manifest_hash=binding["sha256"] if sha_ok else "0" * 64,
            sha256_ok=sha_ok,
        )

    # 开放性变量
    for name, type_name, value in VARIABLES:
        services.add_variable(name, type_name, value)

    # 前道关键设备配置
    services.replace_upstream_rules(
        [
            {"product": product, "device_id": device, "upstream_device_id": upstream}
            for product, device, upstream in UPSTREAM
        ]
    )

    # 主数据（app_pages 页面）：工序/设备/程序/产品
    master_seed.seed_master_data()
    seed_test_reports()

    if with_demo:
        _seed_demo_runs()

    print("演示数据初始化完成。")
    print("  程序绑定：", ", ".join(f"{d}/{p}" for d, p, _ in PROGRAMS))
    print("  前道规则：", ", ".join(f"{d}<-{u}" for _, d, u in UPSTREAM))
    print("  开放变量：", ", ".join(name for name, _, _ in VARIABLES))
    print(f"  接口服务： {config.api_public_base()}")
    print("  看板页面：", f"{config.api_public_base()} /ui/dashboard/")


def _seed_demo_runs() -> None:
    """按前道顺序上报一批今天的测试数据；包含 FAIL 与不可信数据。"""
    rng = random.Random(20261112)
    demo_product = "P-1001"
    # 先让主力设备上报可信程序状态，保证正常测试结果能推进工件状态（PASS/FAIL）
    for index in range(1, 25):
        workpiece = f"WP-{index:04d}"
        # 前道 TEST-01：大部分 PASS，少量 FAIL
        first = constants.TEST_RESULT_FAIL if index % 11 == 0 else constants.TEST_RESULT_PASS
        services.report_test_result(
            workpiece=workpiece,
            device_id="TEST-01",
            product=demo_product,
            test_item="上电电流",
            result=first,
            measured_value=f"{rng.uniform(0.8, 1.3):.3f}A",
            program_version="v1.2.0",
            program_sha256=None,
        )
        if first == constants.TEST_RESULT_FAIL:
            continue
        # 第二道 TEST-02：少量 FAIL
        second = constants.TEST_RESULT_FAIL if index % 7 == 0 else constants.TEST_RESULT_PASS
        services.report_test_result(
            workpiece=workpiece,
            device_id="TEST-02",
            product=demo_product,
            test_item="绝缘电阻",
            result=second,
            measured_value=f"{rng.uniform(80, 120):.1f}MΩ",
            program_version="v1.2.0",
            program_sha256=None,
        )
        if second == constants.TEST_RESULT_FAIL:
            continue
        # TEST-03 当前版本漂移：它上报的数据不可信，演示看板“不可信排除”
        if index % 5 == 0:
            services.report_test_result(
                workpiece=workpiece,
                device_id="TEST-03",
                product=demo_product,
                test_item="耐压",
                result=constants.TEST_RESULT_PASS,
                measured_value=f"{rng.uniform(1.4, 1.6):.2f}kV",
                program_version="v1.1.0",
                program_sha256="0" * 64,
            )
    # 一个已锁定的工件，供“工序锁”页面演示人工解锁
    services.report_test_result(
        workpiece="WP-LOCKED",
        device_id="TEST-01",
        product=demo_product,
        test_item="上电电流",
        result=constants.TEST_RESULT_PASS,
        measured_value="1.021A",
        program_version="v1.2.0",
        program_sha256=None,
    )
    services.report_test_result(
        workpiece="WP-LOCKED",
        device_id="TEST-02",
        product=demo_product,
        test_item="绝缘电阻",
        result=constants.TEST_RESULT_FAIL,
        measured_value="12.0MΩ",
        program_version="v1.2.0",
    )


def main() -> None:
    """执行 main。"""
    parser = argparse.ArgumentParser(description="初始化旁路 MES 演示数据")
    parser.add_argument("--reset", action="store_true", help="清空本系统全部业务数据后重建")
    parser.add_argument("--demo", action="store_true", help="生成今天的演示测试数据")
    args = parser.parse_args()
    seed(reset=args.reset, with_demo=args.demo)


if __name__ == "__main__":
    main()
