/** 工件流转查询：条件筛选、流转明细与按工序分组的测试履历。 */
import { api } from "../shared/api.js";
import { escapeHtml } from "../shared/format.js";
import { renderDataTable } from "../shared/data-table.js";
import { FLOW_COLUMNS, FLOW_DETAIL_COLUMNS, REPORT_COLUMNS, downloadCsvText, formatResult } from "./columns.js";
import { renderDetailsTable, renderReportOverview } from "./common.js";

function uniqueSorted(values) {
  return [...new Set(values.map((value) => String(value || "").trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b));
}

function sortStepNos(values) {
  return [...new Set(values.filter(Boolean))].sort((a, b) => {
    const aNum = /^\d+$/.test(a);
    const bNum = /^\d+$/.test(b);
    if (aNum && bNum) return Number(a) - Number(b);
    if (aNum !== bNum) return aNum ? -1 : 1;
    return a.localeCompare(b);
  });
}

function safeBarcode(value) {
  return String(value || "test_history").replace(/[\\/:*?"<>|]/g, "_").trim() || "test_history";
}

export class FlowQueryView {
  constructor({ root, quickInput, onToast, onReset } = {}) {
    this.root = root;
    this.onToast = onToast;
    this.onReset = onReset;
    this.testReportEnabled = true;
    this.elements = {
      barcode: root.querySelector("#flow-barcode"),
      component: root.querySelector("#flow-component"),
      process: root.querySelector("#flow-process"),
      tray: root.querySelector("#flow-tray"),
      quickForm: root.querySelector("#flow-quick-search-form"),
      quick: quickInput || root.querySelector("#flow-quick-search"),
      inspectorEmpty: root.querySelector("#flow-inspector-empty"),
      queryButton: root.querySelector("#flow-query-button"),
      resetButton: root.querySelector("#flow-reset-button"),
      resultsMeta: root.querySelector("#flow-results-meta"),
      resultsTable: root.querySelector("#flow-results-table"),
      detailArea: root.querySelector("#flow-detail-area"),
      detailBarcode: root.querySelector("#flow-detail-barcode"),
      detailTabs: [...root.querySelectorAll("[data-flow-detail-tab]")],
      detailPanels: [...root.querySelectorAll("[data-flow-detail-panel]")],
      detailCount: root.querySelector("#flow-detail-count"),
      historyCount: root.querySelector("#flow-history-count"),
      detailMeta: root.querySelector("#flow-detail-meta"),
      detailTable: root.querySelector("#flow-detail-table"),
      historyMeta: root.querySelector("#flow-history-meta"),
      historySteps: root.querySelector("#flow-history-steps"),
      historyTable: root.querySelector("#flow-history-table"),
      historyRecordEmpty: root.querySelector("#flow-history-record-empty"),
      historyRecordPanel: root.querySelector("#flow-history-record-panel"),
      historyRecordMeta: root.querySelector("#flow-history-record-meta"),
      historyOverview: root.querySelector("#flow-history-overview"),
      historyCsvTemplate: root.querySelector("#flow-history-csv-template"),
      historyCsvDownload: root.querySelector("#flow-history-csv-download"),
      historyCsvHint: root.querySelector("#flow-history-csv-hint"),
      historyDetailsMeta: root.querySelector("#flow-history-details-meta"),
      historyDetails: root.querySelector("#flow-history-details"),
    };
    this.state = {
      rows: [],
      selectedBarcode: null,
      activeDetailTab: "flow",
      flowDetails: [],
      historyRows: [],
      historyTemplates: [],
      historyTemplatesLoaded: false,
      selectedHistoryTemplate: "",
      stepNames: {},
      stepsLoaded: false,
      activeStep: null,
      selectedHistoryRecordId: null,
      selectedHistoryRow: null,
      historyDetails: [],
      requestToken: 0,
      historyRequestToken: 0,
    };
    this._bind();
    this._activateDetailTab(this.state.activeDetailTab);
  }

  setCapabilities({ testReportEnabled = true } = {}) {
    this.testReportEnabled = Boolean(testReportEnabled);
    const historyTab = this.elements.detailTabs.find(
      (button) => button.dataset.flowDetailTab === "history",
    );
    if (historyTab) {
      historyTab.disabled = !this.testReportEnabled;
      historyTab.title = this.testReportEnabled ? "" : "测试报告功能已关闭";
    }
    if (!this.testReportEnabled) {
      this.state.historyRows = [];
      this.state.historyTemplates = [];
      this.state.historyTemplatesLoaded = false;
      this._activateDetailTab("flow");
      this._renderHistory();
    }
  }

  _bind() {
    this.elements.queryButton?.addEventListener("click", () => this.query());
    this.elements.resetButton?.addEventListener("click", () => this.reset());
    this.elements.quickForm?.addEventListener("submit", (event) => {
      event.preventDefault();
      this.query();
    });
    this.elements.historyCsvTemplate?.addEventListener("change", (event) => {
      this.state.selectedHistoryTemplate = event.target.value;
      this._syncHistoryCsvButton();
    });
    this.elements.historyCsvDownload?.addEventListener("click", () => this.downloadHistoryCsv());
    this.elements.detailTabs.forEach((button, index) => {
      button.addEventListener("click", () => this._activateDetailTab(button.dataset.flowDetailTab));
      button.addEventListener("keydown", (event) => {
        if (!this.elements.detailTabs.length || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        let nextIndex = index;
        if (event.key === "ArrowRight") nextIndex = (index + 1) % this.elements.detailTabs.length;
        else if (event.key === "ArrowLeft") nextIndex = (index - 1 + this.elements.detailTabs.length) % this.elements.detailTabs.length;
        else if (event.key === "Home") nextIndex = 0;
        else if (event.key === "End") nextIndex = this.elements.detailTabs.length - 1;
        const next = this.elements.detailTabs[nextIndex];
        this._activateDetailTab(next.dataset.flowDetailTab);
        next.focus();
      });
    });
  }

  _activateDetailTab(name) {
    let tab = ["flow", "history"].includes(name) ? name : "flow";
    if (tab === "history" && !this.testReportEnabled) tab = "flow";
    this.state.activeDetailTab = tab;
    this.elements.detailTabs.forEach((button) => {
      const active = button.dataset.flowDetailTab === tab;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
      button.tabIndex = active ? 0 : -1;
    });
    this.elements.detailPanels.forEach((panel) => {
      const active = panel.dataset.flowDetailPanel === tab;
      panel.classList.toggle("active", active);
      panel.hidden = !active;
    });
  }

  getQuickSearch() {
    return String(this.elements.quick?.value || "");
  }

  setQuickSearch(value) {
    if (this.elements.quick) this.elements.quick.value = String(value || "");
  }

  _hasActiveCriteria() {
    return Boolean(
      this.elements.barcode?.value
      || this.elements.component?.value
      || this.elements.process?.value
      || this.elements.tray?.value
      || String(this.elements.quick?.value || "").trim()
    );
  }

  async init() {
    const tasks = [this.loadOptions(), this.loadOverview(), this.loadStepOptions()];
    if (this.testReportEnabled) tasks.push(this.loadHistoryTemplates());
    await Promise.all(tasks);
  }

  async refresh() {
    if (this.testReportEnabled && !this.state.historyTemplatesLoaded) await this.loadHistoryTemplates();
    await this.loadOptions();
    if (this.state.selectedBarcode || this._hasActiveCriteria()) await this.query();
    else await this.loadOverview();
  }

  async loadOptions() {
    try {
      const options = await api.get("/api/ui/product/flow-filter-options");
      this._populateSelect(this.elements.barcode, options?.barcodes || []);
      this._populateSelect(this.elements.component, options?.component_codes || []);
      this._populateSelect(this.elements.process, options?.process_codes || []);
      this._populateSelect(this.elements.tray, options?.tray_codes || []);
    } catch (error) {
      this.onToast?.(`读取工件流转筛选项失败：${error.message || error}`, "error");
    }
  }

  async loadOverview() {
    this.elements.resultsMeta.textContent = "加载中...";
    try {
      const rows = await api.get("/api/ui/product/flow-overview");
      this.state.rows = Array.isArray(rows) ? rows : [];
      this._renderResults();
    } catch (error) {
      this.elements.resultsMeta.textContent = "读取工件流转数据失败";
      this.onToast?.(`读取工件流转数据失败：${error.message || error}`, "error");
      this.elements.resultsTable.innerHTML = '<div class="empty-state">读取失败，请稍后重试</div>';
    }
  }

  _populateSelect(select, values) {
    if (!select) return;
    const current = select.value;
    const items = uniqueSorted(values);
    select.innerHTML = '<option value="">全部</option>' + items.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
    if (items.includes(current)) select.value = current;
  }

  async loadStepOptions() {
    if (this.state.stepsLoaded) return;
    try {
      const steps = await api.get("/api/ui/product/step-options");
      this.state.stepNames = Object.fromEntries((steps || []).map((step) => [String(step.step_no || ""), String(step.step_name || "")]));
    } catch {
      this.state.stepNames = {};
    }
    this.state.stepsLoaded = true;
  }

  async loadHistoryTemplates() {
    if (!this.testReportEnabled) {
      this.state.historyTemplates = [];
      this.state.historyTemplatesLoaded = false;
      this._renderHistoryCsvOptions();
      return;
    }
    if (this.state.historyTemplatesLoaded) return;
    try {
      const payload = await api.get("/api/ui/product/report-csv/templates");
      this.state.historyTemplates = Array.isArray(payload?.templates) ? payload.templates : [];
    } catch (error) {
      this.state.historyTemplates = [];
      this.onToast?.(`读取 CSV 模板失败：${error.message || error}`, "error");
    }
    this.state.historyTemplatesLoaded = true;
    this._renderHistoryCsvOptions();
  }

  _renderHistoryCsvOptions() {
    const select = this.elements.historyCsvTemplate;
    if (!select) return;
    const templates = this.state.historyTemplates;
    if (!templates.length) {
      select.innerHTML = '<option value="">暂无可用模板</option>';
      select.disabled = true;
      if (this.elements.historyCsvHint) {
        this.elements.historyCsvHint.textContent = this.state.historyTemplatesLoaded ? "未找到 CSV 模板" : "正在加载 CSV 模板...";
      }
      this._syncHistoryCsvButton();
      return;
    }
    if (!templates.includes(this.state.selectedHistoryTemplate)) {
      this.state.selectedHistoryTemplate = templates[0];
    }
    select.innerHTML = templates.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("");
    select.value = this.state.selectedHistoryTemplate;
    select.disabled = false;
    if (this.elements.historyCsvHint) this.elements.historyCsvHint.textContent = "按模板生成并下载当前测试记录";
    this._syncHistoryCsvButton();
  }

  _syncHistoryCsvButton() {
    const button = this.elements.historyCsvDownload;
    if (!button) return;
    button.disabled = !this.state.selectedHistoryRow || !this.state.historyTemplates.length || !this.state.selectedHistoryTemplate;
  }

  async query() {
    const button = this.elements.queryButton;
    button?.setAttribute("disabled", "disabled");
    this.elements.resultsMeta.textContent = "正在查询...";
    try {
      const rows = await api.get("/api/ui/product/flow-overview", {
        barcode: this.elements.barcode?.value || null,
        component_code: this.elements.component?.value || null,
        process_code: this.elements.process?.value || null,
        tray_code: this.elements.tray?.value || null,
        quick_search: this.elements.quick?.value?.trim() || null,
      });
      this.state.rows = Array.isArray(rows) ? rows : [];
      if (this.state.selectedBarcode && !this.state.rows.some((row) => String(row.barcode || "") === this.state.selectedBarcode)) {
        this._clearSelection();
      }
      this._renderResults();
    } catch (error) {
      this.elements.resultsMeta.textContent = "查询失败";
      this.onToast?.(`查询工件流转失败：${error.message || error}`, "error");
    } finally {
      button?.removeAttribute("disabled");
    }
  }

  async reset() {
    if (this.elements.barcode) this.elements.barcode.value = "";
    if (this.elements.component) this.elements.component.value = "";
    if (this.elements.process) this.elements.process.value = "";
    if (this.elements.tray) this.elements.tray.value = "";
    this.setQuickSearch("");
    this.onReset?.();
    this._clearSelection();
    await Promise.all([this.loadOptions(), this.loadOverview()]);
  }

  _clearSelection() {
    this.state.selectedBarcode = null;
    this.state.flowDetails = [];
    this.state.historyRows = [];
    this.state.activeStep = null;
    this.state.selectedHistoryRecordId = null;
    this.state.selectedHistoryRow = null;
    this.state.historyDetails = [];
    this.state.requestToken += 1;
    this.state.historyRequestToken += 1;
    this.state.activeDetailTab = "flow";
    this.elements.detailArea.hidden = true;
    if (this.elements.inspectorEmpty) this.elements.inspectorEmpty.hidden = false;
    if (this.elements.detailBarcode) this.elements.detailBarcode.textContent = "--";
    if (this.elements.detailCount) this.elements.detailCount.textContent = "0";
    if (this.elements.historyCount) this.elements.historyCount.textContent = "0";
    this.elements.detailTable.innerHTML = "";
    this.elements.historySteps.innerHTML = "";
    this.elements.historyTable.innerHTML = "";
    this._renderHistoryRecordDetail();
    this._activateDetailTab("flow");
  }

  _renderResults() {
    const rows = this.state.rows;
    this.elements.resultsMeta.textContent = this._hasActiveCriteria()
      ? `匹配 ${rows.length} 条`
      : "最近 50 条";
    const selectedIndex = rows.findIndex((row) => String(row.barcode || "") === String(this.state.selectedBarcode || ""));
    renderDataTable(this.elements.resultsTable, {
      columns: FLOW_COLUMNS,
      rows,
      showToolbar: false,
      selectable: true,
      selectedIndex,
      emptyText: "暂无匹配工件",
      onSelect: (_, row) => this._selectBarcode(row?.barcode),
    });
  }

  async _selectBarcode(barcode) {
    const value = String(barcode || "");
    if (!value) return;
    if (String(this.state.selectedBarcode || "") === value) {
      this._clearSelection();
      this._renderResults();
      return;
    }
    this.state.selectedBarcode = value;
    this._renderResults();
    this.elements.detailArea.hidden = false;
    if (this.elements.inspectorEmpty) this.elements.inspectorEmpty.hidden = true;
    if (this.elements.detailBarcode) this.elements.detailBarcode.textContent = value;
    if (this.elements.detailCount) this.elements.detailCount.textContent = "…";
    if (this.elements.historyCount) this.elements.historyCount.textContent = "…";
    this._activateDetailTab(this.state.activeDetailTab);
    this.elements.detailMeta.textContent = "正在加载流转明细...";
    this.elements.historyMeta.textContent = this.testReportEnabled
      ? "正在加载测试履历..."
      : "测试报告功能已关闭";
    this.elements.detailTable.innerHTML = '<div class="empty-state compact">正在加载...</div>';
    this.elements.historySteps.innerHTML = "";
    this.elements.historyTable.innerHTML = this.testReportEnabled
      ? '<div class="empty-state compact">正在加载...</div>'
      : '<div class="empty-state compact">测试报告功能已关闭，无法查看测试履历</div>';
    const token = ++this.state.requestToken;
    this.state.flowDetails = [];
    this.state.historyRows = [];
    this.state.activeStep = null;
    this.state.selectedHistoryRecordId = null;
    this.state.selectedHistoryRow = null;
    this.state.historyDetails = [];
    this._renderHistoryRecordDetail();
    const requests = [api.get("/api/ui/product/flow-details", { barcode: value })];
    if (this.testReportEnabled) {
      requests.push(api.get("/api/ui/product/report-index", { barcode: value }));
    }
    const results = await Promise.allSettled(requests);
    const detailsResult = results[0];
    const historyResult = this.testReportEnabled ? results[1] : null;
    if (token !== this.state.requestToken || this.state.selectedBarcode !== value) return;
    const errors = [];
    if (detailsResult.status === "fulfilled") {
      this.state.flowDetails = Array.isArray(detailsResult.value) ? detailsResult.value : [];
      this._renderFlowDetails();
    } else {
      this.state.flowDetails = [];
      this.elements.detailMeta.textContent = "读取流转明细失败";
      this.elements.detailTable.innerHTML = '<div class="empty-state compact">读取流转明细失败，请稍后重试</div>';
      if (this.elements.detailCount) this.elements.detailCount.textContent = "--";
      errors.push(detailsResult.reason);
    }
    if (!this.testReportEnabled) {
      this.state.historyRows = [];
      this.elements.historyMeta.textContent = "测试报告功能已关闭";
      this.elements.historySteps.innerHTML = "";
      this.elements.historyTable.innerHTML = '<div class="empty-state compact">测试报告功能已关闭，无法查看测试履历</div>';
      this._renderHistoryRecordDetail();
      if (this.elements.historyCount) this.elements.historyCount.textContent = "--";
    } else if (historyResult.status === "fulfilled") {
      this.state.historyRows = Array.isArray(historyResult.value) ? historyResult.value : [];
      this._renderHistory();
    } else {
      this.state.historyRows = [];
      this.elements.historyMeta.textContent = "读取测试履历失败";
      this.elements.historySteps.innerHTML = "";
      this.elements.historyTable.innerHTML = '<div class="empty-state compact">读取测试履历失败，请稍后重试</div>';
      this._renderHistoryRecordDetail();
      if (this.elements.historyCount) this.elements.historyCount.textContent = "--";
      errors.push(historyResult.reason);
    }
    if (errors.length) {
      const message = errors.map((error) => error?.message || error).join("；");
      this.onToast?.(`读取工件详情失败：${message}`, "error");
    }
  }

  _renderFlowDetails() {
    const details = this.state.flowDetails;
    if (this.elements.detailCount) this.elements.detailCount.textContent = String(details.length);
    this.elements.detailMeta.textContent = `${details.length} 条流转记录`;
    renderDataTable(this.elements.detailTable, {
      columns: FLOW_DETAIL_COLUMNS,
      rows: details,
      filename: `${safeBarcode(this.state.selectedBarcode)}_flow_details`,
      searchPlaceholder: "搜索流转明细...",
      emptyText: "该工件暂无流转记录",
    });
  }

  _availableSteps() {
    return sortStepNos(this.state.historyRows.map((row) => String(row.step_no || "")));
  }

  _stepLabel(stepNo) {
    const name = this.state.stepNames[String(stepNo)] || "";
    return name ? `${stepNo} - ${name}` : String(stepNo);
  }

  _renderHistory() {
    if (!this.testReportEnabled) {
      if (this.elements.historyCount) this.elements.historyCount.textContent = "--";
      this.elements.historyMeta.textContent = "测试报告功能已关闭";
      this.elements.historySteps.innerHTML = "";
      this.elements.historyTable.innerHTML = '<div class="empty-state compact">测试报告功能已关闭，无法查看测试履历</div>';
      this._renderHistoryRecordDetail();
      return;
    }
    const rows = this.state.historyRows;
    if (this.elements.historyCount) this.elements.historyCount.textContent = String(rows.length);
    this.elements.historyMeta.textContent = `${rows.length} 条测试记录`;
    const steps = this._availableSteps();
    if (!steps.length) {
      this.elements.historySteps.innerHTML = "";
      this.elements.historyTable.innerHTML = '<div class="empty-state compact">当前工件暂无测试履历数据</div>';
      this._renderHistoryRecordDetail();
      return;
    }
    if (!steps.includes(this.state.activeStep)) {
      this.state.activeStep = steps[0];
      this.state.selectedHistoryRecordId = null;
      this.state.selectedHistoryRow = null;
      this.state.historyDetails = [];
    }
    this.elements.historySteps.innerHTML = steps.map((stepNo) => `
      <button type="button" class="step-tab ${stepNo === this.state.activeStep ? "active" : ""}" data-step="${escapeHtml(stepNo)}">${escapeHtml(this._stepLabel(stepNo))}</button>`).join("");
    this.elements.historySteps.querySelectorAll("[data-step]").forEach((button) => {
      button.addEventListener("click", () => {
        this.state.activeStep = button.dataset.step;
        this.state.selectedHistoryRecordId = null;
        this.state.selectedHistoryRow = null;
        this.state.historyDetails = [];
        this._renderHistory();
      });
    });
    const stepRows = rows.filter((row) => String(row.step_no || "") === String(this.state.activeStep));
    const selectedIndex = stepRows.findIndex((row) => String(row.record_id ?? "") === String(this.state.selectedHistoryRecordId ?? ""));
    renderDataTable(this.elements.historyTable, {
      columns: REPORT_COLUMNS,
      rows: stepRows,
      showToolbar: false,
      selectable: true,
      selectedIndex,
      emptyText: "当前工序暂无测试记录",
      onSelect: (_, row) => this._selectHistoryRecord(row),
    });
    this._renderHistoryRecordDetail();
  }

  _renderHistoryRecordDetail() {
    const selected = this.state.selectedHistoryRow;
    if (!selected) {
      if (this.elements.historyRecordEmpty) this.elements.historyRecordEmpty.hidden = false;
      if (this.elements.historyRecordPanel) this.elements.historyRecordPanel.hidden = true;
      if (this.elements.historyRecordMeta) this.elements.historyRecordMeta.textContent = "";
      if (this.elements.historyOverview) this.elements.historyOverview.innerHTML = "";
      if (this.elements.historyDetailsMeta) this.elements.historyDetailsMeta.textContent = "";
      if (this.elements.historyDetails) this.elements.historyDetails.innerHTML = "";
      this._syncHistoryCsvButton();
      return;
    }
    if (this.elements.historyRecordEmpty) this.elements.historyRecordEmpty.hidden = true;
    if (this.elements.historyRecordPanel) this.elements.historyRecordPanel.hidden = false;
    if (this.elements.historyRecordMeta) {
      this.elements.historyRecordMeta.textContent = `${selected.barcode || ""} · 工序 ${selected.step_no || "-"} · 结果 ${formatResult(selected.result) || "-"}`;
    }
    if (this.elements.historyDetailsMeta) this.elements.historyDetailsMeta.textContent = selected.test_item || "";
    renderReportOverview(this.elements.historyOverview, selected);
    this._renderHistoryCsvOptions();
    renderDetailsTable(
      this.elements.historyDetails,
      this.state.historyDetails,
      `${safeBarcode(selected.barcode)}_${selected.step_no || "step"}_details`,
    );
  }

  async _selectHistoryRecord(row) {
    if (!this.testReportEnabled) return;
    if (!row || !row.record_id) return;
    this.state.selectedHistoryRecordId = row.record_id;
    this.state.selectedHistoryRow = row;
    this.state.historyDetails = [];
    this._renderHistory();
    const token = ++this.state.historyRequestToken;
    try {
      const details = await api.get("/api/ui/product/report-details", {
        record_id: row.record_id,
        step_no: row.step_no || null,
      });
      if (token !== this.state.historyRequestToken || String(this.state.selectedHistoryRecordId) !== String(row.record_id)) return;
      this.state.historyDetails = Array.isArray(details) ? details : [];
      this._renderHistory();
    } catch (error) {
      if (token !== this.state.historyRequestToken) return;
      this.onToast?.(`读取测试记录明细失败：${error.message || error}`, "error");
    }
  }

  async downloadHistoryCsv() {
    if (!this.testReportEnabled) return;
    const row = this.state.selectedHistoryRow;
    const template = this.state.selectedHistoryTemplate;
    if (!row || !template) return;
    const button = this.elements.historyCsvDownload;
    button?.setAttribute("disabled", "disabled");
    try {
      const payload = await api.get("/api/ui/product/report-csv", {
        record_id: row.record_id,
        step_no: row.step_no || null,
        template,
      });
      downloadCsvText(payload?.content || "", payload?.filename || `${safeBarcode(row.barcode)}.csv`);
      this.onToast?.("测试履历 CSV 已生成", "success");
    } catch (error) {
      this.onToast?.(`生成测试履历 CSV 失败：${error.message || error}`, "error");
    } finally {
      this._syncHistoryCsvButton();
    }
  }
}
