/** 工艺与资源主入口：页签切换、主数据加载、账号权限与全局刷新。 */
import { initAccountUI } from "../shared/account.js";
import { getCurrentUser } from "../shared/auth.js";
import { confirmDialog } from "../shared/modal.js";
import { applyFeatureGating, applyNavigationFeatureGating, installUserChangeRefresh, isModuleEffective, loadFeatureModules } from "../shared/feature-modules.js";
import { escapeHtml } from "./shared.js";
import { store } from "./resource-store.js";
import { SIMPLE_CONFIGS, SimpleResourceView } from "./simple-views.js";
import { ProcessesView } from "./processes-view.js";
import { ProgramsView } from "./programs-view.js";

const TABS = ["processes", "steps", "programs", "components", "devices", "fixtures", "trays"];
const EDIT_ROLES = new Set(["admin", "engineer"]);
const state = {
  activeTab: sessionStorage.getItem("mes_process_resources_tab") || "processes",
  featureSnapshot: null,
};

const elements = {
  sidebar: document.querySelector(".sidebar"),
  backdrop: document.querySelector(".sidebar-backdrop"),
  menuButton: document.querySelector(".sidebar [data-menu-toggle]"),
  mobileMenuButton: document.querySelector("[data-mobile-menu-toggle]"),
  refreshButton: document.querySelector("#refresh-resources"),
  accountButton: document.querySelector("#account-button"),
  userAvatar: document.querySelector("#user-avatar"),
  userName: document.querySelector("#user-name"),
  toasts: document.querySelector("#toast-stack"),
  readonlyNotice: document.querySelector("#resource-readonly-notice"),
  tabButtons: [...document.querySelectorAll("[data-resource-tab]")],
  viewContainer: document.querySelector("#resource-view"),
};

function notify(message, tone = "info") {
  if (!message || !elements.toasts) return;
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

function isEditable() {
  return EDIT_ROLES.has(getCurrentUser()?.role);
}

const app = {
  isEditable,
  isFeatureEnabled: (key) => {
    if (!state.featureSnapshot) return true;
    return isModuleEffective(state.featureSnapshot, key);
  },
  notify,
  confirm: confirmDialog,
  reload: () => refreshAll({ silent: true }),
};

const views = {
  processes: new ProcessesView({ container: elements.viewContainer, store, app }),
  steps: new SimpleResourceView({ container: elements.viewContainer, store, app, config: SIMPLE_CONFIGS.steps }),
  programs: new ProgramsView({ container: elements.viewContainer, store, app }),
  components: new SimpleResourceView({ container: elements.viewContainer, store, app, config: SIMPLE_CONFIGS.components }),
  devices: new SimpleResourceView({ container: elements.viewContainer, store, app, config: SIMPLE_CONFIGS.devices }),
  fixtures: new SimpleResourceView({ container: elements.viewContainer, store, app, config: SIMPLE_CONFIGS.fixtures }),
  trays: new SimpleResourceView({ container: elements.viewContainer, store, app, config: SIMPLE_CONFIGS.trays }),
};

function renderTabs() {
  elements.tabButtons.forEach((button) => {
    const active = button.dataset.resourceTab === state.activeTab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
    button.tabIndex = active ? 0 : -1;
  });
}

function activateTab(name) {
  let tab = TABS.includes(name) ? name : "processes";
  if (tab === "programs" && !app.isFeatureEnabled("program_manage")) tab = "processes";
  state.activeTab = tab;
  sessionStorage.setItem("mes_process_resources_tab", tab);
  renderTabs();
  views[tab]?.render();
}

function syncPermissions() {
  if (elements.readonlyNotice) elements.readonlyNotice.hidden = isEditable();
}

async function refreshAll({ silent = false } = {}) {
  if (store.loading) return;
  store.loading = true;
  if (elements.refreshButton) elements.refreshButton.disabled = true;
  try {
    state.featureSnapshot = await loadFeatureModules({ force: true });
    applyFeatureGating(state.featureSnapshot);
    await store.load();
    for (const view of Object.values(views)) view.reset();
    activateTab(state.activeTab);
    if (!silent) notify("主数据已刷新", "info");
  } catch (error) {
    const message = error.message || String(error);
    notify(`读取主数据失败：${message}`, "error");
    if (!store.loaded && elements.viewContainer) {
      elements.viewContainer.innerHTML = '<div class="empty-state">读取主数据失败，请稍后重试</div>';
    }
  } finally {
    store.loading = false;
    if (elements.refreshButton) elements.refreshButton.disabled = false;
  }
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
  elements.tabButtons.forEach((button, index) => {
    button.addEventListener("click", () => activateTab(button.dataset.resourceTab));
    button.addEventListener("keydown", (event) => {
      if (!elements.tabButtons.length || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      let nextIndex = index;
      if (event.key === "ArrowRight") nextIndex = (index + 1) % elements.tabButtons.length;
      else if (event.key === "ArrowLeft") nextIndex = (index - 1 + elements.tabButtons.length) % elements.tabButtons.length;
      else if (event.key === "Home") nextIndex = 0;
      else if (event.key === "End") nextIndex = elements.tabButtons.length - 1;
      const next = elements.tabButtons[nextIndex];
      activateTab(next.dataset.resourceTab);
      next.focus();
    });
  });
  elements.refreshButton?.addEventListener("click", () => refreshAll({ silent: false }));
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
}

bindInteractions();
syncSidebarState();
syncPermissions();
renderTabs();
initAccountUI({
  button: elements.accountButton,
  avatar: elements.userAvatar,
  name: elements.userName,
  onToast: notify,
  onUserChanged: () => {
    state.featureSnapshot = null;
    for (const view of Object.values(views)) view.reset();
    syncPermissions();
    void refreshAll({ silent: true });
  },
});
installUserChangeRefresh();
void applyNavigationFeatureGating();
refreshAll({ silent: true });