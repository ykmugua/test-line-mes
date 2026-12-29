/** 工位操作台：在制工件与载具视图。 */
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
  isMissingTray,
  setAlert,
} from "./workbench-shared.js";

function boardStatusLabel(value) {
  const status = cleanText(value).toLowerCase();
  if (status === "normal") return "正常";
  if (status === "lock") return "锁定";
  if (status === "final") return "最终";
  return cleanText(value) || "—";
}

function emptyTableRow(message, colspan) {
  return `<tr class="wb-empty-row"><td colspan="${Math.max(1, colspan)}"><span class="wb-empty-cell">${escapeHtml(message)}</span></td></tr>`;
}

function aggregateTrays(rows) {
  const grouped = new Map();
  for (const row of rows || []) {
    if (isMissingTray(row.traycode)) continue;
    const traycode = cleanText(row.traycode);
    if (!traycode) continue;
    if (!grouped.has(traycode)) grouped.set(traycode, []);
    grouped.get(traycode).push(row);
  }
  return [...grouped.entries()].map(([traycode, items]) => ({
    traycode,
    count: items.length,
    barcodes: items.map((item) => cleanText(item.barcode)).filter(Boolean).join("、"),
    steps: [...new Set(items.map((item) => cleanText(item.current_step)).filter(Boolean))].join("、"),
  }));
}

export class ActiveView {
  constructor({ root, app }) {
    this.root = root;
    this.app = app;
    this.rows = [];
    this.loaded = false;
    this.loading = false;
    this.stale = true;
    this.busy = false;
    this.error = "";
    const savedView = sessionStorage.getItem("mes_workbench_active_view");
    this.view = savedView === "tray" ? "tray" : "workpiece";
    this.productFilter = "all";
    this.trayFilter = "all";
    this.selected = new Set();
    this.selectedTrays = new Set();

    this.elements = {
      meta: root.querySelector("#active-meta"),
      filterRow: root.querySelector("#active-filter-row"),
      viewButtons: [...root.querySelectorAll("[data-active-view]")],
      productFilter: root.querySelector("#active-product-filter"),
      trayFilter: root.querySelector("#active-tray-filter"),
      actionBar: root.querySelector("#active-action-bar"),
      selectionHint: root.querySelector("#active-selection-hint"),
      selectAllButton: root.querySelector("#workpiece-select-all"),
      actionButton: root.querySelector("#workpiece-action-button"),
      errorEl: root.querySelector("#active-error"),
      tableHost: root.querySelector("#active-table"),
    };

    this._bind();
    this.render();
  }

  _bind() {
    this.elements.viewButtons.forEach((button) => {
      button.addEventListener("click", () => {
        const next = button.dataset.activeView === "tray" ? "tray" : "workpiece";
        this.view = next;
        sessionStorage.setItem("mes_workbench_active_view", next);
        this.render();
      });
    });
    this.elements.productFilter?.addEventListener("change", () => {
      this.productFilter = this.elements.productFilter.value || "all";
      this._clearSelection();
      this.render();
    });
    this.elements.trayFilter?.addEventListener("change", () => {
      this.trayFilter = this.elements.trayFilter.value || "all";
      this._clearSelection();
      this.render();
    });
    this.elements.selectAllButton?.addEventListener("click", () => {
      this._toggleSelectAll();
    });
    this.elements.actionButton?.addEventListener("click", () => {
      void this._performSelectedAction();
    });
    this.elements.tableHost?.addEventListener("change", (event) => {
      const workpieceCheckbox = event.target.closest("[data-active-select]");
      if (workpieceCheckbox) {
        this._toggleSelection(workpieceCheckbox.dataset.activeSelect, workpieceCheckbox.checked);
        return;
      }
      const trayCheckbox = event.target.closest("[data-active-tray-select]");
      if (trayCheckbox) {
        this._toggleTraySelection(trayCheckbox.dataset.activeTraySelect, trayCheckbox.checked);
      }
    });
    this.elements.tableHost?.addEventListener("click", (event) => {
      if (event.target.closest("button, a, input, select, textarea, label")) return;
      const barcodeRow = event.target.closest("tr[data-barcode]");
      if (barcodeRow) {
        this._toggleSelection(barcodeRow.dataset.barcode);
        return;
      }
      const trayRow = event.target.closest("tr[data-traycode]");
      if (trayRow) this._toggleTraySelection(trayRow.dataset.traycode);
    });
    this.elements.tableHost?.addEventListener("keydown", (event) => {
      const row = event.target.closest?.("tr[data-barcode], tr[data-traycode]");
      if (!row || event.target !== row || !["Enter", " "].includes(event.key)) return;
      event.preventDefault();
      if (row.dataset.barcode !== undefined) this._toggleSelection(row.dataset.barcode);
      else this._toggleTraySelection(row.dataset.traycode);
    });
  }

