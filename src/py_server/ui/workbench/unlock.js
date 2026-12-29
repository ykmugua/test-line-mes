/** 工位操作台：扫码解锁与已锁定工件台账。 */
import { api } from "../shared/api.js";
import { escapeHtml } from "../shared/format.js";
import { confirmDialog } from "../shared/modal.js";
import {
  canOperate,
  chunkList,
  cleanText,
  currentOperator,
  displaySlot,
  displayTray,
  displayValue,
  formatTimestamp,
  setAlert,
  toBool,
} from "./workbench-shared.js";

const LOCKED_HEADERS = [
  "", "条码", "产品型号", "工艺", "载具号", "仓位", "当前工序",
  "下一工序", "最近设备", "锁定原因", "锁定时间", "更新时间",
];

export class UnlockView {
  constructor({ root, app }) {
    this.root = root;
    this.app = app;
    this.masterSteps = [];
    this.rows = [];
    this.loaded = false;
    this.loading = false;
    this.stale = true;
    this.busy = false;
    this.selected = new Set();
    this.error = "";
    this.message = "";
    this.lockedError = "";

    this.elements = {
      scanForm: root.querySelector("#unlock-scan-form"),
      scanInput: root.querySelector("#unlock-scan"),
      targetStep: root.querySelector("#unlock-target-step"),
      scanSubmit: root.querySelector("#unlock-scan-submit"),
      errorEl: root.querySelector("#unlock-error"),
      successEl: root.querySelector("#unlock-success"),
      meta: root.querySelector("#locked-meta"),
      selectionHint: root.querySelector("#unlock-selection-hint"),
      selectedButton: root.querySelector("#unlock-selected-button"),
      selectAllButton: root.querySelector("#unlock-select-all"),
      lockedErrorEl: root.querySelector("#locked-error"),
      lockedTable: root.querySelector("#locked-table"),
    };

    this._bind();
    this.render();
  }

  _bind() {
    this.elements.scanForm?.addEventListener("submit", (event) => {
      event.preventDefault();
      void this._scanUnlock();
    });
    this.elements.selectedButton?.addEventListener("click", () => {
      void this._unlockSelected();
    });
    this.elements.selectAllButton?.addEventListener("click", () => {
      this._toggleSelectAll();
    });
    this.elements.lockedTable?.addEventListener("change", (event) => {
      const checkbox = event.target.closest("[data-locked-select]");
      if (!checkbox) return;
      this._setSelected(checkbox.dataset.lockedSelect, checkbox.checked, checkbox.closest("tr"));
    });
    this.elements.lockedTable?.addEventListener("click", (event) => {
      if (!canOperate() || this.busy) return;
      if (event.target.closest("input, button, a, select, textarea, label")) return;
      const row = event.target.closest("tr[data-barcode]");
      if (!row) return;
      const barcode = row.dataset.barcode;
      const next = !this.selected.has(barcode);
      this._setSelected(barcode, next, row);
    });
    this.elements.lockedTable?.addEventListener("keydown", (event) => {
      if (!canOperate() || this.busy) return;
      const row = event.target.closest?.("tr[data-barcode]");
      if (!row || event.target !== row || !["Enter", " "].includes(event.key)) return;
      event.preventDefault();
      this._setSelected(row.dataset.barcode, !this.selected.has(row.dataset.barcode), row);
    });
  }

  setMaster(master) {
    const current = this.elements.targetStep?.value || "";
    this.masterSteps = (Array.isArray(master?.steps) ? master.steps : []).filter(
      (step) => toBool(step.enabled, true) && cleanText(step.step_no),
    );
    if (this.elements.targetStep) {
      const options = ['<option value="">保持当前工序</option>'];
      for (const step of this.masterSteps) {
        const code = cleanText(step.step_no);
        const name = cleanText(step.step_name);
        const label = name ? `${code} ${name}` : code;
        options.push(`<option value="${escapeHtml(code)}">${escapeHtml(label)}</option>`);
      }
      this.elements.targetStep.innerHTML = options.join("");
      this.elements.targetStep.value = this.masterSteps.some((step) => cleanText(step.step_no) === current)
        ? current
        : "";
    }
    this.render();
  }

  invalidate() {
    this.stale = true;
  }

