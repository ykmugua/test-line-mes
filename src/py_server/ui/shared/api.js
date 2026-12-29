/** 同源 FastAPI JSON 客户端；自动携带服务端会话 token。 */
import { getCurrentUser } from "./auth.js";
export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request(method, path, { params, body } = {}) {
  const url = new URL(path, window.location.origin);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value === undefined || value === null || value === "") continue;
      url.searchParams.set(key, String(value));
    }
  }
  const init = { method, headers: { Accept: "application/json" } };
  const token = getCurrentUser()?.token;
  if (token) init.headers.Authorization = `Bearer ${token}`;
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(url, init);
  } catch (error) {
    throw new ApiError(`网络请求失败：${error.message || error}`, 0);
  }
  if (!response.ok) {
    let detail = `请求失败（HTTP ${response.status}）`;
    try {
      const payload = await response.json();
      if (payload?.detail) detail = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail);
    } catch {
      // 保留通用错误信息
    }
    throw new ApiError(detail, response.status);
  }
  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  return contentType.includes("application/json") ? response.json() : response.text();
}

export const api = {
  get: (path, params = undefined) => request("GET", path, { params }),
  post: (path, body = undefined) => request("POST", path, { body }),
  put: (path, body = undefined) => request("PUT", path, { body }),
  patch: (path, body = undefined) => request("PATCH", path, { body }),
  delete: (path) => request("DELETE", path),
};