  invalidate() {
    this.stale = true;
  }

  async activate() {
    if (!this.loaded || this.stale) await this.load();
    else this.render();
  }

  async load() {
    if (this.loading) return;
    this.loading = true;
    this.error = "";
    if (!this.loaded) {
      this.render();
    }
    try {
      const rows = await api.get("/api/ui/product/active-products");
      this.rows = Array.isArray(rows) ? rows : [];
      this.loaded = true;
      this.stale = false;
      this._pruneState();
    } catch (error) {
      this.error = `读取在制与载具失败：${error.message || error}`;
    } finally {
      this.loading = false;
      this.render();
    }
  }

  _pruneState() {
    const products = new Set(this.rows.map((row) => cleanText(row.componentcode)).filter(Boolean));
    if (this.productFilter !== "all" && !products.has(this.productFilter)) this.productFilter = "all";
    const trays = new Set(
      this.rows
        .map((row) => displayTray(row.traycode))
        .filter((value) => value !== "/"),
    );
    if (this.trayFilter !== "all" && !trays.has(this.trayFilter)) this.trayFilter = "all";
    this._pruneSelection(this._filteredRows());
  }

  _clearSelection() {
    this.selected.clear();
    this.selectedTrays.clear();
  }

  _pruneSelection(filteredRows) {
    if (this.view === "tray") {
      const trayCodes = new Set(aggregateTrays(filteredRows).map((tray) => tray.traycode));
      for (const traycode of [...this.selectedTrays]) {
        if (!trayCodes.has(traycode)) this.selectedTrays.delete(traycode);
      }
      return;
    }
    const barcodes = new Set(filteredRows.map((row) => cleanText(row.barcode)).filter(Boolean));
    for (const barcode of [...this.selected]) {
      if (!barcodes.has(barcode)) this.selected.delete(barcode);
    }
  }