  async activate() {
    if (!this.loaded || this.stale) await this.load();
    else this.render();
    if (canOperate()) this._focusScan();
  }

  async load() {
    if (this.loading) return;
    this.loading = true;
    this.lockedError = "";
    if (!this.loaded) this.render();
    try {
      const rows = await api.get("/api/ui/workpieces/locked");
      this.rows = Array.isArray(rows) ? rows : [];
      this.loaded = true;
      this.stale = false;
      const valid = new Set(this.rows.map((row) => cleanText(row.barcode || row.workpiece)).filter(Boolean));
      for (const barcode of [...this.selected]) {
        if (!valid.has(barcode)) this.selected.delete(barcode);
      }
    } catch (error) {
      this.lockedError = `读取已锁定工件失败：${error.message || error}`;
    } finally {
      this.loading = false;
      this.render();
    }
  }

  _selectedRows() {
    return this.rows.filter((row) => this.selected.has(cleanText(row.barcode || row.workpiece)));
  }

  _setSelected(barcode, checked, row = null) {
    const value = cleanText(barcode);
    if (!value) return;
    if (checked) this.selected.add(value);
    else this.selected.delete(value);
    const tr = row || this.elements.lockedTable?.querySelector(`tr[data-barcode="${CSS.escape(value)}"]`);
    if (tr) {
      tr.classList.toggle("is-selected", checked);
      tr.setAttribute("aria-selected", String(checked));
      const checkbox = tr.querySelector("[data-locked-select]");
      if (checkbox) checkbox.checked = checked;
    }
    this._syncSelectionControls();
  }

  _syncSelectionControls() {
    const count = this.selected.size;
    const button = this.elements.selectedButton;
    const selectAll = this.elements.selectAllButton;
    const hint = this.elements.selectionHint;
    if (hint) {
      if (!canOperate()) hint.textContent = "当前为只读模式";
      else if (this.busy) hint.textContent = "正在处理解锁请求...";
      else if (this.loading) hint.textContent = "正在加载已锁定工件...";
      else if (count) hint.textContent = `已选择 ${count} 个工件`;
      else hint.textContent = "请选择要解锁的工件";
    }
    if (button) {
      button.disabled = !canOperate() || this.busy || this.loading || count === 0;
      button.textContent = this.busy ? "解锁中..." : count ? `解锁选中工件（${count}）` : "解锁选中工件";
    }
    if (selectAll) {
      const allSelected = this.rows.length > 0 && count >= this.rows.length;
      selectAll.textContent = allSelected ? "取消全选" : "全选";
      selectAll.disabled = !canOperate() || this.busy || this.loading || !this.rows.length;
    }
  }

  _updateLockedRowSelection() {
    const tbody = this.elements.lockedTable?.querySelector("tbody");
    if (!tbody) return;
    for (const tr of tbody.querySelectorAll("tr[data-barcode]")) {
      const selected = this.selected.has(tr.dataset.barcode);
      tr.classList.toggle("is-selected", selected);
      tr.setAttribute("aria-selected", String(selected));
      const checkbox = tr.querySelector("[data-locked-select]");
      if (checkbox) checkbox.checked = selected;
    }
  }

  _toggleSelectAll() {
    if (!canOperate() || this.busy || !this.rows.length) return;
    if (this.selected.size >= this.rows.length) {
      this.selected.clear();
    } else {
      this.selected = new Set(
        this.rows.map((row) => cleanText(row.barcode || row.workpiece)).filter(Boolean),
      );
    }
    this._updateLockedRowSelection();
    this._syncSelectionControls();
  }

  _targetSelection() {
    const select = this.elements.targetStep;
    const targetStep = cleanText(select?.value) || null;
    const targetLabel = targetStep ? cleanText(select?.selectedOptions?.[0]?.textContent) || targetStep : "保持当前工序";
    return { targetStep, targetLabel };
  }

  _focusScan() {
    if (!canOperate() || this.busy) return;
    window.requestAnimationFrame(() => {
      const input = this.elements.scanInput;
      if (!input || input.disabled) return;
      input.focus({ preventScroll: true });
      input.select();
    });
  }

