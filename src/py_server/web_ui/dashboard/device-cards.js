/** 设备卡片网格：监控、统计、失败详情、设备控制四视图。 */
import { api } from "../shared/api.js";
import { escapeHtml, formatDuration, formatInt, formatPercent, statusTone } from "../shared/format.js";
import { disposeChart, renderDeviceMetricsChart } from "./charts.js";

const VIEWS = ["监控", "统计", "失败详情", "设备控制"];
const STORAGE_KEY = "mes_dashboard_card_views";

const STATUS_HINTS = {
  空闲: "等待测试",
  测试中: "测试进行中",
  通过: "最近一次测试通过",
  失败: "最近一次测试失败",
  离线: "心跳超时",
  禁用: "设备已禁用",
};

export class DeviceCardsView {
  constructor(container, { onToggle, onReorder } = {}) {
    this.container = container;
    this.onToggle = onToggle;
    this.onReorder = onReorder;
    this.devices = [];
    this.cards = new Map();
    this.failureCache = new Map();
    this.views = this._loadViews();
    this.dragging = false;
    this.draggedId = null;
  }

  get isDragging() {
    return this.dragging;
  }

  _loadViews() {
    try {
      const parsed = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "{}");
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
      return {};
    }
  }

  _saveView(deviceId, view) {
    this.views[deviceId] = view;
    try { sessionStorage.setItem(STORAGE_KEY, JSON.stringify(this.views)); } catch { /* ignore */ }
  }

  setDevices(devices) {
    this.devices = Array.isArray(devices) ? devices : [];
    if (this.dragging) {
      for (const device of this.devices) {
        const card = this.cards.get(String(device.device_id || ""));
        if (card) this._updateCard(card, device);
      }
      return;
    }
    if (!this.devices.length) {
      this._disposeAllCards();
      this.container.innerHTML = '<div class="empty-state">当前没有显示的设备，请在监控设备管理中开启看板显示。</div>';
      return;
    }

    this.container.querySelector(":scope > .empty-state")?.remove();
    const incoming = new Map(this.devices.map((device) => [String(device.device_id || ""), device]));
    for (const [deviceId, card] of [...this.cards.entries()]) {
      if (!incoming.has(deviceId)) {
        this._disposeCard(card);
        card.root.remove();
        this.cards.delete(deviceId);
      }
    }
    for (const [deviceId, device] of incoming.entries()) {
      let card = this.cards.get(deviceId);
      if (!card) {
        card = this._createCard(device);
        this.cards.set(deviceId, card);
      }
      this._updateCard(card, device);
      this.container.appendChild(card.root);
    }
  }

  _createCard(device) {
    const root = document.createElement("article");
    root.className = "device-card";
    root.dataset.deviceId = String(device.device_id || "");
    root.innerHTML = `
      <div class="device-card__head">
        <div class="device-card__identity">
          <span class="device-card__drag" title="拖动卡片调整顺序" aria-hidden="true">⋮⋮</span>
          <span class="device-card__dot"></span>
          <div class="device-card__names">
            <h3 class="device-card__name"></h3>
            <div class="device-card__meta">
              <span class="step-chip"></span>
              <span class="device-card__id"></span>
            </div>
          </div>
        </div>
        <span class="status-badge"></span>
      </div>
      <div class="device-card__statusline">
        <span class="device-card__timer"></span>
        <span class="device-card__hint"></span>
      </div>
      <div class="view-switch" role="group" aria-label="卡片视图">
        ${VIEWS.map((view) => `<button type="button" class="view-switch__btn" data-view="${view}">${view}</button>`).join("")}
      </div>
      <div class="device-card__body"></div>`;
    const card = {
      root,
      device,
      view: VIEWS.includes(this.views[String(device.device_id || "")])
        ? this.views[String(device.device_id || "")]
        : VIEWS[0],
      bodySignature: null,
      chartEl: null,
      failureLoading: false,
      controlPending: false,
      refs: {
        dot: root.querySelector(".device-card__dot"),
        name: root.querySelector(".device-card__name"),
        step: root.querySelector(".step-chip"),
        id: root.querySelector(".device-card__id"),
        badge: root.querySelector(".status-badge"),
        timer: root.querySelector(".device-card__timer"),
        hint: root.querySelector(".device-card__hint"),
        body: root.querySelector(".device-card__body"),
        viewButtons: [...root.querySelectorAll(".view-switch__btn")],
      },
    };
    card.refs.viewButtons.forEach((button) => {
      button.addEventListener("click", () => this._setView(card, button.dataset.view));
    });
    root.draggable = true;
    root.addEventListener("dragstart", (event) => this._onDragStart(event, card));
    root.addEventListener("dragover", (event) => this._onDragOver(event, card));
    root.addEventListener("drop", (event) => {
      event.preventDefault();
      this._finishDrag();
    });
    root.addEventListener("dragend", () => this._finishDrag());
    return card;
  }

  _setView(card, view) {
    if (!VIEWS.includes(view) || card.view === view) return;
    card.view = view;
    this._saveView(String(card.device.device_id || ""), view);
    card.bodySignature = null;
    this._renderViewButtons(card);
    this._renderCardBody(card, card.device);
  }

  _onDragStart(event, card) {
    if (event.target.closest("button, input, select, label, a, textarea")) {
      event.preventDefault();
      return;
    }
    this.dragging = true;
    this.draggedId = String(card.device.device_id || "");
    card.root.classList.add("is-dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", this.draggedId);
    try { event.dataTransfer.setDragImage(card.root, 24, 24); } catch { /* ignore */ }
  }

  _onDragOver(event, card) {
    if (!this.dragging) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    const targetId = String(card.device.device_id || "");
    if (this.draggedId === targetId) return;
    const draggedCard = this.cards.get(this.draggedId);
    if (!draggedCard) return;
    const rect = card.root.getBoundingClientRect();
    const insertAfter = event.clientX > rect.left + rect.width / 2;
    if (insertAfter) {
      const next = card.root.nextElementSibling;
      if (next !== draggedCard.root) this.container.insertBefore(draggedCard.root, next);
    } else if (card.root.previousElementSibling !== draggedCard.root) {
      this.container.insertBefore(draggedCard.root, card.root);
    }
  }

  _finishDrag() {
    if (!this.dragging) return;
    this.dragging = false;
    this.draggedId = null;
    for (const card of this.cards.values()) card.root.classList.remove("is-dragging");
    const orderedIds = [...this.container.querySelectorAll(".device-card")]
      .map((element) => element.dataset.deviceId)
      .filter(Boolean);
    if (orderedIds.length === this.devices.length) this.onReorder?.(orderedIds);
  }

  _renderViewButtons(card) {
    card.refs.viewButtons.forEach((button) => {
      const active = button.dataset.view === card.view;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
  }

  _updateCard(card, device) {
    card.device = device;
    const status = String(device.status || "空闲");
    const tone = statusTone(status);
    const name = device.name || device.device_id || "未命名设备";
    card.refs.name.textContent = name;
    card.refs.step.textContent = device.step_no
      ? `${device.step_no} ${device.step_name || ""}`.trim()
      : "未分配工序";
    card.refs.id.textContent = device.device_id || "";
    card.refs.badge.textContent = status;
    card.refs.badge.className = `status-badge status-${tone}`;
    card.refs.dot.className = `device-card__dot status-${tone}`;
    card.refs.timer.textContent = device.show_timer && device.elapsed !== null && device.elapsed !== undefined
      ? formatDuration(device.elapsed)
      : "";
    card.refs.hint.textContent = STATUS_HINTS[status] || "";
    this._renderViewButtons(card);

    if (card.controlPending) return;
    const signature = this._bodySignature(device, card.view);
    if (card.bodySignature !== signature) {
      card.bodySignature = signature;
      this._renderCardBody(card, device);
    }
  }

  _bodySignature(device, view) {
    if (view === "监控") {
      return JSON.stringify({ status: device.status || "", cards: device.barcode_cards || [] });
    }
    if (view === "统计") {
      return JSON.stringify(device.metrics || {});
    }
    if (view === "设备控制") {
      return JSON.stringify({ enable: Boolean(device.enable), pending: false });
    }
    return "failure";
  }

  _clearBody(card) {
    if (card.chartEl) {
      disposeChart(card.chartEl);
      card.chartEl = null;
    }
    card.refs.body.replaceChildren();
  }

  _renderCardBody(card, device) {
    this._clearBody(card);
    if (card.view === "监控") this._renderMonitorBody(card, device);
    else if (card.view === "统计") this._renderStatsBody(card, device);
    else if (card.view === "失败详情") this._renderFailureBody(card, device);
    else this._renderControlBody(card, device);
  }

  _renderMonitorBody(card, device) {
    const cards = Array.isArray(device.barcode_cards) ? device.barcode_cards : [];
    if (!cards.length) {
      const message = device.status === "离线"
        ? "设备离线，暂无最近工件"
        : device.status === "禁用"
          ? "设备已禁用"
          : "暂无在制工件";
      card.refs.body.innerHTML = `<div class="empty-state compact">${message}</div>`;
      return;
    }
    card.refs.body.innerHTML = `
      <div class="barcode-grid">
        ${cards.map((item) => `
          <div class="barcode-card">
            <div class="barcode-card__head">
              <span class="barcode-card__slot">${item.tray_slot ? `仓位 ${escapeHtml(item.tray_slot)}` : "在制工件"}</span>
              ${item.board_status ? `<span class="mini-badge">${escapeHtml(item.board_status)}</span>` : ""}
            </div>
            <div class="barcode-card__code">${escapeHtml(item.barcode || "")}</div>
            <div class="barcode-card__meta">
              <span>载具 ${escapeHtml(item.traycode || "/")}</span>
              <span>工序 ${escapeHtml(item.current_step || "/")}</span>
            </div>
          </div>`).join("")}
      </div>`;
  }

  _renderStatsBody(card, device) {
    const metrics = device.metrics || {};
    card.refs.body.innerHTML = `
      <div class="metric-mini-grid">
        <div><span>今日测试</span><strong>${formatInt(metrics.total)}</strong></div>
        <div><span>一次通过</span><strong>${formatInt(metrics.first_pass)}</strong></div>
        <div><span>复测通过</span><strong>${formatInt(metrics.retest_pass)}</strong></div>
        <div><span>今日失败</span><strong>${formatInt(metrics.fail)}</strong></div>
      </div>
      <div class="device-card__yield">合格率 <strong>${formatPercent(metrics.yield_rate)}</strong></div>
      <div class="mini-chart" data-role="device-chart"></div>`;
    const chartEl = card.refs.body.querySelector('[data-role="device-chart"]');
    card.chartEl = chartEl;
    renderDeviceMetricsChart(chartEl, metrics);
  }

  _renderFailureBody(card, device) {
    const deviceId = String(device.device_id || "");
    if (this.failureCache.has(deviceId)) {
      this._renderFailureList(card, device, this.failureCache.get(deviceId));
      return;
    }
    if (card.failureLoading) return;
    card.refs.body.innerHTML = '<div class="empty-state compact">正在加载失败记录...</div>';
    card.failureLoading = true;
    api.get(`/api/ui/stations/${encodeURIComponent(deviceId)}/fail-details`, { limit: 20 })
      .then((rows) => {
        this.failureCache.set(deviceId, rows || []);
        if (card.view === "失败详情") this._renderFailureList(card, card.device, rows || []);
      })
      .catch((error) => {
        if (card.view === "失败详情") {
          card.refs.body.innerHTML = `<div class="empty-state compact">加载失败：${escapeHtml(error.message || error)}</div>`;
        }
      })
      .finally(() => { card.failureLoading = false; });
  }

  _renderFailureList(card, device, rows) {
    if (!rows.length) {
      card.refs.body.innerHTML = '<div class="empty-state compact">暂无失败记录</div>';
      return;
    }
    card.refs.body.innerHTML = `
      <div class="failure-list">
        <div class="failure-list__head">
          <span>最近 ${rows.length} 条</span>
          <button type="button" class="text-btn" data-role="refresh-failures">刷新</button>
        </div>
        <div class="failure-list__scroll">
          ${rows.map((row) => `
            <div class="failure-item">
              <div class="failure-item__barcode">${escapeHtml(row.barcode || "")}</div>
              <div class="failure-item__item">${escapeHtml(row.test_item || "")}</div>
              <div class="failure-item__time">${escapeHtml(row.failed_at || "")}</div>
            </div>`).join("")}
        </div>
      </div>`;
    card.refs.body.querySelector('[data-role="refresh-failures"]')?.addEventListener("click", () => {
      this.failureCache.delete(String(device.device_id || ""));
      card.bodySignature = null;
      this._renderFailureBody(card, card.device);
    });
  }

  _renderControlBody(card, device) {
    const enabled = Boolean(device.enable);
    card.refs.body.innerHTML = `
      <div class="control-panel">
        <div>
          <div class="control-panel__title">设备开启</div>
          <p class="control-panel__desc">${enabled ? "设备当前已开启，可正常参与测试。" : "设备当前已关闭，看板将显示禁用状态。"}</p>
        </div>
        <label class="switch" title="切换设备开启状态">
          <input type="checkbox" ${enabled ? "checked" : ""} aria-label="设备开启">
          <span class="switch-track"></span>
        </label>
      </div>`;
    const input = card.refs.body.querySelector('input[type="checkbox"]');
    input?.addEventListener("change", async () => {
      if (card.controlPending) return;
      const next = input.checked;
      card.controlPending = true;
      input.disabled = true;
      try {
        await this.onToggle?.(String(device.device_id || ""), next);
        device.enable = next;
        const desc = card.refs.body.querySelector(".control-panel__desc");
        if (desc) desc.textContent = next ? "设备当前已开启，可正常参与测试。" : "设备当前已关闭，看板将显示禁用状态。";
      } catch {
        input.checked = !next;
      } finally {
        card.controlPending = false;
        input.disabled = false;
      }
    });
  }

  invalidateFailures() {
    this.failureCache.clear();
    for (const card of this.cards.values()) {
      if (card.view === "失败详情") {
        card.bodySignature = null;
        this._renderFailureBody(card, card.device);
      }
    }
  }

  _disposeCard(card) {
    if (card.chartEl) disposeChart(card.chartEl);
    card.chartEl = null;
  }

  _disposeAllCards() {
    for (const card of this.cards.values()) this._disposeCard(card);
    this.cards.clear();
  }

  dispose() {
    this._disposeAllCards();
    this.container.replaceChildren();
  }
}
