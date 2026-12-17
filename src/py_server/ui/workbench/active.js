/** 工位操作台：在制工件与载具视图。 */
import { api } from "../shared/api.js";
import { escapeHtml } from "../shared/format.js";
import { confirmDialog } from "../shared/modal.js";
import {
  canOperate,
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
    this.selectedBarcode = "";

    this.elements = {
      meta: root.querySelector("#active-meta"),
      filterRow: root.querySelector("#active-filter-row"),
      viewButtons: [...root.querySelectorAll("[data-active-view]")],
      productFilter: root.querySelector("#active-product-filter"),
      trayFilter: root.querySelector("#active-tray-filter"),
      actionBar: root.querySelector("#active-action-bar"),
      selectionHint: root.querySelector("#active-selection-hint"),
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
      this.selectedBarcode = "";
      this.render();
    });
    this.elements.trayFilter?.addEventListener("change", () => {
      this.trayFilter = this.elements.trayFilter.value || "all";
      this.selectedBarcode = "";
      this.render();
    });
    this.elements.actionButton?.addEventListener("click", () => {
      void this._performSelectedAction();
    });
    this.elements.tableHost?.addEventListener("click", (event) => {
      const unbindButton = event.target.closest("[data-tray-unbind]");
      if (unbindButton) {
        event.stopPropagation();
        void this._unbindTray(
          unbindButton.dataset.trayUnbind,
          Number(unbindButton.dataset.trayCount || 0),
        );
        return;
      }
      if (event.target.closest("button, a, input, select, textarea, label")) return;
      const row = event.target.closest("tr[data-barcode]");
      if (!row) return;
      this._toggleSelection(row.dataset.barcode);
    });
    this.elements.tableHost?.addEventListener("keydown", (event) => {
      const row = event.target.closest?.("tr[data-barcode]");
      if (!row || event.target !== row || !["Enter", " "].includes(event.key)) return;
      event.preventDefault();
      this._toggleSelection(row.dataset.barcode);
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
    if (this.selectedBarcode && !this.rows.some((row) => cleanText(row.barcode) === this.selectedBarcode)) {
      this.selectedBarcode = "";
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

  _toggleSelection(barcode) {
    const value = cleanText(barcode);
    if (!value) return;
    this.selectedBarcode = this.selectedBarcode === value ? "" : value;
    this.render();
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
    if (this.elements.actionBar) this.elements.actionBar.hidden = isTrayView;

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
      if (this.selectedBarcode && !filtered.some((row) => cleanText(row.barcode) === this.selectedBarcode)) {
        this.selectedBarcode = "";
      }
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
    if (isTrayView) {
      this._renderTrayTable(filtered, emptyMessage);
    } else {
      this._renderWorkpieceTable(filtered, emptyMessage);
      this._syncActionControls(filtered);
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
    const headers = [
      "工件条码", "产品型号", "工艺", "载具号", "仓位", "状态",
      "当前工序", "下一工序", "最近设备", "最近说明", "更新时间",
    ];
    const isEmpty = !filtered.length;
    const rows = !isEmpty
      ? filtered.map((row) => {
        const barcode = cleanText(row.barcode);
        const selected = barcode === this.selectedBarcode;
        return `<tr data-barcode="${escapeHtml(barcode)}" class="${selected ? "is-selected" : ""}" tabindex="0" role="button" aria-selected="${selected}">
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
    const selected = filtered.find((row) => cleanText(row.barcode) === this.selectedBarcode) || null;
    const trayBound = Boolean(selected) && !isMissingTray(selected.traycode);
    let text = "请选择要解绑或下线的工件";
    let label = "解绑工件";
    let disabled = true;
    if (!canOperate()) {
      text = "当前为只读模式";
      if (selected) label = trayBound ? "解绑工件" : "工件下线";
    } else if (!selected) {
      text = "请选择要解绑或下线的工件";
    } else if (this.busy) {
      text = `正在处理工件 ${cleanText(selected.barcode)}...`;
      label = "处理中...";
      disabled = true;
    } else if (trayBound) {
      text = `已选择工件 ${cleanText(selected.barcode)}，解绑后将释放载具 ${displayTray(selected.traycode)} 的仓位`;
      label = "解绑工件";
      disabled = false;
    } else {
      text = `已选择无载具工件 ${cleanText(selected.barcode)}`;
      label = "工件下线";
      disabled = false;
    }
    if (hint) hint.textContent = text;
    if (button) {
      button.disabled = disabled;
      button.textContent = label;
    }
  }

  _renderTrayTable(filtered, emptyMessage = "") {
    const host = this.elements.tableHost;
    if (!host) return;
    const trays = aggregateTrays(filtered);
    const editable = canOperate();
    const headers = ["载具号", "条码数量", "工件条码", "当前工序", ...(editable ? ["操作"] : [])];
    const isEmpty = !trays.length;
    const body = !isEmpty
      ? trays.map((tray) => `<tr data-traycode="${escapeHtml(tray.traycode)}">
        <td><code class="wb-code">${escapeHtml(tray.traycode)}</code></td>
        <td>${tray.count}</td>
        <td class="wb-cell-wrap">${escapeHtml(tray.barcodes || "—")}</td>
        <td>${escapeHtml(tray.steps || "—")}</td>
        ${editable ? `<td><button class="btn small danger" type="button" data-tray-unbind="${escapeHtml(tray.traycode)}" data-tray-count="${tray.count}" ${this.busy ? "disabled" : ""}>载具解绑</button></td>` : ""}
      </tr>`).join("")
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
    const row = this.rows.find((item) => cleanText(item.barcode) === this.selectedBarcode);
    if (!row) return;
    if (isMissingTray(row.traycode)) await this._downlineSelected();
    else await this._unbindSelected(row);
  }

  async _unbindSelected(row) {
    if (!canOperate() || this.busy || !row) return;
    const barcode = cleanText(row.barcode);
    if (!barcode) return;
    const traycode = displayTray(row.traycode);
    const confirmed = await confirmDialog({
      title: "确认解绑工件",
      message: `确定解除工件 ${barcode} 与载具 ${traycode} 的绑定吗？\n解绑后仅该工件结束当前在制状态，所在仓位释放，可到工件入站补充条码；测试数据和流转历史保留。`,
      confirmLabel: "确认解绑",
      danger: true,
    });
    if (!confirmed) return;
    this.busy = true;
    this.error = "";
    this.render();
    try {
      await api.post("/api/ui/workbench/workpiece-release", {
        barcode,
        operator: currentOperator(),
        confirmed: true,
      });
      this.busy = false;
      this.selectedBarcode = "";
      this.app.markLockedStale?.();
      await this.load();
      this.app.notify?.(`工件 ${barcode} 已解绑，可由工件入站重新补码`, "success");
    } catch (error) {
      this.busy = false;
      this.error = `工件解绑失败：${error.message || error}`;
      this.render();
      this.app.notify?.(this.error, "error");
    }
  }

  async _downlineSelected() {
    if (!canOperate() || this.busy) return;
    const row = this.rows.find((item) => cleanText(item.barcode) === this.selectedBarcode);
    if (!row || !isMissingTray(row.traycode)) return;
    const barcode = cleanText(row.barcode);
    const confirmed = await confirmDialog({
      title: "确认工件下线",
      message: `确定将无载具工件 ${barcode} 下线吗？\n下线后保留测试数据与流转历史，但不再处于在制状态。`,
      confirmLabel: "确认下线",
      danger: true,
    });
    if (!confirmed) return;
    this.busy = true;
    this.error = "";
    this.render();
    try {
      await api.post("/api/ui/workbench/workpiece-downline", {
        barcode,
        operator: currentOperator(),
        confirmed: true,
      });
      this.busy = false;
      this.selectedBarcode = "";
      this.app.markLockedStale?.();
      await this.load();
      this.app.notify?.(`工件 ${barcode} 已下线`, "success");
    } catch (error) {
      this.busy = false;
      this.error = `工件下线失败：${error.message || error}`;
      this.render();
      this.app.notify?.(this.error, "error");
    }
  }

  async _unbindTray(traycode, count) {
    if (!canOperate() || this.busy) return;
    const code = cleanText(traycode);
    if (!code) return;
    const confirmed = await confirmDialog({
      title: "确认载具解绑",
      message: `确定解绑载具 ${code} 绑定的 ${count} 个工件吗？\n解绑后工件结束当前在制状态，测试与流转历史保留。`,
      confirmLabel: "确认解绑",
      danger: true,
    });
    if (!confirmed) return;
    this.busy = true;
    this.error = "";
    this.render();
    try {
      const result = await api.post("/api/ui/workbench/tray-unbind", {
        traycode: code,
        operator: currentOperator(),
        confirmed: true,
      });
      const freed = Number(result?.count ?? count) || count;
      this.busy = false;
      this.app.markLockedStale?.();
      await this.load();
      this.app.notify?.(`载具 ${code} 已解绑 ${freed} 个工件`, "success");
    } catch (error) {
      this.busy = false;
      this.error = `载具解绑失败：${error.message || error}`;
      this.render();
      this.app.notify?.(this.error, "error");
    }
  }

  syncPermissions() {
    if (!canOperate()) this.selectedBarcode = "";
    this.render();
  }
}
