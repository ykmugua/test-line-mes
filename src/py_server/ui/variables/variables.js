/** 开放性变量：三层路径维护、JSON 值编辑、层级视图与接口示例。 */
import { api } from "../shared/api.js";
import { initAccountUI } from "../shared/account.js";
import { getCurrentUser } from "../shared/auth.js";
import { escapeHtml, formatDateTime } from "../shared/format.js";
import { confirmDialog } from "../shared/modal.js";
import { applyNavigationFeatureGating, installUserChangeRefresh } from "../shared/feature-modules.js";

const EDIT_ROLES = new Set(["admin", "engineer"]);

const state = {
  rows: [],
  tree: {},
  loaded: false,
  loading: false,
  saving: false,
  creating: false,
  drafts: new Map(),
  activeTab: "tree",
};

const elements = {
  sidebar: document.querySelector(".sidebar"),
  backdrop: document.querySelector(".sidebar-backdrop"),
  menuButton: document.querySelector(".sidebar [data-menu-toggle]"),
  mobileMenuButton: document.querySelector("[data-mobile-menu-toggle]"),
  refreshButton: document.querySelector("#refresh-variables"),
  accountButton: document.querySelector("#account-button"),
  userAvatar: document.querySelector("#user-avatar"),
  userName: document.querySelector("#user-name"),
  toasts: document.querySelector("#toast-stack"),
  readonlyNotice: document.querySelector("#variable-readonly-notice"),
  createCard: document.querySelector("#variable-create-card"),
  createForm: document.querySelector("#variable-create-form"),
  createPath: document.querySelector("#variable-create-path"),
  createValue: document.querySelector("#variable-create-value"),
  createSubmit: document.querySelector("#variable-create-submit"),
  createPreview: document.querySelector("#variable-create-preview"),
  createError: document.querySelector("#variable-create-error"),
  listMeta: document.querySelector("#variable-list-meta"),
  resetEdits: document.querySelector("#variable-reset-edits"),
  saveEdits: document.querySelector("#variable-save-edits"),
  table: document.querySelector("#variable-table"),
  listError: document.querySelector("#variable-list-error"),
  tabs: [...document.querySelectorAll("[data-variable-tab]")],
  panels: [...document.querySelectorAll("[data-variable-panel]")],
  tree: document.querySelector("#variable-tree"),
  apiQuery: document.querySelector("#variable-api-query"),
  apiUpdate: document.querySelector("#variable-api-update"),
  copyButtons: [...document.querySelectorAll("[data-copy-api]")],
};

