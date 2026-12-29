/** 测试数据看板主入口：工艺面板、数据合并、WebSocket、KPI 与页签控制。 */
import { api } from "../shared/api.js";
import { initAccountUI } from "../shared/account.js";
import { escapeHtml, formatDateTime } from "../shared/format.js";
import { createDashboardSocket } from "../shared/websocket.js";
import { applyFeatureGating, applyNavigationFeatureGating, installUserChangeRefresh, isModuleEffective, loadFeatureModules } from "../shared/feature-modules.js";
import { openModal } from "../shared/modal.js";
import { DeviceCardsView } from "./device-cards.js";
import { openDeviceManager } from "./device-manager.js";
import { ProcessStepsView } from "./process-steps.js";
import { StatisticsView } from "./statistics.js";

const ZERO_METRICS = { total: 0, first_pass: 0, retest_pass: 0, fail: 0, yield_rate: 0 };
const WS_LABELS = {
  connecting: "连接中",
  connected: "实时连接",
  reconnecting: "重连中",
  disconnected: "已断开",
};

const state = {
  processes: [],
  selectedProcess: "",
  devices: [],
  steps: [],
  day: "",
  activeTab: sessionStorage.getItem("mes_dashboard_tab") || "devices",
};

const elements = {
  sidebar: document.querySelector(".sidebar"),
  backdrop: document.querySelector(".sidebar-backdrop"),
  menuButton: document.querySelector(".sidebar [data-menu-toggle]"),
  mobileMenuButton: document.querySelector("[data-mobile-menu-toggle]"),
  wsPill: document.querySelector("#ws-status"),
  clock: document.querySelector("#live-clock"),
  refreshButton: document.querySelector("#refresh-dashboard"),
  userName: document.querySelector("#user-name"),
  userAvatar: document.querySelector("#user-avatar"),
  accountButton: document.querySelector("#account-button"),
  workspace: document.querySelector("#dashboard-workspace"),
  fullscreenButton: document.querySelector("#fullscreen-toggle"),
  processSelect: document.querySelector("#dashboard-process-select"),
  deviceManagerButton: document.querySelector("#open-device-manager"),
  monitorSettingsButton: document.querySelector("#open-monitor-settings"),
  deviceGrid: document.querySelector("#device-grid"),
  stepsContent: document.querySelector("#steps-content"),
  statisticsRoot: document.querySelector("#statistics-root"),
  toasts: document.querySelector("#toast-stack"),

  tabButtons: [...document.querySelectorAll("[data-tab]")],
  tabPanels: [...document.querySelectorAll("[data-panel]")],
};

function showToast(message, tone = "info") {
  if (!message) return;
  const toast = document.createElement("div");
  toast.className = `toast ${tone}`;
  toast.innerHTML = `<span>${tone === "error" ? "⚠" : tone === "success" ? "✓" : "ℹ"}</span><span>${escapeHtml(message)}</span>`;
  elements.toasts.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transform = "translateY(6px)";
    setTimeout(() => toast.remove(), 180);
  }, 3600);
}

function normalizeDevice(device = {}) {
  const processCode = String(device.process_code || "");
  const deviceId = String(device.device_id || "");
  const stationNo = Number(device.station_no ?? 0);
  return {
    process_code: processCode,
    device_id: deviceId,
    station_no: stationNo,
    row_key: `${processCode}::${deviceId}::${stationNo}`,
    station_key: `${deviceId}::${stationNo}`,
    name: String(device.name || deviceId || ""),
    station_count: Number(device.station_count || 1),
    fixture_models: Array.isArray(device.fixture_models) ? device.fixture_models : [],
    fixture_model: String(device.fixture_model || ""),
    fixture_unit_count: Math.max(1, Number(device.fixture_unit_count) || 1),
    step_no: String(device.step_no || ""),
    step_name: String(device.step_name || ""),
    visible: device.visible !== false,
    sort_order: Number(device.sort_order || 0),
    status: String(device.status || "离线"),
    enabled: device.enabled !== false,
    online: Boolean(device.online),
    last_seen_at: String(device.last_seen_at || ""),
    heartbeat_timeout_seconds: Number(device.heartbeat_timeout_seconds || 0),
    barcode_cards: Array.isArray(device.barcode_cards) ? device.barcode_cards : [],
    barcode_slots: Array.isArray(device.barcode_slots) ? device.barcode_slots : [],
    metrics: { ...ZERO_METRICS, ...(device.metrics || {}) },
  };
}

