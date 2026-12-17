/** 产品查询主入口：页签、账号与两个查询视图。 */
import { initAccountUI } from "../shared/account.js";
import { escapeHtml } from "../shared/format.js";
import { FlowQueryView } from "./flow-query.js";
import { ReportQueryView } from "./report-query.js";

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

function activeView() {
  return state.activeTab === "report" ? reportView : flowView;
}


function activateTab(name) {
  const tab = ["flow", "report"].includes(name) ? name : "flow";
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
  if (tab === "report") reportView.ensureLoaded();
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

bindInteractions();
syncSidebarState();
initAccountUI({
  button: elements.accountButton,
  avatar: elements.userAvatar,
  name: elements.userName,
  onToast: showToast,
});
activateTab(state.activeTab);
flowView.init();
