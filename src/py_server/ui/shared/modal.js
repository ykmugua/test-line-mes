/** 通用模态框与确认对话框。 */
import { escapeHtml } from "./format.js";

const openModals = [];

function syncBodyLock() {
  document.body.classList.toggle("modal-open", openModals.length > 0);
}

export function openModal({ title = "", className = "", content = "", onClose } = {}) {
  const backdrop = document.createElement("div");
  backdrop.className = "modal-backdrop";
  backdrop.innerHTML = `
    <section class="modal ${className}" role="dialog" aria-modal="true" aria-label="${escapeHtml(title)}">
      <header class="modal__head">
        <h2 class="modal__title"></h2>
        <button class="modal__close" type="button" aria-label="关闭">×</button>
      </header>
      <div class="modal__body"></div>
    </section>`;
  const titleEl = backdrop.querySelector(".modal__title");
  const body = backdrop.querySelector(".modal__body");
  const closeButton = backdrop.querySelector(".modal__close");
  titleEl.textContent = title;
  body.innerHTML = content;

  function close() {
    if (!backdrop.isConnected) return;
    const index = openModals.indexOf(backdrop);
    if (index >= 0) openModals.splice(index, 1);
    backdrop.remove();
    document.removeEventListener("keydown", handleKeydown);
    syncBodyLock();
    onClose?.();
  }

  function handleKeydown(event) {
    if (event.key === "Escape" && openModals[openModals.length - 1] === backdrop) {
      event.preventDefault();
      close();
    }
  }

  closeButton.addEventListener("click", close);
  backdrop.addEventListener("mousedown", (event) => {
    if (event.target === backdrop) close();
  });
  document.addEventListener("keydown", handleKeydown);
  document.body.appendChild(backdrop);
  openModals.push(backdrop);
  syncBodyLock();
  requestAnimationFrame(() => backdrop.classList.add("is-open"));
  return {
    element: backdrop,
    body,
    setTitle(value) { titleEl.textContent = value; },
    close,
  };
}

export function confirmDialog({
  title = "确认操作",
  message = "",
  confirmLabel = "确认",
  cancelLabel = "取消",
  danger = false,
} = {}) {
  return new Promise((resolve) => {
    let settled = false;
    const modal = openModal({
      title,
      className: "modal--confirm",
      onClose: () => { if (!settled) resolve(false); },
    });
    modal.body.innerHTML = `
      <p class="modal-confirm__message">${escapeHtml(message)}</p>
      <div class="modal__actions">
        <button class="btn" type="button" data-role="cancel">${escapeHtml(cancelLabel)}</button>
        <button class="btn ${danger ? "danger" : "primary"}" type="button" data-role="confirm">${escapeHtml(confirmLabel)}</button>
      </div>`;
    const finish = (value) => {
      settled = true;
      modal.close();
      resolve(value);
    };
    modal.body.querySelector('[data-role="cancel"]')?.addEventListener("click", () => finish(false));
    modal.body.querySelector('[data-role="confirm"]')?.addEventListener("click", () => finish(true));
  });
}
