/** 工位操作台：页签、主数据刷新、权限与账号入口。 */
import { api } from "../shared/api.js";
import { initAccountUI } from "../shared/account.js";
import { InboundView } from "./inbound.js";
import { ActiveView } from "./active.js";
import { UnlockView } from "./unlock.js";
import { canOperate, currentOperator, showToast } from "./workbench-shared.js";
import { applyFeatureGating, applyNavigationFeatureGating, installUserChangeRefresh, isModuleEffective, loadFeatureModules } from "../shared/feature-modules.js";

const TABS = ["inbound", "active", "unlock"];

const state = {
  activeTab: TABS.includes(sessionStorage.getItem("mes_workbench_tab"))
    ? sessionStorage.getItem("mes_workbench_tab")
    : "inbound",
  master: { components: [], processes: [], trays: [], steps: [] },
  loading: false,
};

const elements = {
  sidebar: document.querySelector(".sidebar"),
  backdrop: document.querySelector(".sidebar-backdrop"),
  menuButton: document.querySelector(".sidebar [data-menu-toggle]"),
  mobileMenuButton: document.querySelector("[data-mobile-menu-toggle]"),
  refreshButton: document.querySelector("#refresh-workbench"),
  accountButton: document.querySelector("#account-button"),
  userAvatar: document.querySelector("#user-avatar"),
  userName: document.querySelector("#user-name"),
  readonlyNotice: document.querySelector("#workbench-readonly-notice"),
  featureDisabledNotice: document.querySelector("#workbench-feature-disabled"),
  toasts: document.querySelector("#toast-stack"),
  tabButtons: [...document.querySelectorAll("[data-workbench-tab]")],
  panels: [...document.querySelectorAll("[data-workbench-panel]")],
  inboundPanel: document.querySelector("#inbound-panel"),
  activePanel: document.querySelector("#active-panel"),
  unlockPanel: document.querySelector("#unlock-panel"),
};

function notify(message, tone = "info") {
  showToast(elements.toasts, message, tone);
}

let inboundView;
let activeView;
let unlockView;

const app = {
  get master() {
    return state.master;
  },
  canOperate,
  currentOperator,
  notify,
  markActiveStale: () => activeView?.invalidate(),
  markLockedStale: () => unlockView?.invalidate(),
};

inboundView = new InboundView({ root: elements.inboundPanel, app });
activeView = new ActiveView({ root: elements.activePanel, app });
unlockView = new UnlockView({ root: elements.unlockPanel, app });

function normalizeMaster(payload) {
  return {
    components: Array.isArray(payload?.components) ? payload.components : [],
    processes: Array.isArray(payload?.processes) ? payload.processes : [],
    trays: Array.isArray(payload?.trays) ? payload.trays : [],
    steps: Array.isArray(payload?.steps) ? payload.steps : [],
  };
}

async function loadMasterAndApply() {
  const payload = await api.get("/api/ui/master");
  state.master = normalizeMaster(payload);
  await inboundView.setMaster(state.master);
  unlockView.setMaster(state.master);
}

function syncPermissions() {
  const editable = canOperate();
  if (elements.readonlyNotice) elements.readonlyNotice.hidden = editable;
  inboundView.syncPermissions();
  activeView.syncPermissions();
  unlockView.syncPermissions();
}

function setTabVisual(name) {
  for (const button of elements.tabButtons) {
    const active = button.dataset.workbenchTab === name;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
    button.tabIndex = active ? 0 : -1;
  }
  for (const panel of elements.panels) {
    const active = panel.dataset.workbenchPanel === name;
    panel.classList.toggle("active", active);
    panel.hidden = !active;
  }
}

async function activateTab(name, { focus = true } = {}) {
  const tab = TABS.includes(name) ? name : "inbound";
  state.activeTab = tab;
  sessionStorage.setItem("mes_workbench_tab", tab);
  setTabVisual(tab);
  if (tab === "active") {
    await activeView.activate();
  } else if (tab === "unlock") {
    await unlockView.activate();
  } else {
    inboundView.activate({ focus });
  }
}

