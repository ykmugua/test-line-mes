/** 产品查询共用的报告总览与测试记录明细渲染。 */
import { escapeHtml } from "../shared/format.js";
import { renderDataTable } from "../shared/data-table.js";
import { openModal } from "../shared/modal.js";
import { REPORT_DETAIL_COLUMNS, formatFinalReport, formatResult } from "./columns.js";

function displayOrdinal(value) {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  return Number.isFinite(number) ? number + 1 : String(value);
}

export function renderReportOverview(container, report) {
  if (!container) return;
  if (!report) {
    container.innerHTML = '<div class="empty-state compact">请选择一条测试记录</div>';
    return;
  }
  const items = [
    ["工件条码", report.barcode || "-"],
    ["产品型号", report.component_code || "-"],
    ["工艺", report.process_code || "-"],
    ["工序", report.step_no || "-"],
    ["设备", report.device_code || "-"],
    ["工位", displayOrdinal(report.station_no)],
    ["治具", report.fixture_code || "-"],
    ["治具单元", displayOrdinal(report.fixture_unit_no)],
    ["程序号", report.program_code || "/"],
    ["程序版本", report.program_version || "/"],
    ["程序计划", report.program_plan_name || "/"],
    ["测试时间", report.test_execute_time || "-"],
    ["测试耗时", report.test_long_time || "-"],
    ["结果", formatResult(report.result) || "-"],
    ["最终报告", formatFinalReport(report.is_final_report)],
    ["失败数", report.fail_count ?? 0],
    ["失败步骤", Array.isArray(report.fail_test_steps) ? report.fail_test_steps.join("、") : (report.fail_test_steps || "-")],
    ["创建时间", report.create_time || "-"],
  ];
  container.innerHTML = `<div class="info-grid">${items.map(([label, value]) => `
    <div class="info-item"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("")}</div>`;
}

export function renderDetailsTable(container, details, filename) {
  if (!container) return;
  const rows = (details || []).map((row, index) => ({ ...row, seq: index + 1 }));
  renderDataTable(container, {
    columns: REPORT_DETAIL_COLUMNS,
    rows,
    filename,
    searchPlaceholder: "搜索测试记录明细...",
    emptyText: "该报告暂无明细",
  });
}

/** 打开测试记录明细弹窗：点击按钮后才加载明细，加载与失败状态均展示在弹窗内。 */
export function openDetailsModal({ title, loadDetails, filename }) {
  const modal = openModal({
    title,
    className: "modal--detail",
    content: '<div class="empty-state compact">正在加载测试记录明细...</div>',
  });
  Promise.resolve()
    .then(loadDetails)
    .then((details) => {
      if (!modal.element.isConnected) return;
      renderDetailsTable(modal.body, Array.isArray(details) ? details : [], filename);
    })
    .catch((error) => {
      if (!modal.element.isConnected) return;
      modal.body.innerHTML = `<div class="empty-state compact">读取明细失败：${escapeHtml(error.message || error)}</div>`;
    });
  return modal;
}