function normalizeDevices(devices) {
  return (Array.isArray(devices) ? devices : []).map(normalizeDevice);
}

function mergeDeviceStatuses(current, incoming, preserveOrder = false) {
  const incomingDevices = normalizeDevices(incoming);
  const incomingByKey = new Map(incomingDevices.map((device) => [device.row_key, device]));
  if (preserveOrder) {
    return current.map((previous) => {
      const next = incomingByKey.get(previous.row_key);
      if (!next) return previous;
      return {
        ...previous,
        ...next,
        metrics: previous.metrics || next.metrics || { ...ZERO_METRICS },
      };
    });
  }
  const currentByKey = new Map(current.map((device) => [device.row_key, device]));
  return incomingDevices.map((device) => {
    const previous = currentByKey.get(device.row_key);
    return {
      ...previous,
      ...device,
      metrics: previous?.metrics || device.metrics || { ...ZERO_METRICS },
    };
  });
}

function mergeDeviceMetrics(current, metricRows) {
  const metricsByKey = new Map(
    (metricRows || []).map((row) => [
      `${String(row.process_code || "")}::${String(row.device_id || "")}::${Number(row.station_no ?? 0)}`,
      { ...ZERO_METRICS, ...(row.metrics || {}) },
    ]),
  );
  return current.map((device) => ({
    ...device,
    metrics: metricsByKey.get(device.row_key) || device.metrics || { ...ZERO_METRICS },
  }));
}

let reorderPending = false;
let managerLoading = false;
let processSwitching = false;

const deviceCards = new DeviceCardsView(elements.deviceGrid, {
  onReorder: handleReorderDevices,
  onToggleStation: handleToggleStation,
});
const processSteps = new ProcessStepsView(elements.stepsContent);
const statistics = new StatisticsView(elements.statisticsRoot, {
  onError: (message) => showToast(message, "error"),
});
let testReportEnabled = true;

function applyLiveSnapshot(data, { resetIdleBaseline = false } = {}) {
  deviceCards.setServerClock(data?.generated_at_ms, resetIdleBaseline);
  state.processes = (Array.isArray(data?.processes) ? data.processes : []).map((process) => ({
    process_code: String(process.process_code || ""),
    process_name: String(process.process_name || process.process_code || ""),
  })).filter((process) => process.process_code);
  if (!state.processes.some((process) => process.process_code === state.selectedProcess)) {
    state.selectedProcess = state.processes[0]?.process_code || "";
  }
  state.devices = normalizeDevices(data?.devices || []);
  state.steps = Array.isArray(data?.steps) ? data.steps : [];
  state.day = String(data?.day || "");
  renderAll();
}

function renderProcessOptions() {
  if (!elements.processSelect) return;
  elements.processSelect.innerHTML = state.processes.length
    ? state.processes.map((process) => (
      `<option value="${escapeHtml(process.process_code)}">${escapeHtml(`工艺 ${process.process_code}${process.process_name && process.process_name !== process.process_code ? ` · ${process.process_name}` : ""}`)}</option>`
    )).join("")
    : '<option value="">暂无启用工艺</option>';
  elements.processSelect.value = state.selectedProcess;
  elements.processSelect.disabled = processSwitching || !state.processes.length;
}

function selectedDeviceRows() {
  return state.devices.filter((device) => device.process_code === state.selectedProcess);
}

function selectedStepRows() {
  return state.steps.filter((step) => String(step.process_code || "") === state.selectedProcess);
}

function renderAll() {
  renderProcessOptions();
  renderDevices();
  processSteps.setSteps(selectedStepRows());
}

function visibleDevices() {
  return selectedDeviceRows().filter((device) => device.visible !== false);
}

function renderDevices() {
  deviceCards.setDevices(visibleDevices());
}


function setWsState(wsState) {
  const stateName = WS_LABELS[wsState] ? wsState : "disconnected";
  elements.wsPill.dataset.state = stateName;
  elements.wsPill.textContent = WS_LABELS[stateName];
}