  syncPermissions() {
    if (!canOperate()) this.selected.clear();
    this.render();
  }
  render() {
    const editable = canOperate();
    if (this.elements.scanInput) this.elements.scanInput.disabled = !editable || this.busy;
    if (this.elements.targetStep) this.elements.targetStep.disabled = !editable || this.busy;
    if (this.elements.scanSubmit) this.elements.scanSubmit.disabled = !editable || this.busy;

    setAlert(this.elements.errorEl, this.error, "error");
    setAlert(this.elements.successEl, this.message, "success");
    setAlert(this.elements.lockedErrorEl, this.lockedError, "error");

    if (this.elements.meta) {
      if (!this.rows.length && this.loading) this.elements.meta.textContent = "加载中...";
      else if (this.rows.length) this.elements.meta.textContent = `共 ${this.rows.length} 个已锁定工件`;
      else if (this.lockedError) this.elements.meta.textContent = "读取失败";
      else if (this.loaded) this.elements.meta.textContent = "当前没有已锁定工件";
      else this.elements.meta.textContent = "等待加载已锁定工件";
    }

    this._syncSelectionControls();
    this._renderLockedTable();
  }

  _renderLockedTable() {
    const host = this.elements.lockedTable;
    if (!host) return;
    const headers = LOCKED_HEADERS;
    let body = "";

    if (this.rows.length) {
      const editable = canOperate();
      body = this.rows.map((row) => {
        const barcode = cleanText(row.barcode || row.workpiece);
        const selected = this.selected.has(barcode);
        const checkboxDisabled = !editable || this.busy;
        return `<tr data-barcode="${escapeHtml(barcode)}" class="${selected ? "is-selected" : ""}" tabindex="0" aria-selected="${selected}">
          <td class="wb-check-cell"><input type="checkbox" data-locked-select="${escapeHtml(barcode)}" ${selected ? "checked" : ""} ${checkboxDisabled ? "disabled" : ""} aria-label="选择工件 ${escapeHtml(barcode)}"></td>
          <td><code class="wb-code">${escapeHtml(barcode)}</code></td>
          <td>${escapeHtml(displayValue(row.componentcode || row.product))}</td>
          <td>${escapeHtml(displayValue(row.process_code))}</td>
          <td>${escapeHtml(displayTray(row.traycode))}</td>
          <td>${escapeHtml(displaySlot(row.tray_slot))}</td>
          <td>${escapeHtml(displayValue(row.current_step))}</td>
          <td>${escapeHtml(displayValue(row.next_step))}</td>
          <td>${escapeHtml(displayValue(row.last_report_device || row.current_device))}</td>
          <td>${escapeHtml(displayValue(row.last_report_note || row.lock_reason))}</td>
          <td>${escapeHtml(formatTimestamp(row.locked_at))}</td>
          <td>${escapeHtml(formatTimestamp(row.updated_at))}</td>
        </tr>`;
      }).join("");
    } else {
      let message = "切换到当前视图后加载已锁定工件";
      if (this.loading) message = "正在加载已锁定工件...";
      else if (this.lockedError) message = "读取失败，请刷新重试";
      else if (this.loaded) message = "暂无已锁定工件";
      body = `<tr class="wb-empty-row"><td colspan="${headers.length}"><span class="wb-empty-cell">${escapeHtml(message)}</span></td></tr>`;
    }

    host.innerHTML = `<div class="table-scroll wb-table-scroll">
      <table class="data-table wb-table wb-table--locked">
        <thead><tr>${headers.map((label) => `<th>${label}</th>`).join("")}</tr></thead>
        <tbody>${body}</tbody>
      </table>
    </div>`;
  }

  async _checkLockedStatus(barcode) {
    try {
      const rows = await api.get("/api/ui/workpieces/locked");
      const locked = (Array.isArray(rows) ? rows : []).some(
        (item) => cleanText(item.workpiece) === barcode || cleanText(item.barcode) === barcode,
      );
      if (locked) return { locked: true };
    } catch (error) {
      return { locked: false, error: `检查工件锁定状态失败：${error.message || error}` };
    }
    try {
      const rows = await api.get("/api/ui/product/flow-overview", { barcode });
      const locked = (Array.isArray(rows) ? rows : []).some(
        (row) => cleanText(row.barcode) === barcode && cleanText(row.board_status).toLowerCase() === "lock",
      );
      return { locked };
    } catch (error) {
      return { locked: false, error: `检查工件锁定状态失败：${error.message || error}` };
    }
  }

