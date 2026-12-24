/** 设备卡片网格：监控、统计、失败详情、设备控制四视图。 */
import { api } from "../shared/api.js";
import { escapeHtml, formatDuration, formatInt, formatPercent, statusTone } from "../shared/format.js";
import { disposeChart, renderDeviceMetricsChart } from "./charts.js";

const VIEWS = ["监控", "统计", "失败详情", "设备控制"];
const STORAGE_KEY = "mes_dashboard_card_views";
const ENDED_STATUSES = new Set(["pass", "fail", "cancel"]);
const SLOT_STATUSES = new Set(["idle", "testing", "pass", "fail", "cancel"]);

function stationKey(device) {
  return `${String(device?.device_id || "")}::${Number(device?.station_no ?? 0)}`;
}

function failureKey(device) {
  return `${String(device?.process_code || "")}::${stationKey(device)}`;
}

function barcodeSlotsFor(device) {
  const unitCount = Math.max(1, Number(device?.fixture_unit_count) || 1);
  const cards = Array.isArray(device?.barcode_cards) ? device.barcode_cards : [];
  return Array.isArray(device?.barcode_slots) && device.barcode_slots.length
    ? device.barcode_slots
    : Array.from({ length: unitCount }, (_, index) => ({
        unit_no: index,
        barcode: cards[index]?.barcode || "",
        traycode: cards[index]?.traycode || "",
        tray_slot: cards[index]?.tray_slot ?? "",
        test_status: cards[index]?.test_status || "idle",
        test_time: cards[index]?.test_time || "",
      }));
}

function displaySlotNumber(value) {
  if (value === null || value === undefined || value === "") return "";
  const number = Number(value);
  return Number.isFinite(number) ? number + 1 : String(value);
}

function epochMs(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 ? number : null;
}

function slotDurationSeconds(slot, nowMs, idleBaselineMs) {
  const status = String(slot?.test_status || "idle");
  const startedAt = epochMs(slot?.started_at_ms);
  const endedAt = epochMs(slot?.ended_at_ms);
  if (status === "testing") {
    return startedAt === null ? 0 : (nowMs - startedAt) / 1000;
  }
  if (ENDED_STATUSES.has(status)) {
    return startedAt === null || endedAt === null ? 0 : (endedAt - startedAt) / 1000;
  }
  const lastEndedAt = epochMs(slot?.last_ended_at_ms);
  const baseline = lastEndedAt ?? idleBaselineMs;
  return baseline === null ? 0 : (nowMs - baseline) / 1000;
}

// 在线/离线不显示心跳提示，仅禁用工位保留提示文案。
const STATUS_HINTS = {
  在线: "",
  离线: "",
  禁用: "工位已禁用",
};

export class DeviceCardsView {
  constructor(container, { onReorder, onToggleStation } = {}) {
    this.container = container;
    this.onReorder = onReorder;
    this.onToggleStation = onToggleStation;
    this.devices = [];
    this.cards = new Map();
    this.failureCache = new Map();
    this.views = this._loadViews();
    this.dragging = false;
    this.draggedId = null;
    this.serverClockOffsetMs = 0;
    this.idleBaselineMs = null;
    this.timerId = window.setInterval(() => this._refreshSlotTimers(), 1000);
  }

  setServerClock(generatedAtMs, resetIdleBaseline = false) {
    const serverNow = epochMs(generatedAtMs);
    if (serverNow !== null) {
      this.serverClockOffsetMs = serverNow - Date.now();
      if (resetIdleBaseline || this.idleBaselineMs === null) {
        this.idleBaselineMs = serverNow;
      }
    } else if (resetIdleBaseline || this.idleBaselineMs === null) {
      this.idleBaselineMs = Date.now() + this.serverClockOffsetMs;
    }
    this._refreshSlotTimers();
  }

  _serverNowMs() {
    return Date.now() + this.serverClockOffsetMs;
  }

  _slotDurationValue(slot) {
    const seconds = slotDurationSeconds(slot, this._serverNowMs(), this.idleBaselineMs);
    return formatDuration(seconds);
  }

  _slotDurationText(slot) {
    return `测试时间 ${this._slotDurationValue(slot)}`;
  }

