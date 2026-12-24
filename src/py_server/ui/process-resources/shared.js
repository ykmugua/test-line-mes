/** 工艺与资源页面共享工具。 */
import { escapeHtml } from "../shared/format.js";

export { escapeHtml };

export function cleanText(value) {
  if (value === null || value === undefined) return "";
  const text = String(value).trim();
  return ["nan", "none", "nat"].includes(text.toLowerCase()) ? "" : text;
}

export function toBool(value, fallback = true) {
  if (value === null || value === undefined || value === "") return fallback;
  if (typeof value === "boolean") return value;
  if (typeof value === "number") return value !== 0;
  const text = String(value).trim().toLowerCase();
  if (["true", "1", "yes", "是", "on"].includes(text)) return true;
  if (["false", "0", "no", "否", "off"].includes(text)) return false;
  return fallback;
}

export function toNonNegativeInt(value) {
  const text = cleanText(value);
  if (!text) return null;
  const number = Number(text);
  if (!Number.isFinite(number) || !Number.isInteger(number) || number < 0) return null;
  return number;
}

export function toPositiveInt(value) {
  const text = cleanText(value);
  if (!text) return null;
  const number = Number(text);
  if (!Number.isFinite(number) || !Number.isInteger(number) || number <= 0) return null;
  return number;
}

export function uniqueSorted(values) {
  return [...new Set((values || []).map(cleanText).filter(Boolean))].sort((a, b) => a.localeCompare(b));
}

export function parseModelList(csvValue, jsonValue) {
  if (Array.isArray(csvValue)) return csvValue.map(cleanText).filter(Boolean);
  if (typeof csvValue === "string" && csvValue.trim()) {
    const text = csvValue.trim();
    if (text.startsWith("[")) {
      try {
        const parsed = JSON.parse(text);
        if (Array.isArray(parsed)) return parsed.map(cleanText).filter(Boolean);
      } catch {
        // 继续按逗号文本解析
      }
    }
    return text.split(",").map(cleanText).filter(Boolean);
  }
  if (typeof jsonValue === "string" && jsonValue.trim()) {
    try {
      const parsed = JSON.parse(jsonValue);
      if (Array.isArray(parsed)) return parsed.map(cleanText).filter(Boolean);
    } catch {
      // 忽略无效 JSON
    }
  }
  return [];
}

export function parseStationFixtures(value, jsonValue) {
  let rows = value;
  if (typeof rows === "string" && rows.trim()) {
    try { rows = JSON.parse(rows); } catch { rows = []; }
  }
  if ((!Array.isArray(rows) || !rows.length) && typeof jsonValue === "string" && jsonValue.trim()) {
    try { rows = JSON.parse(jsonValue); } catch { rows = []; }
  }
  if (!Array.isArray(rows)) return [];
  return rows.map((item) => {
    const station = Number(cleanText(item?.station_no));
    return {
      device_model: cleanText(item?.device_model),
      station_no: Number.isInteger(station) && station >= 0 ? station : 0,
      fixture_model: cleanText(item?.fixture_model),
    };
  }).filter((item) => item.device_model);
}

export function normalizeResourceRow(row) {
  return {
    process_code: cleanText(row?.process_code),
    step_no: cleanText(row?.step_no),
    program_code: cleanText(row?.program_code),
    program_version: cleanText(row?.program_version),
    program_plan_name: cleanText(row?.program_plan_name),
    station_fixtures: parseStationFixtures(row?.station_fixtures, row?.station_fixtures_json),
    tray_models: parseModelList(row?.tray_models, row?.tray_models_json),
    remark: cleanText(row?.remark),
  };
}

export function cloneRows(rows) {
  return JSON.parse(JSON.stringify(rows || []));
}

export function downloadHref(url) {
  const text = cleanText(url);
  if (!text) return "";
  const marker = "/programs/";
  const index = text.indexOf(marker);
  if (index >= 0) return text.slice(index);
  if (text.startsWith("/") || text.startsWith("http://") || text.startsWith("https://")) return text;
  return "";
}

