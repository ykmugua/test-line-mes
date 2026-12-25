"""跨层业务常量。

这些值来源于设备协议、UI 约定和 ProductFlow 状态机。集中定义后，
application/domain/repositories/ui 共享同一份语义，避免散落的字符串魔术值。
"""

from __future__ import annotations

# 通用判定
TRUE_TEXT = "true"
FALSE_TEXT = "false"

# 测试结果业务文本（用于工件/流转状态、UI 和 CSV 展示）
RESULT_PASS = "PASS"
RESULT_FAIL = "FAIL"

# 设备上传协议、数据库和内部数据统一使用的整数结果
TEST_RESULT_PASS = 1
TEST_RESULT_FAIL = 0
DETAIL_RESULT_PASS = 1
DETAIL_RESULT_FAIL = 0
FINAL_REPORT_TRUE = 1
FINAL_REPORT_FALSE = 0

# ProductFlow 状态与终端下站
BOARD_NORMAL = "normal"
BOARD_LOCK = "lock"
BOARD_FINAL = "final"
NEXT_LOCK = "LOCK"
NEXT_END = "END"
FLOW_STEP_START = "START"
INTERNAL_FLOW_STEP_NOS = frozenset({FLOW_STEP_START, NEXT_LOCK, NEXT_END})

# ProductFlow 生命周期与事件
FLOW_STATUS_NOT_ENTERED = "NOT_ENTERED"
FLOW_STATUS_IN_PROCESS = "IN_PROCESS"
FLOW_STATUS_COMPLETED = "COMPLETED"
FLOW_STATUS_OFFLINE = "OFFLINE"
FLOW_EVENT_INBOUND = "INBOUND"
FLOW_EVENT_OFFLINE = "OFFLINE"
FLOW_EVENT_REENTRY = "REENTRY"
FLOW_EVENT_TEST_PASS = "TEST_PASS"
FLOW_EVENT_TEST_FAIL = "TEST_FAIL"

# 看板显示状态（兼容旧卡片状态）
DEVICE_STATUS_IDLE = "空闲"
DEVICE_STATUS_TESTING = "测试中"
DEVICE_STATUS_OFFLINE = "离线"
DEVICE_STATUS_DISABLED = "禁用"
STATUS_PASS_TEXT = "通过"
STATUS_FAIL_TEXT = "失败"

# 工位状态
STATION_STATUS_ONLINE = "在线"
STATION_STATUS_OFFLINE = "离线"
STATION_STATUS_DISABLED = "禁用"

# 条码槽位状态
SLOT_STATUS_IDLE = "idle"
SLOT_STATUS_TESTING = "testing"
SLOT_STATUS_PASS = "pass"
SLOT_STATUS_FAIL = "fail"
SLOT_STATUS_CANCEL = "cancel"

# 业务字段空值占位
MISSING_VALUE = "/"
MISSING_TRAYCODE = MISSING_VALUE
LEGACY_MISSING_TRAYCODE_VALUES = frozenset({"", "no traycode", MISSING_VALUE})

# 测试报告 CSV 模板默认目录（相对项目根目录）
TEST_REPORT_CSV_TEMPLATE_DIR = "data/db_to_csv_template"

# 测试上报格式模板（相对项目根目录）
UPLOAD_TEST_DATA_FORMAT_PATH = "docs/protocols/mesUploadTestDataFormat.json"

# 程序发布包协议
PROGRAM_MANIFEST_FILENAME = "manifest-sha256.json"
PROGRAM_PACKAGE_SUFFIXES = (".zip", ".7z")
PROGRAM_ROUTE_PREFIX = "/programs"
LEGACY_PROGRAM_MANIFEST_PREFIX = "/program-manifests"

# test_record_details 业务字段顺序；数据库与 CSV 模板共用
TEST_RECORD_DETAIL_COLUMNS = (
    "id",
    "record_id",
    "test_item",
    "test_step",
    "standard_value",
    "upper_value",
    "lower_value",
    "measure_value",
    "measure_unit",
    "test_result",
    "test_begin_time",
    "test_end_time",
)
TEST_RECORD_DETAIL_TEXT_COLUMNS = TEST_RECORD_DETAIL_COLUMNS[2:]


def is_missing_traycode(value: object) -> bool:
    """判断载具号是否表示“没有载具”；兼容旧数据。"""
    return str(value or "").strip().casefold() in LEGACY_MISSING_TRAYCODE_VALUES


# 看板状态阈值（秒）
DEVICE_HEARTBEAT_TIMEOUT_SECONDS = 90
DEVICE_IDLE_THRESHOLD_SECONDS = 300

# 变量类型
VARIABLE_TYPE_INT = "int"
VARIABLE_TYPE_FLOAT = "float"
VARIABLE_TYPE_STR = "str"
VARIABLE_TYPE_BOOL = "bool"
VARIABLE_TYPES = (
    VARIABLE_TYPE_INT,
    VARIABLE_TYPE_FLOAT,
    VARIABLE_TYPE_STR,
    VARIABLE_TYPE_BOOL,
)

# 日志动作
LOG_ACTION_READ = "READ"
LOG_ACTION_WRITE = "WRITE"

# 权限角色
ROLE_ADMIN = "admin"
ROLE_ENGINEER = "engineer"
ROLE_OPERATOR = "operator"
ROLE_GUEST = "guest"
USERNAME_GUEST = "guest"
USERNAME_ADMIN = "admin"
ROLE_VALUES = (ROLE_ADMIN, ROLE_ENGINEER, ROLE_OPERATOR, ROLE_GUEST)
ROLE_SQL_VALUES = ",".join(f"'{role}'" for role in ROLE_VALUES)