  _refreshSlotTimers() {
    for (const card of this.cards.values()) {
      const slotsByUnit = new Map(
        barcodeSlotsFor(card.device).map((slot) => [Number(slot.unit_no ?? 0), slot]),
      );
      card.root.querySelectorAll(".barcode-slot").forEach((node) => {
        const slot = slotsByUnit.get(Number(node.dataset.unitNo || 0));
        const target = node.querySelector('[data-role="slot-duration"]');
        if (!slot || !target) return;
        const value = target.querySelector(".barcode-slot__duration");
        if (value) value.textContent = this._slotDurationValue(slot);
        else target.textContent = this._slotDurationText(slot);
      });
    }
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
        const card = this.cards.get(stationKey(device));
        if (card) this._updateCard(card, device);
      }
      this._refreshSlotTimers();
      return;
    }
    if (!this.devices.length) {
      this._disposeAllCards();
      this.container.innerHTML = '<div class="empty-state">当前没有显示的设备工位，请在监控设备管理中开启看板显示。</div>';
      return;
    }

    this.container.querySelector(":scope > .empty-state")?.remove();
    const incoming = new Map(this.devices.map((device) => [stationKey(device), device]));
    for (const [key, card] of [...this.cards.entries()]) {
      if (!incoming.has(key)) {
        this._disposeCard(card);
        card.root.remove();
        this.cards.delete(key);
      }
    }
    for (const [key, device] of incoming.entries()) {
      let card = this.cards.get(key);
      if (!card) {
        card = this._createCard(device);
        this.cards.set(key, card);
      }
      this._updateCard(card, device);
      this.container.appendChild(card.root);
    }
    this._refreshSlotTimers();
  }

  _createCard(device) {
    const root = document.createElement("article");
    root.className = "device-card";
    root.dataset.deviceId = String(device.device_id || "");
    root.dataset.stationNo = String(Number(device.station_no ?? 0));
    root.dataset.stationKey = stationKey(device);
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
        <div class="device-card__actions">
          <button class="station-toggle" type="button" data-role="station-toggle" aria-label="切换工位状态"></button>
          <span class="status-badge"></span>
        </div>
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
      view: VIEWS.includes(this.views[stationKey(device)])
        ? this.views[stationKey(device)]
        : VIEWS[0],
      bodySignature: null,
      chartEl: null,
      failureLoading: false,
      refs: {
        dot: root.querySelector(".device-card__dot"),
        name: root.querySelector(".device-card__name"),
        step: root.querySelector(".step-chip"),
        id: root.querySelector(".device-card__id"),
        badge: root.querySelector(".status-badge"),
        stationToggle: root.querySelector("[data-role=station-toggle]"),
        statusline: root.querySelector(".device-card__statusline"),
        timer: root.querySelector(".device-card__timer"),
        hint: root.querySelector(".device-card__hint"),
        body: root.querySelector(".device-card__body"),
        viewButtons: [...root.querySelectorAll(".view-switch__btn")],
      },
    };
    card.refs.viewButtons.forEach((button) => {
      button.addEventListener("click", () => this._setView(card, button.dataset.view));
    });
    card.refs.stationToggle?.addEventListener("click", async () => {
      if (card.stationToggleBusy) return;
      const enabled = card.device?.enabled !== false;
      card.stationToggleBusy = true;
      card.refs.stationToggle.disabled = true;
      try {
        await this.onToggleStation?.(card.device.device_id, Number(card.device.station_no ?? 0), !enabled);
      } finally {
        card.stationToggleBusy = false;
        card.refs.stationToggle.disabled = false;
      }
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
    this._saveView(stationKey(card.device), view);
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
    this.draggedId = stationKey(card.device);
    card.root.classList.add("is-dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", this.draggedId);
    try { event.dataTransfer.setDragImage(card.root, 24, 24); } catch { /* ignore */ }
  }

  _onDragOver(event, card) {
    if (!this.dragging) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    const targetId = stationKey(card.device);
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
      .map((element) => element.dataset.stationKey)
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
    const status = String(device.status || "离线");
    const tone = statusTone(status);
    card.root.dataset.status = tone;
    const name = device.name || device.device_id || "未命名设备";
    card.refs.name.textContent = `${name} · 工位 ${Number(device.station_no ?? 0) + 1}`;
    card.refs.name.title = device.fixture_models?.length
      ? `治具型号：${device.fixture_models.join("、")}`
      : "";
    card.refs.step.textContent = device.step_no
      ? `${device.step_no} ${device.step_name || ""}`.trim()
      : "未分配工序";
    card.refs.id.textContent = device.device_id || "";
    card.refs.badge.textContent = status;
    card.refs.badge.className = `status-badge status-${tone}`;
    card.refs.dot.className = `device-card__dot status-${tone}`;
    card.refs.timer.textContent = "";
    const hint = STATUS_HINTS[status] || "";
    card.refs.hint.textContent = hint;
    card.refs.hint.title = device.last_seen_at ? `最近心跳：${device.last_seen_at}` : "";
    if (card.refs.statusline) card.refs.statusline.hidden = !hint;
    const stationEnabled = device.enabled !== false;
    if (card.refs.stationToggle) {
      card.refs.stationToggle.textContent = stationEnabled ? "禁用" : "启用";
      card.refs.stationToggle.dataset.enabled = String(stationEnabled);
      card.refs.stationToggle.title = stationEnabled ? "点击禁用该工位" : "点击启用该工位";
      card.refs.stationToggle.setAttribute("aria-label", stationEnabled ? "禁用该工位" : "启用该工位");
    }
    this._renderViewButtons(card);

    const signature = this._bodySignature(device, card.view);
    if (card.bodySignature !== signature) {
      card.bodySignature = signature;
      this._renderCardBody(card, device);
    }
  }

  _bodySignature(device, view) {
    if (view === "监控") {
      return JSON.stringify({
        unitCount: device.fixture_unit_count || 1,
        slots: device.barcode_slots || device.barcode_cards || [],
      });
    }
    if (view === "统计") {
      return JSON.stringify(device.metrics || {});
    }
    if (view === "设备控制") {
      return "control";
    }
    return `failure:${String(device.process_code || "")}`;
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
    else this._renderControlBody(card);
  }

  _renderMonitorBody(card, device) {
    const slots = barcodeSlotsFor(device);
    const statusLabels = { idle: "空闲", testing: "测试中", pass: "通过", fail: "失败", cancel: "取消" };
    card.refs.body.innerHTML = `
      <div class="barcode-slot-list">
        ${slots.map((slot) => {
          const barcode = String(slot.barcode || "");
          const statusKey = SLOT_STATUSES.has(slot.test_status) ? slot.test_status : "idle";
          const statusLabel = statusLabels[statusKey];
          const titleParts = [
            barcode ? `条码 ${barcode}` : "暂无条码",
            slot.traycode && slot.traycode !== "/" ? `载具 ${slot.traycode}` : "",
            slot.tray_slot !== null && slot.tray_slot !== undefined && String(slot.tray_slot) !== "" ? `仓位 ${displaySlotNumber(slot.tray_slot)}` : "",
          ].filter(Boolean);
          return `
          <div class="barcode-slot ${barcode ? "" : "is-empty"}" data-unit-no="${Number(slot.unit_no ?? 0)}" data-test-status="${statusKey}" title="${escapeHtml(titleParts.join(" · "))}">
            <div class="barcode-slot__head">
              <span class="barcode-slot__unit">单元 ${Number(slot.unit_no ?? 0) + 1}</span>
              <span class="barcode-slot__status status-${statusKey}">${statusLabel}</span>
            </div>
            <div class="barcode-slot__code">${barcode ? escapeHtml(barcode) : "—"}</div>
            <div class="barcode-slot__time" data-role="slot-duration"><span class="barcode-slot__time-label">测试时间</span><span class="barcode-slot__duration">${escapeHtml(this._slotDurationValue({ ...slot, test_status: statusKey }))}</span></div>
          </div>`;
        }).join("")}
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
    const stationNo = Number(device.station_no ?? 0);
    const processCode = String(device.process_code || "");
    const key = failureKey(device);
    if (this.failureCache.has(key)) {
      this._renderFailureList(card, device, this.failureCache.get(key));
      return;
    }
    if (card.failureLoading) return;
    card.refs.body.innerHTML = '<div class="empty-state compact">正在加载失败记录...</div>';
    card.failureLoading = true;
    api.get(`/api/ui/stations/${encodeURIComponent(deviceId)}/${stationNo}/fail-details`, {
      limit: 20,
      process_code: processCode,
    })
      .then((rows) => {
        this.failureCache.set(key, rows || []);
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
      card.refs.body.innerHTML = '<div class="empty-state compact">今日暂无失败记录</div>';
      return;
    }
    card.refs.body.innerHTML = `
      <div class="failure-list">
        <div class="failure-table" role="table" aria-label="今日失败明细">
          <div class="failure-table__head" role="row">
            <span role="columnheader">条码</span>
            <span role="columnheader">失败步骤</span>
          </div>
          <div class="failure-table__scroll" role="rowgroup">
            ${rows.map((row) => {
              const barcode = String(row.barcode || "");
              const step = String(row.failed_step || row.test_step || row.test_item || "");
              return `
              <div class="failure-table__row" role="row">
                <span class="failure-table__barcode" role="cell" title="${escapeHtml(barcode)}">${escapeHtml(barcode || "—")}</span>
                <span class="failure-table__step" role="cell" title="${escapeHtml(step)}">${escapeHtml(step || "—")}</span>
              </div>`;
            }).join("")}
          </div>
        </div>
      </div>`;
  }

  _renderControlBody(card) {
    card.refs.body.innerHTML = '<div class="empty-state compact">暂无设备控制项</div>';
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
    if (this.timerId !== null) {
      window.clearInterval(this.timerId);
      this.timerId = null;
    }
    this._disposeAllCards();
    this.container.replaceChildren();
  }
}
