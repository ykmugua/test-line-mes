/** 产品查询主入口：页签、账号与两个查询视图。 */
import { initAccountUI } from "../shared/account.js";
import { escapeHtml } from "../shared/format.js";
import { FlowQueryView } from "./flow-query.js";
import { ReportQueryView } from "./report-query.js";
import { applyFeatureGating, applyNavigationFeatureGating, installUserChangeRefresh, isModuleEffective, loadFeatureModules } from "../shared/feature-modules.js";

const state = {
  activeTab: sessionStorage.getItem("mes_product_query_tab") || "flow",
};

const elements = {
  sidebar: document.querySelector(".sidebar"),
  backdrop: document.querySelector(".sidebar-backdrop"),
  menuButton: document.querySelector(".sidebar [data-menu-toggle]"),
  mobileMenuButton: document.querySelector("[data-mobile-menu-toggle]"),
  refreshButton: document.querySelector("#refresh-product-query"),
  accountButton: document.querySelector("#account-button"),
  userAvatar: document.querySelector("#user-avatar"),

  userName: document.querySelector("#user-name"),
  toasts: document.querySelector("#toast-stack"),
  tabButtons: [...document.querySelectorAll("[data-pq-tab]")],
  tabPanels: [...document.querySelectorAll("[data-pq-panel]")],
  unavailable: document.querySelector("#product-query-unavailable"),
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

const flowView = new FlowQueryView({
  root: document.querySelector('[data-pq-panel="flow"]'),
  onToast: showToast,
});
const reportView = new ReportQueryView({
  root: document.querySelector('[data-pq-panel="report"]'),
  onToast: showToast,
});

let flowEnabled = true;
let testReportEnabled = true;

function availableTabs() {
  const tabs = [];
  if (flowEnabled) tabs.push("flow");
  if (testReportEnabled) tabs.push("report");
  return tabs;
}

function activeView() {
  if (state.activeTab === "report" && testReportEnabled) return reportView;
  if (state.activeTab === "flow" && flowEnabled) return flowView;
  return null;
}

function showUnavailableState() {
  state.activeTab = "";
  if (elements.unavailable) elements.unavailable.hidden = false;
  elements.tabButtons.forEach((button) => {
    button.classList.remove("active");
    button.setAttribute("aria-selected", "false");
  });
  elements.tabPanels.forEach((panel) => {
    panel.classList.remove("active");
    panel.hidden = true;
  });
}

function activateTab(name) {
  const available = availableTabs();
  if (!available.length) {
    showUnavailableState();
    return;
  }
  if (elements.unavailable) elements.unavailable.hidden = true;
  let tab = ["flow", "report"].includes(name) ? name : "";
  if (!available.includes(tab)) tab = available[0];
  state.activeTab = tab;
  sessionStorage.setItem("mes_product_query_tab", tab);
  elements.tabButtons.forEach((button) => {
    const active = button.dataset.pqTab === tab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  elements.tabPanels.forEach((panel) => {
    const active = panel.dataset.pqPanel === tab;
    panel.classList.toggle("active", active);
    panel.hidden = !active;
  });
  if (tab === "report" && testReportEnabled) reportView.ensureLoaded();
}

let sidebarStateReady = false;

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
    button.addEventListener("click", () => activateTab(button.dataset.pqTab));
  });
  elements.menuButton?.addEventListener("click", () => {
    if (window.matchMedia("(max-width: 980px)").matches) {
      elements.sidebar.classList.remove("open");
      elements.backdrop.classList.remove("open");
      return;
    }
    sidebarStateReady = true;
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
    if (!activeView()) {
      showToast("当前没有可用的产品查询功能", "info");
      return;
    }
    elements.refreshButton.disabled = true;
    try {
      if (state.activeTab === "report") await reportView.refresh();
      else await flowView.refresh();
      showToast("产品查询数据已刷新", "info");
    } finally {
      elements.refreshButton.disabled = false;
    }
  });
}

async function syncFeatureAvailability() {
  const snapshot = await loadFeatureModules({ force: true });
  applyFeatureGating(snapshot);
  flowEnabled = isModuleEffective(snapshot, "flow");
  testReportEnabled = isModuleEffective(snapshot, "test_report");
  flowView.setCapabilities({ testReportEnabled });

  const flowTab = elements.tabButtons.find((button) => button.dataset.pqTab === "flow");
  const reportTab = elements.tabButtons.find((button) => button.dataset.pqTab === "report");
  if (flowTab) {
    flowTab.disabled = !flowEnabled;
    flowTab.title = flowEnabled ? "" : "工件流转功能已关闭";
  }
  if (reportTab) {
    reportTab.disabled = !testReportEnabled;
    reportTab.title = testReportEnabled ? "" : "测试报告功能已关闭";
  }
  if (!availableTabs().length) {
    showUnavailableState();
    return;
  }
  activateTab(state.activeTab);
  if (flowEnabled) flowView.init();
}
bindInteractions();
syncSidebarState();
initAccountUI({
  button: elements.accountButton,
  avatar: elements.userAvatar,
  name: elements.userName,
  onToast: showToast,
});
installUserChangeRefresh();
void applyNavigationFeatureGating();
void syncFeatureAvailability().catch(() => {
  activateTab(state.activeTab);
  flowView.init();
});