function handleSocketMessage(message) {
  if (!message || typeof message !== "object") return;
  if (message.type === "dashboard.live") {
    applyLiveSnapshot(message.data || {});
  } else if (message.type === "dashboard.devices") {
    const data = message.data || {};
    deviceCards.setServerClock(data.generated_at_ms, false);
    state.devices = mergeDeviceStatuses(state.devices, data.devices || [], reorderPending);
    if (!deviceCards.isDragging) renderDevices();
  } else if (message.type === "dashboard.metrics") {
    const data = message.data || {};
    state.devices = mergeDeviceMetrics(state.devices, data.devices || []);
    state.steps = Array.isArray(data.steps) ? data.steps : [];
    renderDevices();
    processSteps.setSteps(selectedStepRows());
  } else if (message.type === "dashboard.invalidate") {
    const topics = Array.isArray(message.topics) ? message.topics : [];
    statistics.invalidate(topics);
    if (topics.includes("statistics") || topics.includes("metrics")) {
      deviceCards.invalidateFailures();
    }
  }
}

async function loadLiveSnapshot({ resetIdleBaseline = false } = {}) {
  try {
    const data = await api.get("/api/ui/dashboard/live");
    applyLiveSnapshot(data || {}, { resetIdleBaseline });
    return true;
  } catch (error) {
    showToast(`读取看板实时数据失败：${error.message || error}`, "error");
    return false;
  }
}

async function handleProcessChange(processCode) {
  const nextProcess = String(processCode || "");
  if (!nextProcess || nextProcess === state.selectedProcess || processSwitching) return;
  state.selectedProcess = nextProcess;
  processSwitching = true;
  renderAll();
  try {
    const result = await api.post("/api/ui/dashboard/devices/process", {
      process_code: nextProcess,
    });
    await loadLiveSnapshot();
    if (Number(result?.added || 0) > 0) {
      showToast(`已自动补齐 ${result.added} 台监控设备`, "success");
    }
  } catch (error) {
    showToast(`切换工艺失败：${error.message || error}`, "error");
    await loadLiveSnapshot();
  } finally {
    processSwitching = false;
    renderAll();
  }
}

async function handleReorderDevices(orderedKeys) {
  const currentRows = selectedDeviceRows();
  const visible = currentRows.filter((device) => device.visible !== false);
  const visibleByKey = new Map(visible.map((device) => [device.station_key, device]));
  const orderedVisible = orderedKeys.map((key) => visibleByKey.get(key)).filter(Boolean);
  if (orderedVisible.length !== visible.length) return;
  const currentVisibleKeys = visible.map((device) => device.station_key);
  if (orderedVisible.every((device, index) => device.station_key === currentVisibleKeys[index])) return;

  let visibleIndex = 0;
  const orderedProcessRows = currentRows.map((device) => (
    device.visible === false ? device : orderedVisible[visibleIndex++]
  )).filter(Boolean);
  const otherRows = state.devices.filter((device) => device.process_code !== state.selectedProcess);
  state.devices = [...otherRows, ...orderedProcessRows];
  renderDevices();
  reorderPending = true;
  try {
    await api.put("/api/ui/dashboard/devices/order", {
      process_code: state.selectedProcess,
      stations: orderedProcessRows.map((device) => ({
        device_id: device.device_id,
        station_no: device.station_no,
      })),
    });
    showToast("当前工艺的设备工位显示顺序已保存", "success");
  } catch (error) {
    showToast(`保存设备工位顺序失败：${error.message || error}`, "error");
    await loadLiveSnapshot();
  } finally {
    reorderPending = false;
  }
}

async function handleToggleStation(deviceId, stationNo, enabled) {
  try {
    await api.patch(
      `/api/ui/stations/${encodeURIComponent(deviceId)}/${stationNo}/enabled`,
      { enabled: Boolean(enabled) },
    );
    showToast(`工位 ${Number(stationNo) + 1} 已${enabled ? "启用" : "禁用"}`, "success");
    await loadLiveSnapshot();
  } catch (error) {
    showToast(`切换工位状态失败：${error.message || error}`, "error");
    await loadLiveSnapshot();
  }
}

