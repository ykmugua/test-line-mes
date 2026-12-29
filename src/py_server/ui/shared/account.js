/** 登录与管理员账号管理模态界面。 */
import { api } from "./api.js";
import { clearCurrentUser, getCurrentUser, setCurrentUser } from "./auth.js";
import { escapeHtml } from "./format.js";
import { confirmDialog, openModal } from "./modal.js";

const ROLE_LABELS = {
  admin: "管理员",
  engineer: "工程师",
  operator: "操作员",
  guest: "访客",
};

function userDisplayName(user) {
  return user?.display_name || user?.username || "访客";
}

export function initAccountUI({ button, avatar, name, onToast, onUserChanged } = {}) {
  function refreshBadge() {
    const user = getCurrentUser();
    const label = userDisplayName(user);
    if (avatar) avatar.textContent = label.trim().slice(0, 1).toUpperCase() || "访";
    if (name) name.textContent = label;
    if (button) {
      button.title = user ? `${label}（${ROLE_LABELS[user.role] || user.role}）` : "点击登录";
      button.dataset.authenticated = user ? "true" : "false";
    }
    window.dispatchEvent(new CustomEvent("mes:user-changed", { detail: user || null }));
  }

  async function openLoginModal() {
    const modal = openModal({ title: "账号登录" });
    modal.body.innerHTML = `
      <form class="account-form" data-role="login-form">
        <label class="field-label">账号<input id="web-login-username" autocomplete="username" required></label>
        <label class="field-label">密码<input id="web-login-password" type="password" autocomplete="current-password" required></label>
        <div class="form-error" data-role="login-error"></div>
        <div class="modal__actions">
          <button class="btn primary" type="submit">登录</button>
        </div>
      </form>
      <p class="account-hint">登录成功后服务端签发会话 token；页面仅在当前标签页保存用户信息与 token，功能模块配置写接口会校验管理员会话。</p>`;
    const form = modal.body.querySelector('[data-role="login-form"]');
    const errorEl = modal.body.querySelector('[data-role="login-error"]');
    form.querySelector("input")?.focus();
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const username = form.querySelector("#web-login-username").value.trim();
      const password = form.querySelector("#web-login-password").value;
      if (!username || !password) {
        errorEl.textContent = "请输入账号和密码";
        return;
      }
      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      errorEl.textContent = "";
      try {
        const user = await api.post("/api/ui/users/login", { username, password });
        setCurrentUser(user);
        refreshBadge();
        onUserChanged?.(user);
        onToast?.(`已登录：${userDisplayName(user)}`, "success");
        modal.close();
      } catch (error) {
        errorEl.textContent = error.message || "登录失败";
      } finally {
        submit.disabled = false;
      }
    });
  }

  async function openAccountModal() {
    const user = getCurrentUser();
    if (!user) {
      openLoginModal();
      return;
    }
    const modal = openModal({
      title: user.role === "admin" ? "账号与用户管理" : "当前账号",
      className: user.role === "admin" ? "modal--wide" : "",
    });

    async function renderAccount() {
      const current = getCurrentUser();
      if (!current) {
        modal.close();
        return;
      }
      const isAdmin = current.role === "admin";
      let users = [];
      let loadError = "";
      if (isAdmin) {
        try {
          users = await api.get("/api/ui/users");
        } catch (error) {
          loadError = error.message || "读取账号失败";
        }
      }
      modal.body.innerHTML = `
        <section class="account-summary">
          <div class="account-summary__identity">
            <span class="user-avatar large">${escapeHtml(userDisplayName(current).slice(0, 1).toUpperCase() || "访")}</span>
            <div>
              <strong>${escapeHtml(userDisplayName(current))}</strong>
              <span>${escapeHtml(current.username)} · ${escapeHtml(ROLE_LABELS[current.role] || current.role)}</span>
            </div>
          </div>
          <button class="btn" type="button" data-role="logout">退出登录</button>
        </section>
        ${isAdmin ? renderAdminSection(users, loadError) : '<p class="account-hint">当前账号没有管理员权限，仅可查看账号信息。</p>'}`;

      modal.body.querySelector('[data-role="logout"]')?.addEventListener("click", async () => {
        try {
          await api.post("/api/ui/users/logout");
        } catch {
          // 本地仍按退出处理，避免 token 失效后无法清理页面会话。
        }
        clearCurrentUser();
        refreshBadge();
        onUserChanged?.(null);
        onToast?.("已退出登录", "info");
        modal.close();
      });
      if (!isAdmin) return;
      bindAdminEvents(modal, renderAccount);
    }

    modal.body.addEventListener("submit", async (event) => {
      const form = event.target.closest('[data-role="create-user-form"]');
      if (!form) return;
      event.preventDefault();
      const errorEl = modal.body.querySelector('[data-role="admin-error"]');
      const payload = {
        username: form.querySelector("#admin-create-username").value.trim(),
        password: form.querySelector("#admin-create-password").value,
        display_name: form.querySelector("#admin-create-display").value.trim(),
        role: form.querySelector("#admin-create-role").value,
      };
      if (!payload.username || !payload.password) {
        errorEl.textContent = "账号和密码不能为空";
        return;
      }
      try {
        await api.post("/api/ui/users", payload);
        onToast?.(`已创建账号 ${payload.username}`, "success");
        await renderAccount();
      } catch (error) {
        errorEl.textContent = error.message || "创建账号失败";
      }
    });
    await renderAccount();
  }

  function renderAdminSection(users, loadError) {
    const rows = users.map((item) => {
      const builtIn = ["admin", "guest"].includes(item.username);
      return `
        <tr data-username="${escapeHtml(item.username)}">
          <td><strong>${escapeHtml(item.username)}</strong><div class="account-role-label">${escapeHtml(ROLE_LABELS[item.role] || item.role)}</div></td>
          <td>${escapeHtml(item.display_name || "-")}</td>
          <td>
            <select data-role="role-select" ${builtIn ? "disabled" : ""}>
              ${["admin", "engineer", "operator"].map((role) => `<option value="${role}" ${item.role === role ? "selected" : ""}>${ROLE_LABELS[role]}</option>`).join("")}
            </select>
          </td>
          <td><button class="btn small" type="button" data-role="save-role" ${builtIn ? "disabled" : ""}>保存角色</button></td>
          <td><input type="password" placeholder="新密码" data-role="password-input" autocomplete="new-password" ${builtIn ? "disabled" : ""}></td>
          <td><button class="btn small" type="button" data-role="reset-password" ${builtIn ? "disabled" : ""}>重置密码</button></td>
          <td><button class="btn small danger" type="button" data-role="delete-user" ${builtIn ? "disabled" : ""}>删除</button></td>
        </tr>`;
    }).join("");
    return `
      <section class="admin-section">
        <div class="section-heading"><div><h3>新增账号</h3><p>创建工程师或操作员账号</p></div></div>
        <form class="admin-create-form" data-role="create-user-form">
          <label class="field-label">账号<input id="admin-create-username" required></label>
          <label class="field-label">密码<input id="admin-create-password" type="password" autocomplete="new-password" required></label>
          <label class="field-label">显示名称<input id="admin-create-display"></label>
          <label class="field-label">角色
            <select id="admin-create-role"><option value="engineer">工程师</option><option value="operator">操作员</option></select>
          </label>
          <button class="btn primary" type="submit">创建账号</button>
        </form>
        <div class="form-error" data-role="admin-error"></div>
        <div class="section-heading admin-list-heading"><div><h3>现有账号</h3><p>内置 admin / guest 不可修改</p></div></div>
        ${loadError ? `<div class="empty-state compact">读取账号失败：${escapeHtml(loadError)}</div>` : `
          <div class="table-scroll account-table-wrap">
            <table class="data-table account-table">
              <thead><tr><th>账号</th><th>显示名称</th><th>角色</th><th>角色操作</th><th>新密码</th><th>密码操作</th><th>删除</th></tr></thead>
              <tbody>${rows || '<tr><td colspan="7">暂无账号</td></tr>'}</tbody>
            </table>
          </div>`}
      </section>`;
  }

  function bindAdminEvents(modal, rerender) {
    modal.body.querySelectorAll("tr[data-username]").forEach((row) => {
      const username = row.dataset.username;
      row.querySelector('[data-role="save-role"]')?.addEventListener("click", async () => {
        const role = row.querySelector('[data-role="role-select"]')?.value;
        try {
          await api.patch(`/api/ui/users/${encodeURIComponent(username)}/role`, { role });
          onToast?.(`${username} 角色已保存`, "success");
          await rerender();
        } catch (error) {
          onToast?.(`保存角色失败：${error.message || error}`, "error");
        }
      });
      row.querySelector('[data-role="reset-password"]')?.addEventListener("click", async () => {
        const input = row.querySelector('[data-role="password-input"]');
        const password = input?.value || "";
        if (!password) {
          onToast?.("请输入新密码", "error");
          input?.focus();
          return;
        }
        try {
          await api.patch(`/api/ui/users/${encodeURIComponent(username)}/password`, { password });
          onToast?.(`${username} 密码已重置`, "success");
          await rerender();
        } catch (error) {
          onToast?.(`重置密码失败：${error.message || error}`, "error");
        }
      });
      row.querySelector('[data-role="delete-user"]')?.addEventListener("click", async () => {
        const confirmed = await confirmDialog({
          title: "删除账号",
          message: `确定删除账号 ${username} 吗？`,
          confirmLabel: "删除",
          danger: true,
        });
        if (!confirmed) return;
        try {
          await api.delete(`/api/ui/users/${encodeURIComponent(username)}`);
          onToast?.(`已删除账号 ${username}`, "success");
          await rerender();
        } catch (error) {
          onToast?.(`删除账号失败：${error.message || error}`, "error");
        }
      });
    });
  }

  button?.addEventListener("click", () => {
    if (getCurrentUser()) openAccountModal();
    else openLoginModal();
  });
  refreshBadge();
  return { refreshBadge };
}