export function nextProgramVersion(versions, bump = "PATCH") {
  const pattern = /^v?(\d+)\.(\d+)\.(\d+)$/;
  let major = 0;
  let minor = 0;
  let patch = 0;
  let found = false;
  for (const version of versions || []) {
    const match = pattern.exec(String(version || "").trim());
    if (!match) continue;
    found = true;
    major = Math.max(major, Number(match[1]));
    minor = Math.max(minor, Number(match[2]));
    patch = Math.max(patch, Number(match[3]));
  }
  if (!found) return "v1.0.0";
  if (bump === "MAJOR") return `v${major + 1}.0.0`;
  if (bump === "MINOR") return `v${major}.${minor + 1}.0`;
  return `v${major}.${minor}.${patch + 1}`;
}

export function compareVersionsDesc(a, b) {
  const parse = (value) => {
    const match = /^v?(\d+)\.(\d+)\.(\d+)$/.exec(String(value || "").trim());
    return match ? [Number(match[1]), Number(match[2]), Number(match[3])] : null;
  };
  const left = parse(a);
  const right = parse(b);
  if (left && right) {
    for (let index = 0; index < 3; index += 1) {
      if (left[index] !== right[index]) return right[index] - left[index];
    }
    return 0;
  }
  return String(b || "").localeCompare(String(a || ""), undefined, { numeric: true });
}

export function shortHash(value, length = 16) {
  const text = cleanText(value);
  return text ? `${text.slice(0, length)}…` : "—";
}

export function renderEmpty(text, compact = false) {
  return `<div class="empty-state ${compact ? "compact" : ""}">${escapeHtml(text)}</div>`;
}


export function renderStatusToggle(key, recordId, enabled, editable, rowIndex = null) {
  const on = toBool(enabled, true);
  const label = on ? "启用" : "停用";
  const rowAttr = rowIndex === null || rowIndex === undefined ? "" : ` data-row-index="${Number(rowIndex)}"`;
  const title = editable ? (on ? "点击停用" : "点击启用") : "只读账号不可切换";
  return `<button class="resource-status-toggle ${on ? "is-enabled" : "is-disabled"}" type="button" data-status-toggle="${escapeHtml(key)}" data-record-id="${escapeHtml(recordId)}"${rowAttr} data-enabled="${on}" ${editable ? "" : "disabled"} title="${title}" aria-pressed="${on}" aria-label="${label}"><span class="resource-status-toggle__dot" aria-hidden="true"></span><span data-status-label>${label}</span></button>`;
}

export function syncStatusToggle(button, enabled, editable) {
  if (!button) return;
  const on = toBool(enabled, true);
  const label = on ? "启用" : "停用";
  button.classList.toggle("is-enabled", on);
  button.classList.toggle("is-disabled", !on);
  button.dataset.enabled = String(on);
  button.disabled = !editable;
  button.title = editable ? (on ? "点击停用" : "点击启用") : "只读账号不可切换";
  button.setAttribute("aria-pressed", String(on));
  button.setAttribute("aria-label", label);
  const labelEl = button.querySelector("[data-status-label]");
  if (labelEl) labelEl.textContent = label;
}

export async function toggleStatusButton({ button, store, app, key, recordId, onApplied }) {
  if (!button || button.disabled || recordId === null || recordId === undefined || recordId === "") return;
  const current = toBool(button.dataset.enabled, true);
  const next = !current;
  button.disabled = true;
  button.classList.add("is-loading");
  try {
    await store.setEnabled(key, recordId, next);
    syncStatusToggle(button, next, app.isEditable());
    onApplied?.(next);
    app.notify(next ? "已启用" : "已停用", "success");
  } catch (error) {
    syncStatusToggle(button, current, app.isEditable());
    app.notify(`切换状态失败：${error.message || error}`, "error");
  } finally {
    button.classList.remove("is-loading");
    button.disabled = !app.isEditable();
  }
}

export function renderMultiSelectHtml(name, options, selected) {
  const selectedSet = new Set((selected || []).map(cleanText).filter(Boolean));
  if (!options.length) return '<span class="resource-muted">暂无可选项</span>';
  return `<div class="multi-select" data-multi-select="${escapeHtml(name)}">${options.map((option) => `
    <label class="check-chip">
      <input type="checkbox" value="${escapeHtml(option)}" ${selectedSet.has(option) ? "checked" : ""}>
      <span>${escapeHtml(option)}</span>
    </label>`).join("")}</div>`;
}

export function readMultiSelect(container, name) {
  if (!container) return [];
  return [...container.querySelectorAll(`[data-multi-select="${name}"] input[type="checkbox"]:checked`)]
    .map((input) => input.value);
}