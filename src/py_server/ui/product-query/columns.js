/** 产品查询表格列定义与 CSV 下载。 */
function displayOrdinal(value) {
  if (value === null || value === undefined || value === "") return "";
  const number = Number(value);
  return Number.isFinite(number) ? number + 1 : value;
}

function isTruthyFlag(value) {
  return value === 1 || value === "1" || value === true || String(value).toLowerCase() === "true";
}

export function formatResult(value) {
  if (value === null || value === undefined || value === "") return "";
  if (isTruthyFlag(value) || String(value).toLowerCase() === "pass") return "PASS";
  if (value === 0 || value === "0" || value === false || String(value).toLowerCase() === "fail") return "FAIL";
  return String(value);
}

export function formatFinalReport(value) {
  return isTruthyFlag(value) ? "是" : "否";
}

/** 程序快照为空（旧数据）时按 "/" 显示。 */
export function formatProgramSnapshot(value) {
  const text = String(value ?? "").trim();
  return text || "/";
}

export const FLOW_COLUMNS = [
  { key: "barcode", label: "工件条码" },
  { key: "component_code", label: "产品型号" },
  { key: "process_code", label: "工艺" },
  { key: "flow_status", label: "流转状态" },
  { key: "current_step", label: "当前工序" },
  { key: "next_step", label: "下一工序" },
  { key: "tray_code", label: "载具号" },
  { key: "tray_slot", label: "仓位", format: displayOrdinal },
  { key: "last_event_type", label: "最近事件" },
  { key: "last_event_note", label: "最近说明" },
  { key: "updated_at", label: "更新时间" },
];

export const FLOW_DETAIL_COLUMNS = [
  { key: "process_code", label: "工艺" },
  { key: "event_type", label: "事件" },
  { key: "from_step", label: "来源步骤" },
  { key: "to_step", label: "目标步骤" },
  { key: "flow_status_after", label: "流转状态" },
  { key: "device_code", label: "设备" },
  { key: "traycode", label: "载具号" },
  { key: "tray_slot", label: "仓位", format: displayOrdinal },
  { key: "operator", label: "操作员" },
  { key: "note", label: "说明" },
  { key: "occurred_at", label: "发生时间" },
];

function failSteps(row) {
  const value = row?.fail_test_steps;
  return Array.isArray(value) ? value.join(", ") : String(value || "");
}

export const REPORT_COLUMNS = [
  { key: "barcode", label: "工件条码" },
  { key: "component_code", label: "产品型号" },
  { key: "process_code", label: "工艺" },
  { key: "step_no", label: "工序" },
  { key: "device_code", label: "设备" },
  { key: "station_no", label: "工位", format: displayOrdinal },
  { key: "fixture_code", label: "治具" },
  { key: "fixture_unit_no", label: "治具单元", format: displayOrdinal },
  { key: "program_code", label: "程序号", format: formatProgramSnapshot },
  { key: "program_version", label: "程序版本", format: formatProgramSnapshot },
  { key: "program_plan_name", label: "程序计划", format: formatProgramSnapshot },
  { key: "test_execute_time", label: "测试时间" },
  { key: "test_long_time", label: "耗时" },
  { key: "result", label: "结果", format: formatResult },
  { key: "is_final_report", label: "最终报告", format: formatFinalReport },
  { key: "fail_count", label: "失败数" },
  { key: "fail_test_steps", label: "失败步骤", value: failSteps },
  { key: "create_time", label: "创建时间" },
];

export const REPORT_DETAIL_COLUMNS = [
  { key: "seq", label: "序号" },
  { key: "test_item", label: "测试项" },
  { key: "test_step", label: "测试步骤" },
  { key: "standard_value", label: "标准值" },
  { key: "upper_value", label: "上限" },
  { key: "lower_value", label: "下限" },
  { key: "measure_value", label: "测量值" },
  { key: "measure_unit", label: "单位" },
  { key: "test_result", label: "判定", format: formatResult },
  { key: "test_begin_time", label: "开始时间" },
  { key: "test_end_time", label: "结束时间" },
];

function safeFilename(name) {
  const cleaned = String(name || "export.csv").replace(/[\\/:*?"<>|]/g, "_").trim() || "export.csv";
  return cleaned.toLowerCase().endsWith(".csv") ? cleaned : `${cleaned}.csv`;
}

export function downloadCsvText(text, filename) {
  const blob = new Blob([`\uFEFF${text || ""}`], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = safeFilename(filename);
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
