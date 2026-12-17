/** 浏览器会话态用户信息；当前阶段保持内网无服务端鉴权模型。 */
const STORAGE_KEY = "mes_web_user";

export function getCurrentUser() {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function setCurrentUser(user) {
  if (!user) {
    sessionStorage.removeItem(STORAGE_KEY);
    return;
  }
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(user));
}

export function clearCurrentUser() {
  sessionStorage.removeItem(STORAGE_KEY);
}

export function currentUserLabel() {
  const user = getCurrentUser();
  return user?.display_name || user?.username || "访客";
}