async function openMonitorSettings() {
  const modal = openModal({ title: "监控设置" });
  modal.body.innerHTML = '<div class="empty-state compact">正在读取监控设置...</div>';
  let settings;
  try {
    settings = await api.get("/api/ui/dashboard/settings");
  } catch (error) {
    modal.body.innerHTML = `<div class="form-error">读取设置失败：${escapeHtml(error.message || error)}</div>`;
    return;
  }
  modal.body.innerHTML = `
    <form class="monitor-settings-form" data-role="monitor-settings-form" novalidate>
      <p class="monitor-settings-hint">阈值单位为秒；修改后看板会立即按新阈值计算工位在线和条码空闲状态。</p>
      <div class="monitor-settings-grid">
        <label class="field-label">离线判定阈值（秒）
          <input type="number" min="1" step="1" name="heartbeat_timeout_seconds" value="${escapeHtml(settings.heartbeat_timeout_seconds)}" required>
        </label>
        <label class="field-label">空闲判定阈值（秒）
          <input type="number" min="1" step="1" name="idle_threshold_seconds" value="${escapeHtml(settings.idle_threshold_seconds)}" required>
        </label>
      </div>
      <div class="monitor-settings-actions">
        <button class="btn" type="button" data-role="settings-cancel">取消</button>
        <button class="btn primary" type="submit">保存设置</button>
      </div>
      <div class="form-error" data-role="settings-error" role="alert"></div>
    </form>`;
  const form = modal.body.querySelector("[data-role=monitor-settings-form]");
  const errorEl = modal.body.querySelector("[data-role=settings-error]");
  modal.body.querySelector("[data-role=settings-cancel]")?.addEventListener("click", () => modal.close());
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (errorEl) errorEl.textContent = "";
    const heartbeat = Number(form.elements.heartbeat_timeout_seconds.value);
    const idle = Number(form.elements.idle_threshold_seconds.value);
    if (!Number.isInteger(heartbeat) || heartbeat < 1) {
      if (errorEl) errorEl.textContent = "离线判定阈值必须是大于 0 的整数";
      return;
    }
    if (!Number.isInteger(idle) || idle < 1) {
      if (errorEl) errorEl.textContent = "空闲判定阈值必须是大于 0 的整数";
      return;
    }
    const submit = form.querySelector('button[type="submit"]');
    if (submit) submit.disabled = true;
    try {
      await api.put("/api/ui/dashboard/settings", {
        heartbeat_timeout_seconds: heartbeat,
        idle_threshold_seconds: idle,
      });
      modal.close();
      showToast("监控设置已保存", "success");
      await loadLiveSnapshot();
    } catch (error) {
      if (errorEl) errorEl.textContent = `保存失败：${error.message || error}`;
      if (submit) submit.disabled = false;
    }
  });
}

function toggleFullscreen(force) {
  if (!elements.workspace) return;
  const active = force !== undefined ? force : !elements.workspace.classList.contains("is-fullscreen");
  elements.workspace.classList.toggle("is-fullscreen", active);
  if (elements.fullscreenButton) {
    elements.fullscreenButton.textContent = active ? "退出全屏" : "全屏";
    elements.fullscreenButton.setAttribute("aria-pressed", String(active));
  }
  window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
}