  _syncFilterOptions() {
    const products = [...new Set(this.rows.map((row) => cleanText(row.componentcode)).filter(Boolean))].sort();
    const trays = [...new Set(
      this.rows
        .map((row) => displayTray(row.traycode))
        .filter((value) => value !== "/"),
    )].sort();
    if (this.elements.productFilter) {
      const select = this.elements.productFilter;
      select.innerHTML = [
        '<option value="all">全部</option>',
        ...products.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`),
      ].join("");
      select.value = products.includes(this.productFilter) ? this.productFilter : "all";
      this.productFilter = select.value;
      select.disabled = this.loading || !this.rows.length;
    }
    if (this.elements.trayFilter) {
      const select = this.elements.trayFilter;
      select.innerHTML = [
        '<option value="all">全部</option>',
        ...trays.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`),
      ].join("");
      select.value = trays.includes(this.trayFilter) ? this.trayFilter : "all";
      this.trayFilter = select.value;
      select.disabled = this.loading || !this.rows.length;
    }
  }

  _filteredRows() {
    return this.rows.filter((row) => {
      if (this.productFilter !== "all" && cleanText(row.componentcode) !== this.productFilter) return false;
      if (this.trayFilter !== "all" && displayTray(row.traycode) !== this.trayFilter) return false;
      return true;
    });
  }

  _updateWorkpieceRowSelection() {
    const tbody = this.elements.tableHost?.querySelector("tbody");
    if (!tbody) return;
    for (const tr of tbody.querySelectorAll("tr[data-barcode]")) {
      const selected = this.selected.has(tr.dataset.barcode);
      tr.classList.toggle("is-selected", selected);
      tr.setAttribute("aria-selected", String(selected));
      const checkbox = tr.querySelector("[data-active-select]");
      if (checkbox) checkbox.checked = selected;
    }
  }

  _updateTrayRowSelection() {
    const tbody = this.elements.tableHost?.querySelector("tbody");
    if (!tbody) return;
    for (const tr of tbody.querySelectorAll("tr[data-traycode]")) {
      const selected = this.selectedTrays.has(tr.dataset.traycode);
      tr.classList.toggle("is-selected", selected);
      tr.setAttribute("aria-selected", String(selected));
      const checkbox = tr.querySelector("[data-active-tray-select]");
      if (checkbox) checkbox.checked = selected;
    }
  }

  _toggleSelection(barcode, checked = null) {
    if (!canOperate() || this.busy) return;
    const value = cleanText(barcode);
    if (!value) return;
    const next = checked === null ? !this.selected.has(value) : Boolean(checked);
    if (next) this.selected.add(value);
    else this.selected.delete(value);
    this._updateWorkpieceRowSelection();
    this._syncActionControls(this._filteredRows());
  }

  _toggleTraySelection(traycode, checked = null) {
    if (!canOperate() || this.busy) return;
    const value = cleanText(traycode);
    if (!value) return;
    const next = checked === null ? !this.selectedTrays.has(value) : Boolean(checked);
    if (next) this.selectedTrays.add(value);
    else this.selectedTrays.delete(value);
    this._updateTrayRowSelection();
    this._syncActionControls(this._filteredRows());
  }

  _toggleSelectAll() {
    if (!canOperate() || this.busy) return;
    const filtered = this._filteredRows();
    if (this.view === "tray") {
      const trays = aggregateTrays(filtered);
      const allSelected = trays.length > 0 && trays.every((tray) => this.selectedTrays.has(tray.traycode));
      this.selectedTrays = allSelected ? new Set() : new Set(trays.map((tray) => tray.traycode));
      this._updateTrayRowSelection();
    } else {
      const allSelected = filtered.length > 0
        && filtered.every((row) => this.selected.has(cleanText(row.barcode)));
      this.selected = allSelected
        ? new Set()
        : new Set(filtered.map((row) => cleanText(row.barcode)).filter(Boolean));
      this._updateWorkpieceRowSelection();
    }
    this._syncActionControls(filtered);
  }

  render() {
    const priorScroll = this.elements.tableHost?.querySelector(".wb-table-scroll");
    const priorScrollTop = priorScroll?.scrollTop || 0;
    const priorScrollLeft = priorScroll?.scrollLeft || 0;
    setAlert(this.elements.errorEl, this.error, "error");
    this.elements.viewButtons.forEach((button) => {
      const active = button.dataset.activeView === this.view;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });

    if (this.elements.filterRow) this.elements.filterRow.hidden = false;
    this._syncFilterOptions();

    const isTrayView = this.view === "tray";

    let filtered = [];
    let emptyMessage = "";
    let metaText = "";
    if (this.loading && !this.rows.length) {
      metaText = "加载中...";
      emptyMessage = "正在加载在制数据...";
    } else if (!this.rows.length) {
      if (this.error) {
        metaText = "读取失败";
        emptyMessage = "读取失败，请刷新重试";
      } else if (this.loaded) {
        metaText = "当前没有在制工件";
        emptyMessage = isTrayView ? "暂无已绑定载具" : "当前没有在制工件";
      } else {
        metaText = "等待加载在制数据";
        emptyMessage = "切换到当前视图后加载在制数据";
      }
    } else {
      filtered = this._filteredRows();
      this._pruneSelection(filtered);
      metaText = filtered.length === this.rows.length
        ? `共 ${this.rows.length} 条在制工件`
        : `显示 ${filtered.length} / ${this.rows.length} 条在制工件`;
      if (isTrayView) {
        if (!aggregateTrays(filtered).length) {
          emptyMessage = this.productFilter !== "all" || this.trayFilter !== "all"
            ? "当前筛选条件下没有已绑定载具"
            : "暂无已绑定载具";
        }
      } else if (!filtered.length) {
        emptyMessage = "当前筛选条件下没有在制工件";
      }
    }

    if (this.elements.meta) this.elements.meta.textContent = metaText;
    this._syncActionControls(filtered);
    if (isTrayView) {
      this._renderTrayTable(filtered, emptyMessage);
    } else {
      this._renderWorkpieceTable(filtered, emptyMessage);
    }
    this._restoreTableScroll(priorScrollTop, priorScrollLeft);
  }

  _restoreTableScroll(scrollTop, scrollLeft) {
    const next = this.elements.tableHost?.querySelector(".wb-table-scroll");
    if (!next) return;
    next.scrollTop = scrollTop;
    next.scrollLeft = scrollLeft;
  }
  _renderWorkpieceTable(filtered, emptyMessage = "") {
    const host = this.elements.tableHost;
    if (!host) return;
    const editable = canOperate();
    const headers = [
      "", "工件条码", "产品型号", "工艺", "载具号", "仓位", "状态",
      "当前工序", "下一工序", "最近设备", "最近说明", "更新时间",
    ];
    const isEmpty = !filtered.length;
    const rows = !isEmpty
      ? filtered.map((row) => {
        const barcode = cleanText(row.barcode);
        const selected = this.selected.has(barcode);
        const checkboxDisabled = !editable || this.busy;
        return `<tr data-barcode="${escapeHtml(barcode)}" class="${selected ? "is-selected" : ""}" tabindex="0" role="button" aria-selected="${selected}">
          <td class="wb-check-cell"><input type="checkbox" data-active-select="${escapeHtml(barcode)}" ${selected ? "checked" : ""} ${checkboxDisabled ? "disabled" : ""} aria-label="选择工件 ${escapeHtml(barcode)}"></td>
          <td><code class="wb-code">${escapeHtml(barcode)}</code></td>
          <td>${escapeHtml(displayValue(row.componentcode))}</td>
          <td>${escapeHtml(displayValue(row.process_code))}</td>
          <td>${escapeHtml(displayTray(row.traycode))}</td>
          <td>${escapeHtml(displaySlot(row.tray_slot))}</td>
          <td>${escapeHtml(boardStatusLabel(row.board_status))}</td>
          <td>${escapeHtml(displayValue(row.current_step))}</td>
          <td>${escapeHtml(displayValue(row.next_step))}</td>
          <td>${escapeHtml(displayValue(row.last_report_device))}</td>
          <td>${escapeHtml(displayValue(row.last_report_note))}</td>
          <td>${escapeHtml(formatTimestamp(row.updated_at))}</td>
        </tr>`;
      }).join("")
      : emptyTableRow(emptyMessage || "当前没有在制工件", headers.length);
    host.innerHTML = `<div class="table-scroll wb-table-scroll">
      <table class="data-table wb-table wb-table--workpiece${isEmpty ? " wb-table--empty" : ""}">
        <thead><tr>${headers.map((label) => `<th>${label}</th>`).join("")}</tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
  }

  _syncActionControls(filtered) {
    const button = this.elements.actionButton;
    const hint = this.elements.selectionHint;
    const selectAll = this.elements.selectAllButton;
    const editable = canOperate();
    let text = "请选择要解绑或下线的工件";
    let label = "解绑/下线选中工件";
    let disabled = true;
    let selectAllLabel = "全选";
    let selectAllDisabled = true;
    if (this.view === "tray") {
      const trays = aggregateTrays(filtered);
      const count = this.selectedTrays.size;
      const allSelected = trays.length > 0 && trays.every((tray) => this.selectedTrays.has(tray.traycode));
      selectAllLabel = allSelected ? "取消全选" : "全选";
      selectAllDisabled = !editable || this.busy || !trays.length;
      text = !editable
        ? "当前为只读模式"
        : this.busy
          ? "正在解绑选中载具..."
          : count
            ? `已选择 ${count} 个载具`
            : "请选择要解绑的载具";
      label = this.busy && count ? "解绑中..." : `解绑选中载具（${count}）`;
      disabled = !editable || this.busy || count === 0;
    } else {
      const selectedRows = filtered.filter((row) => this.selected.has(cleanText(row.barcode)));
      const count = selectedRows.length;
      const boundCount = selectedRows.filter((row) => !isMissingTray(row.traycode)).length;
      const freeCount = count - boundCount;
      const allSelected = filtered.length > 0
        && filtered.every((row) => this.selected.has(cleanText(row.barcode)));
      selectAllLabel = allSelected ? "取消全选" : "全选";
      selectAllDisabled = !editable || this.busy || !filtered.length;
      text = !editable
        ? "当前为只读模式"
        : this.busy
          ? "正在处理选中工件..."
          : count
            ? `已选择 ${count} 个工件（有载具 ${boundCount}、无载具 ${freeCount}）`
            : "请选择要解绑或下线的工件";
      label = this.busy && count ? "处理中..." : `解绑/下线选中工件（${count}）`;
      disabled = !editable || this.busy || count === 0;
    }
    if (hint) hint.textContent = text;
    if (button) {
      button.disabled = disabled;
      button.textContent = label;
    }
    if (selectAll) {
      selectAll.disabled = selectAllDisabled;
      selectAll.textContent = selectAllLabel;
    }
  }

  _renderTrayTable(filtered, emptyMessage = "") {
    const host = this.elements.tableHost;
    if (!host) return;
    const trays = aggregateTrays(filtered);
    const editable = canOperate();
    const headers = ["", "载具号", "条码数量", "工件条码", "当前工序"];
    const isEmpty = !trays.length;
    const body = !isEmpty
      ? trays.map((tray) => {
        const selected = this.selectedTrays.has(tray.traycode);
        const checkboxDisabled = !editable || this.busy;
        return `<tr data-traycode="${escapeHtml(tray.traycode)}" class="${selected ? "is-selected" : ""}" tabindex="0" role="button" aria-selected="${selected}">
        <td class="wb-check-cell"><input type="checkbox" data-active-tray-select="${escapeHtml(tray.traycode)}" ${selected ? "checked" : ""} ${checkboxDisabled ? "disabled" : ""} aria-label="选择载具 ${escapeHtml(tray.traycode)}"></td>
        <td><code class="wb-code">${escapeHtml(tray.traycode)}</code></td>
        <td>${tray.count}</td>
        <td class="wb-cell-wrap">${escapeHtml(tray.barcodes || "—")}</td>
        <td>${escapeHtml(tray.steps || "—")}</td>
      </tr>`;
      }).join("")
      : emptyTableRow(emptyMessage || "暂无已绑定载具", headers.length);
    host.innerHTML = `<div class="table-scroll wb-table-scroll">
      <table class="data-table wb-table wb-table--tray${isEmpty ? " wb-table--empty" : ""}">
        <thead><tr>${headers.map((label) => `<th>${label}</th>`).join("")}</tr></thead>
        <tbody>${body}</tbody>
      </table>
    </div>`;
  }

  async _performSelectedAction() {
    if (!canOperate() || this.busy) return;
    if (this.view === "tray") {
      await this._unbindSelectedTrays();
      return;
    }
    const selectedRows = this._filteredRows().filter((row) => this.selected.has(cleanText(row.barcode)));
    if (!selectedRows.length) return;
    const boundRows = selectedRows.filter((row) => !isMissingTray(row.traycode));
    const freeRows = selectedRows.filter((row) => isMissingTray(row.traycode));
    const parts = [];
    if (boundRows.length) parts.push(`解绑 ${boundRows.length} 个有载具工件，并释放其载具仓位`);
    if (freeRows.length) parts.push(`下线 ${freeRows.length} 个无载具工件`);
    const confirmed = await confirmDialog({
      title: "确认批量操作",
      message: `确定对选中的 ${selectedRows.length} 个工件执行以下操作吗？\n${parts.join("；")}。\n测试数据与流转历史保留。`,
      confirmLabel: "确认执行",
      danger: true,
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
    this.render();
    const done = [];
    const failures = [];
    const collectResults = (result, label) => {
      const results = Array.isArray(result?.results) ? result.results : [];
      for (const item of results) {
        if (item.ok) done.push(`${item.key} ${label}`);
        else failures.push(`${item.key}: ${item.error}`);
      }
    };
    const boundBarcodes = boundRows.map((row) => cleanText(row.barcode)).filter(Boolean);
    const freeBarcodes = freeRows.map((row) => cleanText(row.barcode)).filter(Boolean);
    const totalActions = boundBarcodes.length + freeBarcodes.length;
    let completedActions = 0;
    const progressHint = this.elements.selectionHint;
    if (boundBarcodes.length) {
      for (const chunk of chunkList(boundBarcodes)) {
        try {
          const result = await api.post("/api/ui/workbench/workpiece-release/batch", {
            barcodes: chunk,
            operator,
            confirmed: true,
          });
          collectResults(result, "已解绑");
        } catch (error) {
          for (const barcode of chunk) failures.push(`${barcode}: ${error.message || error}`);
        }
        completedActions += chunk.length;
        if (progressHint) progressHint.textContent = `处理中... 已完成 ${completedActions} / ${totalActions}`;
      }
    }
    if (freeBarcodes.length) {
      for (const chunk of chunkList(freeBarcodes)) {
        try {
          const result = await api.post("/api/ui/workbench/workpiece-downline/batch", {
            barcodes: chunk,
            operator,
            confirmed: true,
          });
          collectResults(result, "已下线");
        } catch (error) {
          for (const barcode of chunk) failures.push(`${barcode}: ${error.message || error}`);
        }
        completedActions += chunk.length;
        if (progressHint) progressHint.textContent = `处理中... 已完成 ${completedActions} / ${totalActions}`;
      }
    }
    this.busy = false;
    this._clearSelection();
    this.app.markLockedStale?.();
    this.error = failures.length ? `部分工件处理失败：${failures.join("；")}` : "";
    await this.load();
    if (done.length) this.app.notify?.(`已处理 ${done.length} 个工件：${done.join("、")}`, "success");
    if (this.error) this.app.notify?.(this.error, "error");
  }

  async _unbindSelectedTrays() {
    if (!canOperate() || this.busy) return;
    const trays = aggregateTrays(this._filteredRows()).filter((tray) => this.selectedTrays.has(tray.traycode));
    if (!trays.length) return;
    const total = trays.reduce((sum, tray) => sum + tray.count, 0);
    const confirmed = await confirmDialog({
      title: "确认批量解绑载具",
      message: `确定解绑选中的 ${trays.length} 个载具（共绑定 ${total} 个工件）吗？\n解绑后工件结束当前在制状态，测试与流转历史保留。`,
      confirmLabel: "确认解绑",
      danger: true,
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
    this.render();
    const traycodes = trays.map((tray) => tray.traycode);
    const done = [];
    const failures = [];
    const totalTrays = traycodes.length;
    let completedTrays = 0;
    const progressHint = this.elements.selectionHint;
    for (const chunk of chunkList(traycodes)) {
      try {
        const result = await api.post("/api/ui/workbench/tray-unbind/batch", {
          traycodes: chunk,
          operator,
          confirmed: true,
        });
        const results = Array.isArray(result?.results) ? result.results : [];
        for (const item of results) {
          if (item.ok) {
            const freed = Number(item.data?.count ?? trays.find((tray) => tray.traycode === item.key)?.count) || 0;
            done.push(`${item.key}（${freed} 个工件）`);
          } else {
            failures.push(`${item.key}: ${item.error}`);
          }
        }
      } catch (error) {
        for (const traycode of chunk) failures.push(`${traycode}: ${error.message || error}`);
      }
      completedTrays += chunk.length;
      if (progressHint) progressHint.textContent = `解绑中... 已完成 ${completedTrays} / ${totalTrays}`;
    }
    this.busy = false;
    this._clearSelection();
    this.app.markLockedStale?.();
    this.error = failures.length ? `部分载具解绑失败：${failures.join("；")}` : "";
    await this.load();
    if (done.length) this.app.notify?.(`已解绑 ${done.length} 个载具：${done.join("、")}`, "success");
    if (this.error) this.app.notify?.(this.error, "error");
  }

  syncPermissions() {
    if (!canOperate()) this._clearSelection();
    this.render();
  }
}