async function refreshAll({ silent = false } = {}) {
  if (state.loading) return;
  state.loading = true;
  if (elements.refreshButton) elements.refreshButton.disabled = true;
  try {
    await loadMasterAndApply();
    if (state.activeTab === "active") await activeView.load();
    else if (state.activeTab === "unlock") await unlockView.load();
    else inboundView.render();
    if (!silent) notify("工位数据已刷新", "info");
  } catch (error) {
    const message = `读取工位数据失败：${error.message || error}`;
    notify(message, "error");
    inboundView.showAlert(message, "error");
  } finally {
    state.loading = false;
    if (elements.refreshButton) elements.refreshButton.disabled = false;
  }
}

function syncSidebarState() {
  const collapsed = document.body.classList.contains("sidebar-collapsed");
  const icon = elements.menuButton?.querySelector(".sidebar-toggle__icon");
  const label = elements.menuButton?.querySelector(".sidebar-toggle__label");
  if (icon) icon.textContent = collapsed ? "»" : "☰";
  if (label) label.textContent = collapsed ? "展开导航" : "折叠导航";
  elements.menuButton?.setAttribute("aria-label", collapsed ? "展开侧边栏" : "折叠侧边栏");
  elements.menuButton?.setAttribute("title", collapsed ? "展开侧边栏" : "折叠侧边栏");
  elements.menuButton?.setAttribute("aria-pressed", String(collapsed));
}

function bindInteractions() {
  elements.tabButtons.forEach((button, index) => {
    button.addEventListener("click", () => {
      void activateTab(button.dataset.workbenchTab);
    });
    button.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      let nextIndex = index;
      if (event.key === "ArrowRight") nextIndex = (index + 1) % elements.tabButtons.length;
      else if (event.key === "ArrowLeft") nextIndex = (index - 1 + elements.tabButtons.length) % elements.tabButtons.length;
      else if (event.key === "Home") nextIndex = 0;
      else if (event.key === "End") nextIndex = elements.tabButtons.length - 1;
      const next = elements.tabButtons[nextIndex];
      void activateTab(next.dataset.workbenchTab);
      next.focus();
    });
  });

  elements.refreshButton?.addEventListener("click", () => {
    void refreshAll({ silent: false });
  });

  elements.menuButton?.addEventListener("click", () => {
    if (window.matchMedia("(max-width: 980px)").matches) {
      elements.sidebar?.classList.remove("open");
      elements.backdrop?.classList.remove("open");
      return;
    }
    document.body.classList.toggle("sidebar-collapsed");
    syncSidebarState();
    window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  });
  elements.mobileMenuButton?.addEventListener("click", () => {
    elements.sidebar?.classList.toggle("open");
    elements.backdrop?.classList.toggle("open");
  });
  elements.backdrop?.addEventListener("click", () => {
    elements.sidebar?.classList.remove("open");
    elements.backdrop?.classList.remove("open");
  });
}

async function syncFeatureAvailability() {
  const snapshot = await loadFeatureModules({ force: true });
  applyFeatureGating(snapshot);
  const flowEnabled = isModuleEffective(snapshot, "flow");
  if (elements.featureDisabledNotice) elements.featureDisabledNotice.hidden = flowEnabled;
  if (!flowEnabled) {
    elements.tabButtons.forEach((button) => { button.disabled = true; });
    elements.refreshButton?.setAttribute("disabled", "disabled");
  }
  return flowEnabled;
}

bindInteractions();
setTabVisual(state.activeTab);
syncSidebarState();
syncPermissions();
initAccountUI({
  button: elements.accountButton,
  avatar: elements.userAvatar,
  name: elements.userName,
  onToast: notify,
  onUserChanged: () => {
    syncPermissions();
  },
});

installUserChangeRefresh();
void applyNavigationFeatureGating();
void syncFeatureAvailability().then(async (flowEnabled) => {
  if (!flowEnabled) return;
  await refreshAll({ silent: true });
  if (state.activeTab === "inbound") inboundView.activate({ focus: true });
}).catch(async () => {
  await refreshAll({ silent: true });
  if (state.activeTab === "inbound") inboundView.activate({ focus: true });
});