function activateTab(name) {
  let tab = ["devices", "steps", "statistics"].includes(name) ? name : "devices";
  if (tab === "statistics" && !testReportEnabled) tab = "devices";
  state.activeTab = tab;
  sessionStorage.setItem("mes_dashboard_tab", tab);
  elements.tabButtons.forEach((button) => {
    const active = button.dataset.tab === tab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  elements.tabPanels.forEach((panel) => {
    panel.classList.toggle("active", panel.dataset.panel === tab);
  });
  if (tab === "statistics" && testReportEnabled) statistics.ensureLoaded();
  window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
}

function syncSidebarState() {
  const collapsed = document.body.classList.contains("sidebar-collapsed");
  if (elements.menuButton) {
    const icon = elements.menuButton.querySelector(".sidebar-toggle__icon");
    const label = elements.menuButton.querySelector(".sidebar-toggle__label");
    if (icon) icon.textContent = collapsed ? "»" : "☰";
    if (label) label.textContent = collapsed ? "展开导航" : "折叠导航";
    elements.menuButton.setAttribute("aria-label", collapsed ? "展开侧边栏" : "折叠侧边栏");
    elements.menuButton.setAttribute("title", collapsed ? "展开侧边栏" : "折叠侧边栏");
    elements.menuButton.setAttribute("aria-pressed", String(collapsed));
  }
}

function bindInteractions() {
  elements.tabButtons.forEach((button) => {
    button.addEventListener("click", () => activateTab(button.dataset.tab));
  });
  elements.processSelect?.addEventListener("change", (event) => {
    handleProcessChange(event.target.value);
  });
  elements.menuButton?.addEventListener("click", () => {
    if (window.matchMedia("(max-width: 980px)").matches) {
      elements.sidebar.classList.remove("open");
      elements.backdrop.classList.remove("open");
      return;
    }
    document.body.classList.toggle("sidebar-collapsed");
    syncSidebarState();
    window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  });
  elements.mobileMenuButton?.addEventListener("click", () => {
    elements.sidebar.classList.toggle("open");
    elements.backdrop.classList.toggle("open");
  });
  elements.backdrop?.addEventListener("click", () => {
    elements.sidebar.classList.remove("open");
    elements.backdrop.classList.remove("open");
  });
  elements.refreshButton?.addEventListener("click", async () => {
    elements.refreshButton.disabled = true;
    try {
      await loadLiveSnapshot({ resetIdleBaseline: true });
      if (state.activeTab === "statistics" && testReportEnabled) await statistics.refresh();
      showToast("看板数据已刷新", "info");
    } finally {
      elements.refreshButton.disabled = false;
    }
  });
  elements.fullscreenButton?.addEventListener("click", () => toggleFullscreen());
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && elements.workspace?.classList.contains("is-fullscreen")) {
      toggleFullscreen(false);
    }
  });
  elements.monitorSettingsButton?.addEventListener("click", () => {
    openMonitorSettings();
  });
  elements.deviceManagerButton?.addEventListener("click", async () => {
    if (managerLoading) return;
    managerLoading = true;
    try {
      await openDeviceManager({
        selectedProcessCode: state.selectedProcess,
        onChanged: () => loadLiveSnapshot(),
        onToast: showToast,
      });
    } finally {
      managerLoading = false;
    }
  });
  window.addEventListener("beforeunload", () => {
    socket.close();
    deviceCards.dispose();
    processSteps.dispose();
    statistics.dispose();
  });
}

function startClock() {
  const tick = () => {
    if (elements.clock) elements.clock.textContent = formatDateTime(new Date());
  };
  tick();
  setInterval(tick, 1000);
}

const socket = createDashboardSocket({
  onState: setWsState,
  onMessage: handleSocketMessage,
});

async function syncFeatureAvailability() {
  const snapshot = await loadFeatureModules({ force: true });
  applyFeatureGating(snapshot);
  testReportEnabled = isModuleEffective(snapshot, "test_report");
  const statisticsTab = elements.tabButtons.find((button) => button.dataset.tab === "statistics");
  if (statisticsTab) {
    statisticsTab.disabled = !testReportEnabled;
    statisticsTab.title = testReportEnabled ? "" : "测试报告功能已关闭";
  }
  if (!testReportEnabled && state.activeTab === "statistics") {
    state.activeTab = "devices";
  }
  activateTab(state.activeTab);
}

async function bootstrap() {
  try {
    const snapshot = await api.get("/api/ui/dashboard/live");
    applyLiveSnapshot(snapshot || {}, { resetIdleBaseline: true });
    if (state.selectedProcess) {
      const result = await api.post("/api/ui/dashboard/devices/process", {
        process_code: state.selectedProcess,
      });
      if (Number(result?.added || 0) > 0) await loadLiveSnapshot();
    }
  } catch (error) {
    showToast(`读取看板数据失败：${error.message || error}`, "error");
  } finally {
    socket.connect();
  }
}

bindInteractions();
syncSidebarState();
startClock();
initAccountUI({
  button: elements.accountButton,
  avatar: elements.userAvatar,
  name: elements.userName,
  onToast: showToast,
});
setWsState("connecting");
bootstrap();
installUserChangeRefresh();
void applyNavigationFeatureGating();
void syncFeatureAvailability().catch(() => activateTab(state.activeTab));