  async _scanUnlock() {
    if (!canOperate() || this.busy) return;
    const barcode = cleanText(this.elements.scanInput?.value);
    if (!barcode) return;
    const { targetStep, targetLabel } = this._targetSelection();
    if (this.elements.scanInput) this.elements.scanInput.value = "";
    this.error = "";
    this.message = "";
    this.busy = true;
    this.render();

    const operator = currentOperator();
    if (!operator) {
      this.busy = false;
      this.error = "侧边栏操作员不能为空";
      this.render();
      this._focusScan();
      return;
    }

    const check = await this._checkLockedStatus(barcode);
    if (check.error) {
      this.busy = false;
      this.error = check.error;
      this.render();
      this._focusScan();
      return;
    }
    if (!check.locked) {
      this.busy = false;
      this.error = `工件条码 ${barcode} 当前未锁定`;
      this.render();
      this._focusScan();
      return;
    }

    const confirmed = await confirmDialog({
      title: "确认工件解锁",
      message: `确定解锁工件 ${barcode} 吗？\n解锁后所在工序：${targetLabel}\n解锁原因：工位操作台扫码解锁`,
      confirmLabel: "确认解锁",
    });
    if (!confirmed) {
      this.busy = false;
      this.render();
      this._focusScan();
      return;
    }

    try {
      await api.post("/api/ui/unlock", {
        workpiece: barcode,
        operator,
        reason: "工位操作台扫码解锁",
        target_step: targetStep,
        confirmed: true,
      });
      this.busy = false;
      this.error = "";
      this.message = `工件 ${barcode} 已解锁；可重新判定放行。`;
      this.app.markActiveStale?.();
      await this.load();
      this.app.notify?.(this.message, "success");
      this._focusScan();
    } catch (error) {
      this.busy = false;
      this.message = "";
      this.error = `工件解锁失败：${error.message || error}`;
      this.render();
      this._focusScan();
    }
  }

  async _unlockSelected() {
    if (!canOperate() || this.busy) return;
    const selectedRows = this._selectedRows();
    if (!selectedRows.length) return;
    const { targetStep, targetLabel } = this._targetSelection();
    const confirmed = await confirmDialog({
      title: "确认解锁选中工件",
      message: `确定解锁选中的 ${selectedRows.length} 个工件吗？\n解锁后所在工序：${targetLabel}\n解锁原因：工位操作台列表解锁`,
      confirmLabel: "确认解锁",
    });
    if (!confirmed) return;

    const operator = currentOperator();
    if (!operator) {
      this.error = "侧边栏操作员不能为空";
      this.render();
      return;
    }

    this.busy = true;
    this.error = "";
    this.message = "";
    this.render();
    const workpieces = selectedRows
      .map((row) => cleanText(row.barcode || row.workpiece))
      .filter(Boolean);
    const results = [];
    const failures = [];
    const total = workpieces.length;
    let completed = 0;
    const progressHint = this.elements.selectionHint;
    for (const chunk of chunkList(workpieces)) {
      try {
        const result = await api.post("/api/ui/unlock/batch", {
          workpieces: chunk,
          operator,
          reason: "工位操作台列表解锁",
          target_step: targetStep,
          confirmed: true,
        });
        const items = Array.isArray(result?.results) ? result.results : [];
        for (const item of items) {
          if (item.ok) results.push(item);
          else failures.push(`${item.key}: ${item.error}`);
        }
      } catch (error) {
        for (const barcode of chunk) failures.push(`${barcode}: ${error.message || error}`);
      }
      completed += chunk.length;
      if (progressHint) progressHint.textContent = `解锁中... 已完成 ${completed} / ${total}`;
    }
    const unlockedCount = results.length;
    this.busy = false;
    this.selected.clear();
    this.app.markActiveStale?.();
    this.error = failures.length ? `部分工件解锁失败：${failures.join("；")}` : "";
    this.message = unlockedCount ? `已解锁 ${unlockedCount} 个工件` : "";
    await this.load();
    if (this.message) this.app.notify?.(this.message, "success");
    if (this.error) this.app.notify?.(this.error, "error");
    this.render();
    this._focusScan();
  }
}
