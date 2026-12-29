/** 功能模块配置页：作用域选择、继承/生效展示、管理员即时保存与审计。 */
import { api } from "../shared/api.js";
import { initAccountUI } from "../shared/account.js";
import { getCurrentUser } from "../shared/auth.js";
import { escapeHtml, formatDateTime } from "../shared/format.js";
import {
  applyNavigationFeatureGating,
  clearFeatureModuleCache,
  installUserChangeRefresh,
} from "../shared/feature-modules.js";

const SCOPE_LABELS = { global: "全局", process: "工艺", step: "工序" };
const CATEGORY_LABELS = { capability: "能力模块", validation: "校验模块", action: "动作模块" };

const state = {
  master: { processes: [], steps: [] },
  snapshot: null,
  audit: [],
  scopeType: "global",
  processCode: "",
  stepNo: "",
  loading: false,
};

const elements = {
  sidebar: document.querySelector(".sidebar"),
  backdrop: document.querySelector(".sidebar-backdrop"),
  menuButton: document.querySelector(".sidebar [data-menu-toggle]"),
  mobileMenuButton: document.querySelector("[data-mobile-menu-toggle]"),
  refreshButton: document.querySelector("#refresh-feature-modules"),
  accountButton: document.querySelector("#account-button"),
  userAvatar: document.querySelector("#user-avatar"),
  userName: document.querySelector("#user-name"),
  toasts: document.querySelector("#toast-stack"),
  readonlyNotice: document.querySelector("#feature-readonly-notice"),
  readonlyText: document.querySelector("#feature-readonly-text"),
  scopeType: document.querySelector("#feature-scope-type"),
  processField: document.querySelector("#feature-process-field"),
  processSelect: document.querySelector("#feature-process-code"),
  stepField: document.querySelector("#feature-step-field"),
  stepSelect: document.querySelector("#feature-step-no"),
  contextSummary: document.querySelector("#feature-context-summary"),
  moduleError: document.querySelector("#feature-module-error"),
  moduleList: document.querySelector("#feature-module-list"),
  auditBody: document.querySelector("#feature-audit-body"),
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

function isAdmin() {
  return getCurrentUser()?.role === "admin";
}

function scopeTarget() {
  if (state.scopeType === "global") return { valid: true, scope_id: "" };
  if (state.scopeType === "process") {
    return { valid: Boolean(state.processCode), scope_id: state.processCode };
  }
  return { valid: Boolean(state.stepNo), scope_id: state.stepNo };
}

function contextParams() {
  if (state.scopeType === "global") return { processCode: "", stepNo: "" };
  if (state.scopeType === "process") return { processCode: state.processCode, stepNo: "" };
  return { processCode: state.processCode, stepNo: state.stepNo };
}

function populateMasterSelects() {
  const processes = [...state.master.processes].sort((a, b) => String(a.process_code).localeCompare(String(b.process_code)));
  const steps = [...state.master.steps].sort((a, b) => String(a.step_no).localeCompare(String(b.step_no), undefined, { numeric: true }));
  elements.processSelect.innerHTML = '<option value="">全部 / 不指定</option>' + processes.map((item) =>
    `<option value="${escapeHtml(item.process_code)}">${escapeHtml(item.process_code)}${item.process_name ? ` · ${escapeHtml(item.process_name)}` : ""}</option>`
  ).join("");
  elements.stepSelect.innerHTML = '<option value="">全部 / 不指定</option>' + steps.map((item) =>
    `<option value="${escapeHtml(item.step_no)}">${escapeHtml(item.step_no)}${item.step_name ? ` · ${escapeHtml(item.step_name)}` : ""}</option>`
  ).join("");
  if (!state.processCode && processes.length) state.processCode = String(processes[0].process_code || "");
  if (!state.stepNo && steps.length) state.stepNo = String(steps[0].step_no || "");
  elements.processSelect.value = state.processCode;
  elements.stepSelect.value = state.stepNo;
}

function syncScopeControls() {
  if (state.scopeType === "process" && !state.processCode && state.master.processes.length) {
    state.processCode = String(state.master.processes[0].process_code || "");
  }
  if (state.scopeType === "step") {
    if (!state.processCode && state.master.processes.length) {
      state.processCode = String(state.master.processes[0].process_code || "");
    }
    if (!state.stepNo && state.master.steps.length) {
      state.stepNo = String(state.master.steps[0].step_no || "");
    }
  }
  elements.processSelect.value = state.processCode;
  elements.stepSelect.value = state.stepNo;
  elements.processField?.classList.toggle("is-scope-hidden", state.scopeType === "global");
  elements.stepField?.classList.toggle("is-scope-hidden", state.scopeType !== "step");
}

function renderReadonlyNotice() {
  const role = getCurrentUser()?.role || "guest";
  if (isAdmin()) {
    elements.readonlyNotice.hidden = true;
    return;
  }
  elements.readonlyNotice.hidden = false;
  elements.readonlyText.textContent = role === "engineer"
    ? "工程师可查看全部配置、生效来源和审计历史；修改保存由管理员执行。"
    : "当前账号不可修改功能模块配置；如需修改，请使用管理员账号登录。";
}

function renderContextSummary() {
  const target = scopeTarget();
  const base = state.scopeType === "global"
    ? "当前查看全局作用域；能力模块仅支持全局配置。"
    : state.scopeType === "process"
      ? `当前查看工艺作用域：${state.processCode || "未选择工艺"}。`
      : `当前查看工序作用域：${state.stepNo || "未选择工序"}${state.processCode ? `（工艺上下文 ${state.processCode}）` : ""}。`;
  elements.contextSummary.textContent = `${base}${target.valid ? "" : " 请选择具体作用域对象后才能保存覆盖。"}`;
}

function valueText(value) {
  if (value === null || value === undefined) return "继承";
  return value ? "开启" : "关闭";
}

function auditValueText(value) {
  if (value === null || value === undefined) return "无覆盖";
  return value ? "开启" : "关闭";
}

function formatTimestamp(value) {
  if (!value) return "-";
  const normalized = String(value).replaceAll("/", "-").replace(" ", "T");
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? String(value) : formatDateTime(date);
}

function scopeAuditLabel(row) {
  const label = SCOPE_LABELS[row.scope_type] || row.scope_type || "";
  return row.scope_type === "global" ? label : `${label} ${row.scope_id || ""}`.trim();
}

function renderAudit() {
  if (!state.audit.length) {
    elements.auditBody.innerHTML = '<tr><td colspan="6">暂无审计记录</td></tr>';
    return;
  }
  elements.auditBody.innerHTML = state.audit.map((row) => `
    <tr>
      <td>${escapeHtml(formatTimestamp(row.changed_at))}</td>
      <td><strong>${escapeHtml(row.module_name || row.module_key || "")}</strong><div class="feature-module-key">${escapeHtml(row.module_key || "")}</div></td>
      <td>${escapeHtml(scopeAuditLabel(row))}</td>
      <td class="feature-audit-value">${escapeHtml(auditValueText(row.old_value))}</td>
      <td class="feature-audit-value">${escapeHtml(auditValueText(row.new_value))}</td>
      <td>${escapeHtml(row.changed_by || "-")}</td>
    </tr>
  `).join("");
}

function renderModuleRow(module) {
  const supported = (module.supported_scopes || []).includes(state.scopeType);
  const target = scopeTarget();
  const setting = supported ? module.settings?.[state.scopeType] : null;
  const blocked = (module.blocked_by || []).length > 0;
  const editable = isAdmin() && supported && target.valid && !blocked;
  const selectedValue = setting ? (setting.enabled ? "on" : "off") : "inherit";
  const dependencyNames = module.dependency_names || [];
  const blockedNames = module.blocked_by_names || [];
  const statusClass = module.effective ? "is-on" : "is-off";
  const statusText = module.effective ? "生效：开启" : "生效：关闭";
  let control = "";
  if (!supported) {
    control = '<span class="feature-override-note">该模块仅支持全局作用域</span>';
  } else if (!target.valid) {
    control = '<span class="feature-override-note">请先选择具体作用域对象</span>';
  } else {
    control = `
      <label for="feature-override-${escapeHtml(module.key)}">${escapeHtml(SCOPE_LABELS[state.scopeType] || state.scopeType)}作用域覆盖</label>
      <select id="feature-override-${escapeHtml(module.key)}" data-module-override="${escapeHtml(module.key)}" ${editable ? "" : "disabled"}>
        <option value="inherit" ${selectedValue === "inherit" ? "selected" : ""}>继承（清除本作用域覆盖）</option>
        <option value="on" ${selectedValue === "on" ? "selected" : ""}>开启</option>
        <option value="off" ${selectedValue === "off" ? "selected" : ""}>关闭</option>
      </select>
      <span class="feature-override-note">当前来源：${escapeHtml(module.effective_source_label || module.effective_source || "-")}</span>
      ${blocked ? `<span class="feature-blocked-note">父模块已关闭，当前依赖项置灰：${escapeHtml(blockedNames.join("、") || module.blocked_by.join("、"))}</span>` : ""}
    `;
  }
  return `
    <article class="feature-module-row ${blocked ? "is-blocked" : ""}" data-module-key="${escapeHtml(module.key)}">
      <div>
        <div class="feature-module-heading">
          <h3>${escapeHtml(module.name || module.key)}</h3>
          <span class="feature-badge feature-badge--${escapeHtml(module.category || "")}">${escapeHtml(module.category_label || CATEGORY_LABELS[module.category] || module.category)}</span>
          <span class="feature-module-key">${escapeHtml(module.key)}</span>
        </div>
        <p class="feature-module-description">${escapeHtml(module.description || "")}</p>
      </div>
      <div class="feature-meta">
        <span class="feature-status ${statusClass}">${statusText}</span>
        <span>代码默认值：<strong>${module.default_enabled ? "开启" : "关闭"}</strong></span>
        <span>继承来源：<strong>${escapeHtml(module.base_source_label || module.base_source || "-")}</strong></span>
        <span>依赖：${dependencyNames.length ? `<span class="feature-dependency-list">${dependencyNames.map((name) => `<span class="feature-dependency-chip">${escapeHtml(name)}</span>`).join("")}</span>` : "无"}</span>
      </div>
      <div class="feature-override-control">${control}</div>
    </article>
  `;
}

function renderModules() {
  const modules = state.snapshot?.modules || [];
  if (!modules.length) {
    elements.moduleList.innerHTML = '<div class="empty-state compact">暂无功能模块</div>';
    return;
  }
  const groups = new Map();
  for (const module of modules) {
    const category = module.category || "other";
    if (!groups.has(category)) groups.set(category, []);
    groups.get(category).push(module);
  }
  const order = ["capability", "validation", "action"];
  elements.moduleList.innerHTML = order.filter((category) => groups.has(category)).map((category) => `
    <section class="feature-category-group" aria-label="${escapeHtml(CATEGORY_LABELS[category] || category)}">
      <h3 class="feature-category-title">${escapeHtml(CATEGORY_LABELS[category] || category)}</h3>
      ${groups.get(category).map(renderModuleRow).join("")}
    </section>
  `).join("");
}

function render() {
  renderReadonlyNotice();
  renderContextSummary();
  renderModules();
  renderAudit();
}

async function reload({ force = true } = {}) {
  if (state.loading) return;
  state.loading = true;
  if (elements.refreshButton) elements.refreshButton.disabled = true;
  if (elements.moduleError) elements.moduleError.textContent = "";
  try {
    if (!state.master.processes.length && !state.master.steps.length) {
      const master = await api.get("/api/ui/master");
      state.master = {
        processes: Array.isArray(master?.processes) ? master.processes : [],
        steps: Array.isArray(master?.steps) ? master.steps : [],
      };
      populateMasterSelects();
    }
    syncScopeControls();
    const params = contextParams();
    if (force) clearFeatureModuleCache();
    const [snapshot, audit] = await Promise.all([
      api.get("/api/ui/feature-modules", { process_code: params.processCode, step_no: params.stepNo }),
      api.get("/api/ui/feature-modules/audit", { limit: 200 }),
    ]);
    state.snapshot = snapshot;
    state.audit = Array.isArray(audit) ? audit : [];
    render();
    await applyNavigationFeatureGating({ force });
  } catch (error) {
    const message = error.message || String(error);
    if (elements.moduleError) elements.moduleError.textContent = `读取功能模块配置失败：${message}`;
    elements.moduleList.innerHTML = `<div class="empty-state compact">读取失败：${escapeHtml(message)}</div>`;
    notify(message, "error");
  } finally {
    state.loading = false;
    if (elements.refreshButton) elements.refreshButton.disabled = false;
  }
}

async function saveOverride(moduleKey, select) {
  const target = scopeTarget();
  if (!target.valid) {
    notify("请先选择具体作用域对象", "error");
    return;
  }
  const enabled = select.value === "inherit" ? null : select.value === "on";
  select.disabled = true;
  try {
    await api.put(`/api/ui/feature-modules/${encodeURIComponent(moduleKey)}`, {
      scope_type: state.scopeType,
      scope_id: target.scope_id,
      enabled,
    });
    clearFeatureModuleCache();
    notify(`已保存 ${moduleKey}：${enabled === null ? "继承上级" : enabled ? "开启" : "关闭"}`, "success");
    await reload({ force: true });
  } catch (error) {
    notify(`保存失败：${error.message || error}`, "error");
    await reload({ force: true });
  }
}

function bindInteractions() {
  elements.scopeType?.addEventListener("change", async () => {
    state.scopeType = ["global", "process", "step"].includes(elements.scopeType.value) ? elements.scopeType.value : "global";
    syncScopeControls();
    await reload({ force: true });
  });
  elements.processSelect?.addEventListener("change", async () => {
    state.processCode = elements.processSelect.value || "";
    await reload({ force: true });
  });
  elements.stepSelect?.addEventListener("change", async () => {
    state.stepNo = elements.stepSelect.value || "";
    await reload({ force: true });
  });
  elements.moduleList?.addEventListener("change", async (event) => {
    const select = event.target.closest("[data-module-override]");
    if (!select) return;
    await saveOverride(select.dataset.moduleOverride, select);
  });
  elements.refreshButton?.addEventListener("click", () => reload({ force: true }));
  elements.menuButton?.addEventListener("click", () => {
    if (window.matchMedia("(max-width: 980px)").matches) {
      elements.sidebar?.classList.remove("open");
      elements.backdrop?.classList.remove("open");
      return;
    }
    document.body.classList.toggle("sidebar-collapsed");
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

bindInteractions();
installUserChangeRefresh();
initAccountUI({
  button: elements.accountButton,
  avatar: elements.userAvatar,
  name: elements.userName,
  onToast: notify,
  onUserChanged: () => reload({ force: true }),
});
reload({ force: true });
