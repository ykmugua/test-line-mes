/** 测试报告查询：多条件筛选、报告总览、明细与模板 CSV 下载。 */
import { api } from "../shared/api.js";
import { escapeHtml } from "../shared/format.js";
import { renderDataTable } from "../shared/data-table.js";
import { REPORT_COLUMNS, downloadCsvText } from "./columns.js";
import { renderDetailsTable, renderReportOverview } from "./common.js";

function uniqueSorted(values) {
  return [...new Set(values.map((value) => String(value || "").trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b));
}

function safeBarcode(value) {
  return String(value || "report").replace(/[\\/:*?"<>|]/g, "_").trim() || "report";
}

export class ReportQueryView {
  constructor({ root, quickInput, onToast, onReset } = {}) {
    this.root = root;
    this.onToast = onToast;
    this.onReset = onReset;
    this.elements = {
      barcode: root.querySelector("#report-barcode"),
      component: root.querySelector("#report-component"),
      process: root.querySelector("#report-process"),
      fixture: root.querySelector("#report-fixture"),
      quickForm: root.querySelector("#report-quick-search-form"),
      quick: quickInput || root.querySelector("#report-quick-search"),
      inspectorEmpty: root.querySelector("#report-inspector-empty"),
      queryButton: root.querySelector("#report-query-button"),
      resetButton: root.querySelector("#report-reset-button"),
      resultsMeta: root.querySelector("#report-results-meta"),
      resultsTable: root.querySelector("#report-results-table"),
      detailCard: root.querySelector("#report-detail-card"),
      overview: root.querySelector("#report-overview"),
      csvTemplate: root.querySelector("#report-csv-template"),
      csvDownload: root.querySelector("#report-csv-download"),
      csvHint: root.querySelector("#report-csv-hint"),
      detailsTable: root.querySelector("#report-details-table"),
    };
    this.state = {
      optionsLoaded: false,
      templatesLoaded: false,
      loaded: false,
      rows: [],
      selectedRecordId: null,
      selectedRow: null,
      details: [],
      templates: [],
      selectedTemplate: "",
      requestToken: 0,
      detailsRequestToken: 0,
    };
    this._bind();
  }

  _bind() {
    this.elements.queryButton?.addEventListener("click", () => this.query());
    this.elements.resetButton?.addEventListener("click", () => this.reset());
    this.elements.quickForm?.addEventListener("submit", (event) => {
      event.preventDefault();
      this.query();
    });
    this.elements.csvTemplate?.addEventListener("change", (event) => {
      this.state.selectedTemplate = event.target.value;
      this._syncCsvButton();
    });
    this.elements.csvDownload?.addEventListener("click", () => this.downloadReportCsv());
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
      || this.elements.fixture?.value
      || String(this.elements.quick?.value || "").trim()
    );
  }

  async ensureLoaded() {
    const tasks = [];
    if (!this.state.optionsLoaded) tasks.push(this.loadOptions());
    if (!this.state.templatesLoaded) tasks.push(this.loadTemplates());
    if (tasks.length) await Promise.all(tasks);
    if (!this.state.loaded) await this.query();
  }

  async refresh() {
    if (!this.state.optionsLoaded) await this.loadOptions();
    if (!this.state.templatesLoaded) await this.loadTemplates();
    await this.query();
  }

  async loadOptions() {
    try {
      const options = await api.get("/api/ui/product/report-filter-options");
      this._populateSelect(this.elements.barcode, options.barcodes || []);
      this._populateSelect(this.elements.component, options.component_codes || []);
      this._populateSelect(this.elements.process, options.process_codes || []);
      this._populateSelect(this.elements.fixture, options.fixture_codes || []);
      this.state.optionsLoaded = true;
    } catch (error) {
      this.onToast?.(`读取测试报告筛选项失败：${error.message || error}`, "error");
    }
  }

  _populateSelect(select, values) {
    if (!select) return;
    const current = select.value;
    const items = uniqueSorted(values);
    select.innerHTML = '<option value="">全部</option>' + items.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
    if (items.includes(current)) select.value = current;
  }

  async loadTemplates() {
    try {
      const payload = await api.get("/api/ui/product/report-csv/templates");
      this.state.templates = Array.isArray(payload?.templates) ? payload.templates : [];
    } catch (error) {
      this.state.templates = [];
      this.onToast?.(`读取 CSV 模板失败：${error.message || error}`, "error");
    }
    this.state.templatesLoaded = true;
    this._renderCsvOptions();
  }

  _renderCsvOptions() {
    const select = this.elements.csvTemplate;
    if (!select) return;
    if (!this.state.templates.length) {
      select.innerHTML = '<option value="">未找到 CSV 模板</option>';
      select.disabled = true;
      if (this.elements.csvHint) this.elements.csvHint.textContent = "请先将 CSV 模板放入配置的模板目录";
      this._syncCsvButton();
      return;
    }
    if (!this.state.templates.includes(this.state.selectedTemplate)) {
      this.state.selectedTemplate = this.state.templates[0];
    }
    select.innerHTML = this.state.templates.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("");
    select.value = this.state.selectedTemplate;
    select.disabled = false;
    if (this.elements.csvHint) this.elements.csvHint.textContent = "按模板生成并下载当前测试报告";
    this._syncCsvButton();
  }

  _syncCsvButton() {
    const button = this.elements.csvDownload;
    if (!button) return;
    button.disabled = !this.state.selectedRow || !this.state.templates.length || !this.state.selectedTemplate;
  }

  async query() {
    const button = this.elements.queryButton;
    button?.setAttribute("disabled", "disabled");
    this.elements.resultsMeta.textContent = "正在查询...";
    try {
      const rows = await api.get("/api/ui/product/report-query", {
        barcode: this.elements.barcode?.value || null,
        component_code: this.elements.component?.value || null,
        process_code: this.elements.process?.value || null,
        fixture_code: this.elements.fixture?.value || null,
        quick_search: this.elements.quick?.value?.trim() || null,
      });
      this.state.rows = Array.isArray(rows) ? rows : [];
      this.state.loaded = true;
      this._clearSelection();
      this._renderResults();
    } catch (error) {
      this.elements.resultsMeta.textContent = "查询失败";
      this.onToast?.(`查询测试报告失败：${error.message || error}`, "error");
    } finally {
      button?.removeAttribute("disabled");
    }
  }

  async reset() {
    for (const select of [this.elements.barcode, this.elements.component, this.elements.process, this.elements.fixture]) {
      if (select) select.value = "";
    }
    this.setQuickSearch("");
    this.onReset?.();
    await this.query();
  }

  _clearSelection() {
    this.state.selectedRecordId = null;
    this.state.selectedRow = null;
    this.state.details = [];
    this.elements.detailCard.hidden = true;
    if (this.elements.inspectorEmpty) this.elements.inspectorEmpty.hidden = false;
    this._syncCsvButton();
  }

  _renderResults() {
    const rows = this.state.rows;
    this.elements.resultsMeta.textContent = this._hasActiveCriteria()
      ? `匹配 ${rows.length} 条`
      : "最近 50 条";
    const selectedIndex = rows.findIndex((row) => String(row.record_id ?? "") === String(this.state.selectedRecordId ?? ""));
    renderDataTable(this.elements.resultsTable, {
      columns: REPORT_COLUMNS,
      rows,
      showToolbar: false,
      selectable: true,
      selectedIndex,
      emptyText: "暂无匹配测试报告",
      onSelect: (_, row) => this._selectReport(row),
    });
  }

  async _selectReport(row) {
    if (!row) return;
    if (String(this.state.selectedRecordId ?? "") === String(row.record_id ?? "")) {
      this._clearSelection();
      this._renderResults();
      return;
    }
    this.state.selectedRecordId = row.record_id;
    this.state.selectedRow = row;
    this.state.details = [];
    this._renderResults();
    this.elements.detailCard.hidden = false;
    if (this.elements.inspectorEmpty) this.elements.inspectorEmpty.hidden = true;
    renderReportOverview(this.elements.overview, row);
    this.elements.detailsTable.innerHTML = '<div class="empty-state compact">正在加载测试记录明细...</div>';
    this._syncCsvButton();
    const token = ++this.state.detailsRequestToken;
    try {
      const details = await api.get("/api/ui/product/report-details", {
        record_id: row.record_id,
        step_no: row.step_no || null,
      });
      if (token !== this.state.detailsRequestToken || String(this.state.selectedRecordId) !== String(row.record_id)) return;
      this.state.details = Array.isArray(details) ? details : [];
      renderDetailsTable(
        this.elements.detailsTable,
        this.state.details,
        `${safeBarcode(row.barcode)}_${row.step_no || "report"}_details`,
      );
    } catch (error) {
      if (token !== this.state.detailsRequestToken) return;
      this.elements.detailsTable.innerHTML = `<div class="empty-state compact">读取明细失败：${escapeHtml(error.message || error)}</div>`;
    }
  }

  async downloadReportCsv() {
    const row = this.state.selectedRow;
    const template = this.state.selectedTemplate;
    if (!row || !template) return;
    const button = this.elements.csvDownload;
    button?.setAttribute("disabled", "disabled");
    try {
      const payload = await api.get("/api/ui/product/report-csv", {
        record_id: row.record_id,
        step_no: row.step_no || null,
        template,
      });
      downloadCsvText(payload?.content || "", payload?.filename || `${safeBarcode(row.barcode)}.csv`);
      this.onToast?.("测试报告 CSV 已生成", "success");
    } catch (error) {
      this.onToast?.(`生成测试报告 CSV 失败：${error.message || error}`, "error");
    } finally {
      this._syncCsvButton();
    }
  }
}
