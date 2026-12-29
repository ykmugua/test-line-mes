/** 功能模块配置读取与页面入口门控（同源 API，不依赖外部 CDN）。 */
import { api } from "./api.js";
import { getCurrentUser } from "./auth.js";

const cache = new Map();

function cacheKey(processCode = "", stepNo = "") {
  return `${processCode || ""}::${stepNo || ""}`;
}

export async function loadFeatureModules({ processCode = "", stepNo = "", force = false } = {}) {
  const key = cacheKey(processCode, stepNo);
  if (!force && cache.has(key)) return cache.get(key);
  const payload = await api.get("/api/ui/feature-modules", {
    process_code: processCode,
    step_no: stepNo,
  });
  cache.set(key, payload);
  return payload;
}

export function clearFeatureModuleCache() {
  cache.clear();
}

export function featureModuleMap(snapshot) {
  return new Map((snapshot?.modules || []).map((item) => [item.key, item]));
}

export function isModuleEffective(snapshot, key) {
  const item = featureModuleMap(snapshot).get(key);
  return Boolean(item?.effective);
}

export function isEngineerOrAdmin(user = getCurrentUser()) {
  return ["admin", "engineer"].includes(user?.role);
}

export function disableElementForFeature(element, enabled, key) {
  if (!element) return;
  if (enabled) return;
  element.classList.add("is-feature-disabled");
  element.setAttribute("aria-disabled", "true");
  element.title = element.title || "该功能模块已关闭";
  if (element.dataset.featureHideWhenDisabled === "true") {
    element.hidden = true;
    return;
  }
  if (element.tagName === "A") {
    if (element.hasAttribute("href")) {
      element.dataset.featureHref = element.getAttribute("href") || "";
      element.removeAttribute("href");
    }
    element.tabIndex = -1;
  } else if ("disabled" in element && element.tagName !== "DIV") {
    element.disabled = true;
  }
}

export function applyFeatureGating(snapshot) {
  const modules = featureModuleMap(snapshot);
  document.querySelectorAll("[data-feature-module]").forEach((element) => {
    const key = element.dataset.featureModule;
    const enabled = Boolean(modules.get(key)?.effective);
    disableElementForFeature(element, enabled, key);
  });
  const user = getCurrentUser();
  const canReadConfig = isEngineerOrAdmin(user);
  document.querySelectorAll("[data-min-role='engineer']").forEach((element) => {
    element.hidden = !canReadConfig;
    if (!canReadConfig) element.setAttribute("aria-hidden", "true");
    else element.removeAttribute("aria-hidden");
  });
  return snapshot;
}

export async function applyNavigationFeatureGating({ force = false } = {}) {
  try {
    const snapshot = await loadFeatureModules({ force });
    applyFeatureGating(snapshot);
    return snapshot;
  } catch {
    // 离线/未登录时保留静态入口；服务端仍会对写接口做最终校验。
    return null;
  }
}

export function installUserChangeRefresh() {
  window.addEventListener("mes:user-changed", () => {
    applyNavigationFeatureGating();
  });
}
