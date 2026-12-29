/** 工位操作台共享工具：权限、缺失值、格式化与提示。 */
import { getCurrentUser } from "../shared/auth.js";
import { formatDateTime } from "../shared/format.js";

export const MISSING_VALUE = "/";
const OPERATE_ROLES = new Set(["admin", "engineer", "guest"]);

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

export const BATCH_CHUNK_SIZE = 500;

export function chunkList(items, size = BATCH_CHUNK_SIZE) {
  const list = Array.isArray(items) ? items : [];
  const chunks = [];
  for (let index = 0; index < list.length; index += size) {
    chunks.push(list.slice(index, index + size));
  }
  return chunks;
}

export function isMissingTray(value) {
  const text = cleanText(value).toLowerCase();
  return !text || text === MISSING_VALUE || text === "no traycode";
}

export function displayTray(value) {
  return isMissingTray(value) ? MISSING_VALUE : cleanText(value);
}

export function displayValue(value, fallback = "—") {
  const text = cleanText(value);
  return text || fallback;
}

export function displaySlot(value) {
  const text = cleanText(value);
  if (!text || text === MISSING_VALUE || text.toLowerCase() === "no traycode") return MISSING_VALUE;
  const number = Number(text);
  return Number.isInteger(number) && number >= 0 ? String(number + 1) : text;
}

export function formatTimestamp(value) {
  const text = cleanText(value);
  if (!text) return "—";
  const date = new Date(text.replace(" ", "T"));
  return Number.isNaN(date.getTime()) ? text : formatDateTime(date);
}

export function renderEmpty(text, compact = false) {
  const div = document.createElement("div");
  div.className = `empty-state ${compact ? "compact" : ""}`;
  div.textContent = text;
  return div.outerHTML;
}

export function currentRole() {
  return cleanText(getCurrentUser()?.role) || "guest";
}

export function canOperate() {
  return OPERATE_ROLES.has(currentRole());
}

export function currentOperator() {
  return cleanText(getCurrentUser()?.username) || "guest";
}

export function showToast(container, message, tone = "info") {
  if (!container || !message) return;
  const toast = document.createElement("div");
  toast.className = `toast ${tone}`;
  const icon = tone === "error" ? "⚠" : tone === "success" ? "✓" : "ℹ";
  const iconEl = document.createElement("span");
  iconEl.textContent = icon;
  const textEl = document.createElement("span");
  textEl.textContent = String(message);
  toast.append(iconEl, textEl);
  container.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transform = "translateY(6px)";
    setTimeout(() => toast.remove(), 180);
  }, 3600);
}

export function setAlert(element, message, tone = "error") {
  if (!element) return;
  const text = cleanText(message);
  if (!text) {
    element.hidden = true;
    element.textContent = "";
    element.className = "wb-alert";
    return;
  }
  element.hidden = false;
  element.className = `wb-alert is-${tone}`;
  element.textContent = text;
}