function showToast(message, tone = "info") {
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

function canEditVariables() {
  return EDIT_ROLES.has(getCurrentUser()?.role);
}

function unwrap(payload) {
  if (payload && typeof payload === "object") {
    if ("success" in payload) {
      if (!payload.success) {
        throw new Error(payload.message || `请求失败（code ${payload.code}）`);
      }
      return payload.data;
    }
    if ("code" in payload) {
      if (Number(payload.code) !== 0) {
        throw new Error(payload.msg || payload.message || `请求失败（code ${payload.code}）`);
      }
      return payload.data;
    }
  }
  return payload;
}

function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function rawJson(value) {
  const text = JSON.stringify(value);
  return text === undefined ? "null" : text;
}

function typeLabel(value) {
  if (value === null) return "null";
  if (Array.isArray(value)) return "array";
  const type = typeof value;
  return ["string", "number", "boolean", "object"].includes(type) ? type : "unknown";
}

function typeClass(value) {
  return `type-${typeLabel(value)}`;
}

function parseJsonInput(text) {
  const trimmed = String(text ?? "").trim();
  if (!trimmed) return { ok: true, value: null };
  try {
    return { ok: true, value: JSON.parse(trimmed) };
  } catch (error) {
    return { ok: false, error: `JSON 格式不正确：${error.message}` };
  }
}

function formatTimestamp(value) {
  if (!value) return "-";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : formatDateTime(date);
}

function dirtyEntries() {
  const rowByName = new Map(state.rows.map((row) => [row.name, row]));
  return [...state.drafts.entries()].filter(([name, text]) => {
    const row = rowByName.get(name);
    return row && text !== rawJson(row.value);
  });
}

function renderListMeta() {
  if (!elements.listMeta) return;
  if (!state.loaded) {
    elements.listMeta.textContent = state.loading ? "加载中..." : "等待加载";
    return;
  }
  const total = state.rows.length;
  const dirtyCount = dirtyEntries().length;
  let text = total ? `共 ${total} 条变量` : "暂无变量";
  if (dirtyCount) text += ` · 已修改 ${dirtyCount} 项`;
  elements.listMeta.textContent = text;
}

function renderList() {
  if (!elements.table) return;
  renderListMeta();
  if (!state.loaded) {
    elements.table.innerHTML = '<div class="empty-state compact">正在加载变量...</div>';
    return;
  }
  const editable = canEditVariables();
  if (!state.rows.length) {
    elements.table.innerHTML = `<div class="empty-state">${editable ? "暂无变量，请在上方新增" : "暂无变量"}</div>`;
    return;
  }
  const rows = state.rows;
  const rowByName = new Map(state.rows.map((row) => [row.name, row]));
  const header = editable
    ? "<tr><th>路径</th><th>类型</th><th>当前值（JSON）</th><th>更新时间</th><th>操作</th></tr>"
    : "<tr><th>路径</th><th>类型</th><th>当前值（JSON）</th><th>更新时间</th></tr>";
  const body = rows.map((row) => {
    const draft = state.drafts.get(row.name);
    const original = rawJson(row.value);
    const inputValue = draft !== undefined ? draft : original;
    const dirty = draft !== undefined && draft !== original;
    const valueCell = editable
      ? `<div class="variable-value-editor">
           <input class="variable-value-input" type="text" value="${escapeHtml(inputValue)}" data-variable-input="${escapeHtml(row.name)}" aria-label="${escapeHtml(row.name)} 的 JSON 值" spellcheck="false">
           <div class="variable-row-error" role="alert"></div>
         </div>`
      : `<code class="variable-value-code">${escapeHtml(original)}</code>`;
    const actionCell = editable
      ? `<td><button class="btn small danger" type="button" data-variable-delete="${escapeHtml(row.name)}">删除</button></td>`
      : "";
    return `<tr class="${dirty ? "is-dirty" : ""}">
      <td><code class="variable-path" title="${escapeHtml(row.name)}">${escapeHtml(row.name)}</code></td>
      <td><span class="variable-type ${typeClass(row.value)}">${escapeHtml(typeLabel(row.value))}</span></td>
      <td>${valueCell}</td>
      <td class="variable-updated">${escapeHtml(formatTimestamp(row.updated_at))}</td>
      ${actionCell}
    </tr>`;
  }).join("");
  elements.table.innerHTML = `
    <div class="table-scroll variable-table-scroll">
      <table class="data-table variable-table">
        <thead>${header}</thead>
        <tbody>${body}</tbody>
      </table>
    </div>`;

  elements.table.querySelectorAll("[data-variable-input]").forEach((input) => {
    input.addEventListener("input", () => {
      const name = input.dataset.variableInput;
      const row = rowByName.get(name);
      if (!row) return;
      const dirty = input.value !== rawJson(row.value);
      if (dirty) state.drafts.set(name, input.value);
      else state.drafts.delete(name);
      input.closest("tr")?.classList.toggle("is-dirty", dirty);
      input.classList.remove("is-invalid");
      const errorEl = input.closest(".variable-value-editor")?.querySelector(".variable-row-error");
      if (errorEl) errorEl.textContent = "";
      syncActionButtons();
    });
  });
  elements.table.querySelectorAll("[data-variable-delete]").forEach((button) => {
    button.addEventListener("click", () => deleteVariable(button.dataset.variableDelete));
  });
}

function syncActionButtons() {
  const editable = canEditVariables();
  const dirtyCount = dirtyEntries().length;
  if (elements.saveEdits) {
    elements.saveEdits.hidden = !editable;
    elements.saveEdits.disabled = !editable || dirtyCount === 0 || state.saving;
    elements.saveEdits.textContent = state.saving ? "保存中..." : dirtyCount ? `保存修改（${dirtyCount}）` : "保存修改";
  }
  if (elements.resetEdits) {
    elements.resetEdits.hidden = !editable || dirtyCount === 0;
    elements.resetEdits.disabled = state.saving;
  }
  elements.table?.querySelectorAll("[data-variable-delete]").forEach((button) => {
    button.disabled = state.saving;
  });
  renderListMeta();
}

function syncPermissions() {
  const editable = canEditVariables();
  if (elements.createCard) elements.createCard.hidden = !editable;
  if (elements.readonlyNotice) elements.readonlyNotice.hidden = editable;
  if (!editable) {
    state.drafts.clear();
    if (elements.createError) elements.createError.textContent = "";
  }
  renderList();
  syncActionButtons();
}

function renderAll() {
  syncPermissions();
  renderTree();
  renderApiExamples();
}

function renderTreeNode(key, value) {
  if (isPlainObject(value)) {
    const entries = Object.entries(value);
    return `<details class="tree-group" open>
      <summary><span class="tree-key">${escapeHtml(key)}</span><span class="tree-count">${entries.length}</span></summary>
      <div class="tree-children">${entries.map(([childKey, childValue]) => renderTreeNode(childKey, childValue)).join("")}</div>
    </details>`;
  }
  return `<div class="tree-leaf">
    <span class="tree-key">${escapeHtml(key)}</span>
    <span class="variable-type ${typeClass(value)}">${escapeHtml(typeLabel(value))}</span>
    <code class="tree-value">${escapeHtml(rawJson(value))}</code>
  </div>`;
}

function renderTree() {
  if (!elements.tree) return;
  if (!state.loaded) {
    elements.tree.innerHTML = '<div class="empty-state compact">正在加载变量...</div>';
    return;
  }
  const entries = isPlainObject(state.tree) ? Object.entries(state.tree) : [];
  if (!entries.length) {
    elements.tree.innerHTML = '<div class="empty-state compact">暂无变量</div>';
    return;
  }
  elements.tree.innerHTML = entries.map(([key, value]) => renderTreeNode(key, value)).join("");
}

function renderApiExamples() {
  const origin = window.location.origin;
  if (elements.apiQuery) {
    elements.apiQuery.textContent = `curl "${origin}/api/open-variables/query?path=line1.status.ready"`;
  }
  if (elements.apiUpdate) {
    elements.apiUpdate.textContent = [
      `curl -X PATCH "${origin}/api/open-variables/update" \\`,
      '  -H "Content-Type: application/json" \\',
      `  -d '{"set":{"line1.status.ready":true},"delete":["line1.status.old"]}'`,
    ].join("\n");
  }
}

function activateTab(name) {
  const tab = ["tree", "api"].includes(name) ? name : "tree";
  state.activeTab = tab;
  elements.tabs.forEach((button) => {
    const active = button.dataset.variableTab === tab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
    button.tabIndex = active ? 0 : -1;
  });
  elements.panels.forEach((panel) => {
    const active = panel.dataset.variablePanel === tab;
    panel.classList.toggle("active", active);
    panel.hidden = !active;
  });
}

async function refreshAll({ silent = false } = {}) {
  if (state.loading) return;
  state.loading = true;
  if (elements.refreshButton) elements.refreshButton.disabled = true;
  try {
    const [listPayload, treePayload] = await Promise.all([
      api.get("/api/ui/open-variables"),
      api.get("/api/open-variables/query"),
    ]);
    const rows = unwrap(listPayload);
    const tree = unwrap(treePayload);
    state.rows = Array.isArray(rows) ? rows : [];
    state.tree = isPlainObject(tree) ? tree : {};
    state.loaded = true;
    state.drafts.clear();
    if (elements.listError) elements.listError.textContent = "";
    renderAll();
    if (!silent) showToast("变量数据已刷新", "info");
  } catch (error) {
    const message = error.message || String(error);
    if (elements.listError) elements.listError.textContent = `读取变量失败：${message}`;
    if (elements.listMeta) elements.listMeta.textContent = "读取失败";
    if (!state.loaded) {
      if (elements.table) elements.table.innerHTML = '<div class="empty-state compact">读取失败，请稍后重试</div>';
      if (elements.tree) elements.tree.innerHTML = '<div class="empty-state compact">读取失败，请稍后重试</div>';
    }
    showToast(`读取变量失败：${message}`, "error");
  } finally {
    state.loading = false;
    if (elements.refreshButton) elements.refreshButton.disabled = false;
  }
}

function updateCreatePreview() {
  if (!elements.createPreview) return;
  const rawPath = elements.createPath?.value.trim() || "";
  if (!rawPath) {
    elements.createPreview.textContent = "";
    return;
  }
  elements.createPreview.innerHTML = `将创建：<code>${escapeHtml(rawPath)}</code>`;
  if (elements.createError) elements.createError.textContent = "";
}

async function createVariable() {
  if (!canEditVariables() || state.creating) return;
  const setError = (message) => {
    if (elements.createError) elements.createError.textContent = message || "";
  };
  setError("");
  const rawPath = elements.createPath?.value.trim() || "";
  if (!rawPath) {
    setError("请输入变量路径");
    elements.createPath?.focus();
    return;
  }
  const parts = rawPath.split(".").map((part) => part.trim());
  if (parts.length > 3) {
    setError("路径最多三层");
    return;
  }
  if (parts.some((part) => !part)) {
    setError("路径不能包含空层级");
    return;
  }
  const path = parts.join(".");
  if (state.rows.some((row) => row.name === path)) {
    setError(`路径 ${path} 已存在，请在变量列表中修改`);
    return;
  }
  const conflict = state.rows.find((row) => row.name.startsWith(`${path}.`) || path.startsWith(`${row.name}.`));
  if (conflict) {
    setError(`路径与现有变量 ${conflict.name} 冲突：父路径和子路径不能同时作为叶子`);
    return;
  }
  const parsed = parseJsonInput(elements.createValue?.value ?? "");
  if (!parsed.ok) {
    setError(parsed.error);
    elements.createValue?.focus();
    return;
  }
  state.creating = true;
  if (elements.createSubmit) {
    elements.createSubmit.disabled = true;
    elements.createSubmit.textContent = "正在新增...";
  }
  try {
    const payload = await api.patch("/api/open-variables/update", { set: { [path]: parsed.value } });
    unwrap(payload);
    showToast("变量已新增", "success");
    if (elements.createPath) elements.createPath.value = "";
    if (elements.createValue) elements.createValue.value = "";
    updateCreatePreview();
    await refreshAll({ silent: true });
    elements.createPath?.focus();
  } catch (error) {
    const message = error.message || String(error);
    setError(`新增变量失败：${message}`);
    showToast(`新增变量失败：${message}`, "error");
  } finally {
    state.creating = false;
    if (elements.createSubmit) {
      elements.createSubmit.disabled = false;
      elements.createSubmit.textContent = "新增变量";
    }
  }
}

async function saveEdits() {
  if (!canEditVariables() || state.saving) return;
  const rowByName = new Map(state.rows.map((row) => [row.name, row]));
  const inputByName = new Map(
    [...(elements.table?.querySelectorAll("[data-variable-input]") || [])].map((input) => [input.dataset.variableInput, input]),
  );
  elements.table?.querySelectorAll(".variable-value-input").forEach((input) => input.classList.remove("is-invalid"));
  elements.table?.querySelectorAll(".variable-row-error").forEach((el) => { el.textContent = ""; });
  const set = {};
  const invalidNames = [];
  let firstInvalid = null;
  for (const [name, text] of state.drafts.entries()) {
    const row = rowByName.get(name);
    if (!row || text === rawJson(row.value)) continue;
    const parsed = parseJsonInput(text);
    const input = inputByName.get(name);
    const errorEl = input?.closest(".variable-value-editor")?.querySelector(".variable-row-error");
    if (!parsed.ok) {
      invalidNames.push(name);
      if (input) {
        input.classList.add("is-invalid");
        if (!firstInvalid) firstInvalid = input;
      }
      if (errorEl) errorEl.textContent = parsed.error;
      continue;
    }
    set[name] = parsed.value;
  }
  if (invalidNames.length) {
    const hiddenHint = !firstInvalid ? `（${invalidNames.slice(0, 2).join("、")} 当前被筛选隐藏）` : "";
    showToast(`有 ${invalidNames.length} 个变量的 JSON 值格式不正确${hiddenHint}`, "error");
    firstInvalid?.focus();
    return;
  }
  const names = Object.keys(set);
  if (!names.length) {
    state.drafts.clear();
    renderList();
    syncActionButtons();
    return;
  }
  state.saving = true;
  syncActionButtons();
  try {
    const payload = await api.patch("/api/open-variables/update", { set });
    unwrap(payload);
    showToast(`已保存 ${names.length} 个变量的修改`, "success");
    state.drafts.clear();
    await refreshAll({ silent: true });
  } catch (error) {
    showToast(`保存变量失败：${error.message || error}`, "error");
  } finally {
    state.saving = false;
    syncActionButtons();
  }
}

async function deleteVariable(name) {
  if (!name || !canEditVariables() || state.saving) return;
  const confirmed = await confirmDialog({
    title: "确认删除变量",
    message: `确定删除变量 ${name} 吗？\n删除后设备将无法再读写该变量，操作不可撤销。`,
    confirmLabel: "确认删除",
    danger: true,
  });
  if (!confirmed) return;
  try {
    const payload = await api.patch("/api/open-variables/update", { delete: [name] });
    unwrap(payload);
    showToast("变量已删除", "success");
    state.drafts.delete(name);
    await refreshAll({ silent: true });
  } catch (error) {
    showToast(`删除变量失败：${error.message || error}`, "error");
  }
}

async function copyApiExample(kind) {
  const text = kind === "query" ? elements.apiQuery?.textContent : elements.apiUpdate?.textContent;
  if (!text) return;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const textarea = document.createElement("textarea");
      textarea.value = text;
      textarea.setAttribute("readonly", "");
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.appendChild(textarea);
      textarea.select();
      const copied = document.execCommand("copy");
      textarea.remove();
      if (!copied) throw new Error("copy failed");
    }
    showToast("接口示例已复制", "success");
  } catch {
    showToast("复制失败，请手动选择文本", "error");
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
  elements.refreshButton?.addEventListener("click", () => refreshAll({ silent: false }));
  elements.createPath?.addEventListener("input", updateCreatePreview);
  elements.createValue?.addEventListener("input", () => {
    if (elements.createError) elements.createError.textContent = "";
  });
  elements.createForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    createVariable();
  });
  elements.saveEdits?.addEventListener("click", () => saveEdits());
  elements.resetEdits?.addEventListener("click", () => {
    state.drafts.clear();
    renderList();
    syncActionButtons();
  });
  elements.tabs.forEach((button, index) => {
    button.addEventListener("click", () => activateTab(button.dataset.variableTab));
    button.addEventListener("keydown", (event) => {
      if (!elements.tabs.length || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      let nextIndex = index;
      if (event.key === "ArrowRight") nextIndex = (index + 1) % elements.tabs.length;
      else if (event.key === "ArrowLeft") nextIndex = (index - 1 + elements.tabs.length) % elements.tabs.length;
      else if (event.key === "Home") nextIndex = 0;
      else if (event.key === "End") nextIndex = elements.tabs.length - 1;
      const next = elements.tabs[nextIndex];
      activateTab(next.dataset.variableTab);
      next.focus();
    });
  });
  elements.copyButtons.forEach((button) => {
    button.addEventListener("click", () => copyApiExample(button.dataset.copyApi));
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
}

bindInteractions();
syncSidebarState();
activateTab(state.activeTab);
renderApiExamples();
initAccountUI({
  button: elements.accountButton,
  avatar: elements.userAvatar,
  name: elements.userName,
  onToast: showToast,
  onUserChanged: async () => {
    state.drafts.clear();
    await refreshAll({ silent: true });
  },
});
refreshAll({ silent: true });
syncPermissions();
installUserChangeRefresh();
void applyNavigationFeatureGating();