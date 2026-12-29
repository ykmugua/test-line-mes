/** 程序视图：新增程序、发布版本、程序列表与版本历史。 */
import { api } from "../shared/api.js";
import { openModal } from "../shared/modal.js";
import {
  cleanText,
  cloneRows,
  compareVersionsDesc,
  downloadHref,
  escapeHtml,
  nextProgramVersion,
  renderEmpty,
  renderStatusToggle,
  shortHash,
  toBool,
  toggleStatusButton,
} from "./shared.js";

function formatFileSize(bytes) {
  const size = Number(bytes);
  if (!Number.isFinite(size) || size <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(Math.floor(Math.log(size) / Math.log(1024)), units.length - 1);
  const value = size / 1024 ** index;
  return `${index === 0 ? value : value.toFixed(value >= 10 ? 0 : 1)} ${units[index]}`;
}

function syncFileUpload(input) {
  const card = input?.closest("[data-file-upload]");
  if (!card) return;
  const file = input.files?.[0] || null;
  const dropzone = card.querySelector("[data-file-dropzone]");
  const selection = card.querySelector("[data-file-selection]");
  const name = card.querySelector("[data-file-name]");
  const meta = card.querySelector("[data-file-meta]");
  card.classList.toggle("has-file", Boolean(file));
  if (dropzone) dropzone.hidden = Boolean(file);
  if (selection) selection.hidden = !file;
  if (name) name.textContent = file?.name || "";
  if (meta) meta.textContent = file ? `${file.type || "未知类型"} · ${formatFileSize(file.size)}` : "";
}

function bindFileUpload(input) {
  if (!input) return;
  const card = input.closest("[data-file-upload]");
  if (!card) return;
  input.addEventListener("change", () => syncFileUpload(input));
  ["dragenter", "dragover"].forEach((eventName) => {
    card.addEventListener(eventName, (event) => {
      event.preventDefault();
      card.classList.add("is-dragging");
    });
  });
  card.addEventListener("dragleave", (event) => {
    if (!card.contains(event.relatedTarget)) card.classList.remove("is-dragging");
  });
  card.addEventListener("drop", (event) => {
    event.preventDefault();
    card.classList.remove("is-dragging");
    const file = event.dataTransfer?.files?.[0];
    if (!file || typeof DataTransfer === "undefined") return;
    try {
      const transfer = new DataTransfer();
      transfer.items.add(file);
      input.files = transfer.files;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    } catch {
      // 浏览器不允许程序化写入 files 时，用户仍可通过“更换”重新选择。
    }
  });
  card.querySelector("[data-file-clear]")?.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    input.value = "";
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
  syncFileUpload(input);
}

function normalizeProgramRow(row) {
  return {
    program_code: cleanText(row?.program_code),
    program_name: cleanText(row?.program_name) || cleanText(row?.program_code),
    enabled: toBool(row?.enabled, true),
    remark: cleanText(row?.remark),
  };
}

export class ProgramsView {
  constructor({ container, store, app }) {
    this.container = container;
    this.store = store;
    this.app = app;
    this.programDrafts = null;
    this.dirtyPrograms = false;
    this.filter = "";
    this.selectedProgramCode = "";
    this.versionDrafts = new Map();
    this.versionDirty = false;
    this.createMode = "program";
    this.createVersionProgramCode = "";
    this.createVersionBump = "PATCH";
    this.createVersionNo = "";
  }

  reset() {
    this.programDrafts = cloneRows(this.store.data.programs);
    this.dirtyPrograms = false;
    this.versionDrafts.clear();
    this.versionDirty = false;
    const codes = new Set(this.store.data.programs.map((item) => item.program_code));
    if (!codes.has(this.selectedProgramCode)) this.selectedProgramCode = "";
    if (!codes.has(this.createVersionProgramCode)) {
      this.createVersionProgramCode = this.store.data.programs[0]?.program_code || "";
    }
    this.createVersionNo = this._computeVersionNo();
  }

  render() {
    if (this.programDrafts === null) this.reset();
    const editable = this.app.isEditable() && this.app.isFeatureEnabled("program_manage");
    this.container.innerHTML = `
      ${editable ? this._renderCreate() : ""}
      ${this._renderList(editable)}
      <div data-program-versions-host></div>
    `;
    if (editable) this._bindCreate();
    this._bindList(editable);
    this._renderVersions();
    this._applyFilter();
    this._syncButtons();
  }

  _renderCreate() {
    return `
      <section class="surface resource-card" data-program-create-card>
        <div class="resource-card__header">
          <div>
            <h2>新增程序 / 版本</h2>
            <p>新增程序主数据，或为已有程序上传程序压缩包并发布版本。</p>
          </div>
        </div>
        <div class="resource-mode-tabs" role="tablist" aria-label="新增类型">
          <button class="resource-mode-tab ${this.createMode === "program" ? "active" : ""}" type="button" data-program-create-mode="program">新增程序</button>
          <button class="resource-mode-tab ${this.createMode === "version" ? "active" : ""}" type="button" data-program-create-mode="version">新增版本</button>
        </div>
        <div data-program-create-body>${this._renderCreateBody()}</div>
      </section>`;
  }

  _renderCreateBody() {
    if (this.createMode === "program") {
      return `
        <form class="resource-create-form" data-program-create-form novalidate>
          <label class="field-label">程序号<input type="text" id="new-program-code" placeholder="例如 PROG-003" autocomplete="off"></label>
          <label class="field-label">程序名<input type="text" id="new-program-name" placeholder="例如 TEST_MAIN" autocomplete="off"></label>
          <label class="field-label">备注<input type="text" id="new-program-remark" placeholder="可选" autocomplete="off"></label>
          <button class="btn primary" type="submit" id="create-program-submit">新增程序</button>
        </form>
        <div class="form-error" id="create-program-error" role="alert"></div>`;
    }
    if (!this.store.data.programs.length) {
      return renderEmpty("请先新增程序，再发布程序版本。", true);
    }
    const programOptions = this.store.data.programs.map(
      (item) => `<option value="${escapeHtml(item.program_code)}" ${String(item.program_code) === String(this.createVersionProgramCode) ? "selected" : ""}>${escapeHtml(item.program_code)} - ${escapeHtml(item.program_name || "")}</option>`,
    ).join("");
    const bumpOptions = [
      ["MAJOR", "主版本 (MAJOR)"],
      ["MINOR", "次版本 (MINOR)"],
      ["PATCH", "修订版本 (PATCH)"],
    ].map(([value, label]) => `<option value="${value}" ${this.createVersionBump === value ? "selected" : ""}>${label}</option>`).join("");
    return `
      <form class="resource-create-form resource-version-form" data-program-version-form novalidate>
        <div class="resource-version-row resource-version-row--meta">
          <label class="field-label">程序号<select id="new-version-program">${programOptions}</select></label>
          <label class="field-label">程序版本<input type="text" id="new-version-no" value="${escapeHtml(this.createVersionNo)}" placeholder="例如 v1.2.0" autocomplete="off"></label>
          <label class="field-label">版本递增<select id="new-version-bump">${bumpOptions}</select></label>
          <label class="field-label">版本说明<input type="text" id="new-version-description" placeholder="例如：修复型号切换后的参数缓存" autocomplete="off"></label>
        </div>
        <div class="resource-version-row resource-version-row--files">
          <div class="field-label file-upload-field">
            <span>上传程序压缩包</span>
            <div class="file-upload-card" data-file-upload>
              <input class="file-upload-card__input" type="file" id="new-version-file" accept=".7z">
              <label class="file-upload-card__dropzone" for="new-version-file" data-file-dropzone>
                <span class="file-upload-card__icon" aria-hidden="true">7Z</span>
                <span class="file-upload-card__copy"><strong>点击选择或拖拽文件</strong><small>仅支持 .7z 压缩包</small></span>
              </label>
              <div class="file-upload-card__selection" data-file-selection hidden>
                <span class="file-upload-card__icon file-upload-card__icon--selected" aria-hidden="true">7Z</span>
                <span class="file-upload-card__copy"><strong data-file-name></strong><small data-file-meta></small></span>
                <label class="file-upload-card__action" for="new-version-file">更换</label>
                <button class="file-upload-card__clear" type="button" data-file-clear>清除</button>
              </div>
            </div>
          </div>
          <button class="btn primary resource-version-form__submit" type="submit" id="create-version-submit">新增版本</button>
        </div>
      </form>
      <div class="resource-muted" id="new-version-upload-hint">仅支持 .7z 压缩包；压缩包根目录就是程序根目录，不剥离唯一顶层文件夹。进入程序文件夹后全选压缩。</div>
      <div class="form-error" id="create-version-error" role="alert"></div>`;
  }
  _computeVersionNo() {
    const versions = this.store.data.program_versions
      .filter((item) => String(item.program_code) === String(this.createVersionProgramCode))
      .map((item) => String(item.program_version));
    return nextProgramVersion(versions, this.createVersionBump);
  }

  _bindCreate() {
    this.container.querySelectorAll("[data-program-create-mode]").forEach((button) => {
      button.addEventListener("click", () => {
        this.createMode = button.dataset.programCreateMode === "version" ? "version" : "program";
        this.container.querySelectorAll("[data-program-create-mode]").forEach((item) => {
          item.classList.toggle("active", item.dataset.programCreateMode === this.createMode);
        });
        this._refreshCreateBody();
      });
    });
    this._bindCreateBody();
  }

  _refreshCreateBody() {
    const body = this.container.querySelector("[data-program-create-body]");
    if (!body) return;
    body.innerHTML = this._renderCreateBody();
    this._bindCreateBody();
  }

  _bindCreateBody() {
    const programForm = this.container.querySelector("[data-program-create-form]");
    programForm?.addEventListener("submit", (event) => {
      event.preventDefault();
      this._createProgram();
    });
    const versionForm = this.container.querySelector("[data-program-version-form]");
    if (!versionForm) return;
    const programSelect = versionForm.querySelector("#new-version-program");
    const versionInput = versionForm.querySelector("#new-version-no");
    const bumpSelect = versionForm.querySelector("#new-version-bump");
    programSelect?.addEventListener("change", () => {
      this.createVersionProgramCode = programSelect.value;
      this.createVersionNo = this._computeVersionNo();
      if (versionInput) versionInput.value = this.createVersionNo;
    });
    bumpSelect?.addEventListener("change", () => {
      this.createVersionBump = bumpSelect.value;
      this.createVersionNo = this._computeVersionNo();
      if (versionInput) versionInput.value = this.createVersionNo;
    });
    versionForm.querySelectorAll(".file-upload-card__input").forEach((input) => bindFileUpload(input));
    versionForm.addEventListener("submit", (event) => {
      event.preventDefault();
      this._createVersion();
    });
  }

  async _createProgram() {
    const errorEl = this.container.querySelector("#create-program-error");
    if (errorEl) errorEl.textContent = "";
    if (this.dirtyPrograms) {
      if (errorEl) errorEl.textContent = "请先保存或取消程序列表修改，再新增程序";
      return;
    }
    const code = cleanText(this.container.querySelector("#new-program-code")?.value);
    const name = cleanText(this.container.querySelector("#new-program-name")?.value);
    const remark = cleanText(this.container.querySelector("#new-program-remark")?.value);
    if (!code || !name) {
      if (errorEl) errorEl.textContent = "程序号和程序名不能为空";
      return;
    }
    if (this.store.data.programs.some((item) => String(item.program_code).toLowerCase() === code.toLowerCase())) {
      if (errorEl) errorEl.textContent = "程序号已存在，请使用唯一的程序号";
      return;
    }
    const submit = this.container.querySelector("#create-program-submit");
    if (submit) submit.disabled = true;
    const formData = new FormData();
    formData.append("program_code", code);
    formData.append("program_name", name);
    formData.append("enabled", "true");
    formData.append("remark", remark);
    try {
      await api.post("/api/ui/programs", formData);
      await this.app.reload();
      this.app.notify("程序已新增", "success");
    } catch (error) {
      const message = error.message || String(error);
      if (errorEl) errorEl.textContent = `新增程序失败：${message}`;
      this.app.notify(`新增程序失败：${message}`, "error");
    } finally {
      if (submit) submit.disabled = false;
    }
  }

  async _createVersion() {
    const errorEl = this.container.querySelector("#create-version-error");
    if (errorEl) errorEl.textContent = "";
    const programCode = cleanText(this.container.querySelector("#new-version-program")?.value);
    const version = cleanText(this.container.querySelector("#new-version-no")?.value);
    const description = cleanText(this.container.querySelector("#new-version-description")?.value);
    const fileInput = this.container.querySelector("#new-version-file");
    const file = fileInput?.files?.[0];
    if (!programCode || !version) {
      if (errorEl) errorEl.textContent = "程序号和程序版本不能为空";
      return;
    }
    if (!file) {
      if (errorEl) errorEl.textContent = "请选择要上传的程序压缩包";
      return;
    }
    if (!String(file.name || "").toLowerCase().endsWith(".7z")) {
      if (errorEl) errorEl.textContent = "仅支持 .7z 压缩包";
      return;
    }
    const submit = this.container.querySelector("#create-version-submit");
    if (submit) submit.disabled = true;
    const formData = new FormData();
    formData.append("program_code", programCode);
    formData.append("program_version", version);
    formData.append("version_description", description);
    formData.append("enabled", "true");
    formData.append("file", file);
    try {
      const result = await api.post("/api/ui/program-versions", formData);
      this.selectedProgramCode = programCode;
      await this.app.reload();
      const digest = String(result?.manifest_hash || "").slice(0, 16);
      const fileCount = result?.file_count;
      const countText = fileCount === null || fileCount === undefined ? "" : `，${fileCount} 个文件`;
      this.app.notify(`版本已新增，manifestHash=${digest}…${countText}`, "success");
    } catch (error) {
      const message = error.message || String(error);
      if (errorEl) errorEl.textContent = `新增版本失败：${message}`;
      this.app.notify(`新增版本失败：${message}`, "error");
    } finally {
      if (submit) submit.disabled = false;
    }
  }
  _renderList(editable) {
    const rows = this.programDrafts || [];
    const body = rows.map((draft, index) => {
      const original = this.store.data.programs[index] || draft;
      const selected = this.selectedProgramCode === original.program_code;
      const codeCell = editable
        ? `<input class="resource-table-input resource-table-input--code" type="text" value="${escapeHtml(original.program_code)}" readonly aria-label="程序号" title="程序号用于版本关联，不支持修改">`
        : `<code class="resource-code">${escapeHtml(original.program_code)}</code>`;
      const nameCell = editable
        ? `<input class="resource-table-input" type="text" data-program-index="${index}" data-program-field="program_name" value="${escapeHtml(draft.program_name || "")}" aria-label="程序名">`
        : escapeHtml(draft.program_name || "");
      const enabledCell = renderStatusToggle("programs", original.program_code, draft.enabled, editable, index);
      const remarkCell = editable
        ? `<input class="resource-table-input" type="text" data-program-index="${index}" data-program-field="remark" value="${escapeHtml(draft.remark || "")}" aria-label="备注">`
        : escapeHtml(draft.remark || "");
      const actionCell = editable
        ? `<td><button class="btn small danger" type="button" data-program-delete="${index}">删除</button></td>`
        : "";
      return `<tr data-program-index="${index}" class="${selected ? "is-selected" : ""}" tabindex="0" role="button" aria-selected="${selected}">
        <td>${codeCell}</td>
        <td>${nameCell}</td>
        <td class="resource-status-cell">${enabledCell}</td>
        <td>${remarkCell}</td>
        ${actionCell}
      </tr>`;
    }).join("");
    const table = rows.length
      ? `<div class="table-scroll resource-table-scroll">
          <table class="data-table resource-table program-table data-table--selectable">
            <thead><tr><th>程序号</th><th>程序名</th><th>状态</th><th>备注</th>${editable ? "<th>操作</th>" : ""}</tr></thead>
            <tbody>${body}</tbody>
          </table>
        </div>
        <div class="empty-state compact" data-program-filter-empty hidden>没有匹配当前筛选条件的程序</div>`
      : renderEmpty("暂无程序，请新增");
    return `
      <section class="surface resource-card" data-program-list-card>
        <div class="resource-card__header">
          <div>
            <h2>程序列表</h2>
            <p data-program-list-meta></p>
          </div>
          <div class="resource-toolbar">
            <input class="resource-filter-input" type="search" data-program-filter value="${escapeHtml(this.filter)}" placeholder="筛选程序号、名称或备注" aria-label="筛选程序">
            ${editable ? '<button class="btn" type="button" data-program-reset hidden>取消修改</button><button class="btn primary" type="button" data-program-save disabled>保存修改</button>' : ""}
          </div>
        </div>
        ${table}
        <div class="form-error" data-program-list-error role="alert"></div>
      </section>`;
  }

  _bindList(editable) {
    const filter = this.container.querySelector("[data-program-filter]");
    filter?.addEventListener("input", () => {
      this.filter = filter.value;
      this._applyFilter();
      this._syncButtons();
    });
    this.container.querySelector("[data-program-reset]")?.addEventListener("click", () => {
      this.reset();
      this.render();
    });
    this.container.querySelector("[data-program-save]")?.addEventListener("click", () => this._savePrograms());
    this.container.querySelectorAll("tr[data-program-index]").forEach((row) => {
      const select = () => this._selectProgram(Number(row.dataset.programIndex));
      row.addEventListener("click", (event) => {
        if (event.target.closest("input:not([readonly]), select, textarea, button, a, label")) return;
        select();
      });
      row.addEventListener("keydown", (event) => {
        if (event.target !== row || !["Enter", " "].includes(event.key)) return;
        event.preventDefault();
        select();
      });
    });
    this.container.querySelectorAll("[data-status-toggle]").forEach((button) => {
      button.addEventListener("click", () => this._toggleProgramEnabled(button));
    });
    if (!editable) return;
    this.container.querySelectorAll("[data-program-index][data-program-field]").forEach((input) => {
      input.addEventListener("input", () => {
        const index = Number(input.dataset.programIndex);
        const field = input.dataset.programField;
        if (!this.programDrafts[index]) return;
        this.programDrafts[index][field] = input.value;
        this.dirtyPrograms = true;
        input.closest("tr")?.classList.add("is-dirty");
        this._syncButtons();
      });
    });
    this.container.querySelectorAll("[data-program-delete]").forEach((button) => {
      button.addEventListener("click", () => this._deleteProgram(Number(button.dataset.programDelete)));
    });
  }

  _selectProgram(index) {
    const program = this.store.data.programs[index];
    if (!program) return;
    if (this.selectedProgramCode === program.program_code) {
      this.selectedProgramCode = "";
      this.versionDrafts.clear();
      this.versionDirty = false;
      this._renderVersions();
      this._markSelectedProgram();
      return;
    }
    this.selectedProgramCode = program.program_code;
    this.versionDrafts.clear();
    this.versionDirty = false;
    this._renderVersions();
    this._markSelectedProgram();
  }

  _markSelectedProgram() {
    this.container.querySelectorAll("tr[data-program-index]").forEach((tr) => {
      const original = this.store.data.programs[Number(tr.dataset.programIndex)];
      const selected = original?.program_code === this.selectedProgramCode;
      tr.classList.toggle("is-selected", selected);
      tr.setAttribute("aria-selected", String(selected));
    });
  }

  _toggleProgramEnabled(button) {
    const index = Number(button.dataset.rowIndex);
    const original = this.store.data.programs[index];
    if (!original) return;
    toggleStatusButton({
      button,
      store: this.store,
      app: this.app,
      key: "programs",
      recordId: original.program_code,
      onApplied: (enabled) => {
        if (this.programDrafts?.[index]) this.programDrafts[index].enabled = enabled;
        original.enabled = enabled;
        this._applyFilter();
      },
    });
  }

  async _savePrograms() {
    const errorEl = this.container.querySelector("[data-program-list-error]");
    if (errorEl) errorEl.textContent = "";
    const rows = [];
    for (let index = 0; index < (this.programDrafts || []).length; index += 1) {
      const draft = this.programDrafts[index];
      const original = this.store.data.programs[index];
      const code = cleanText(original?.program_code);
      const name = cleanText(draft.program_name);
      if (!name) {
        const message = `程序 ${code} 的程序名不能为空`;
        if (errorEl) errorEl.textContent = message;
        this.app.notify(message, "error");
        return;
      }
      rows.push({ program_code: code, program_name: name, enabled: toBool(draft.enabled, true), remark: cleanText(draft.remark) });
    }
    try {
      await this.store.post("programs", rows);
      await this.app.reload();
      this.app.notify("程序修改已保存", "success");
    } catch (error) {
      const message = error.message || String(error);
      if (errorEl) errorEl.textContent = `保存失败：${message}`;
      this.app.notify(`保存程序失败：${message}`, "error");
    }
  }

  async _deleteProgram(index) {
    if (this.dirtyPrograms) {
      this.app.notify("请先保存或取消当前修改，再删除", "info");
      return;
    }
    const target = this.store.data.programs[index];
    if (!target) return;
    const confirmed = await this.app.confirm({
      title: "确认删除程序",
      message: `确定删除程序 ${target.program_code} - ${target.program_name || ""} 及其所有版本吗？\n删除后该程序及其版本不再参与业务；历史记录会保留。`,
      confirmLabel: "确认删除",
      danger: true,
    });
    if (!confirmed) return;
    const remaining = this.store.data.programs
      .filter((item) => item.program_code !== target.program_code)
      .map(normalizeProgramRow);
    try {
      await this.store.post("programs", remaining);
      if (this.selectedProgramCode === target.program_code) this.selectedProgramCode = "";
      await this.app.reload();
      this.app.notify(`已删除程序 ${target.program_code}`, "success");
    } catch (error) {
      this.app.notify(`删除程序失败：${error.message || error}`, "error");
      await this.app.reload();
    }
  }
  _renderVersions() {
    const host = this.container.querySelector("[data-program-versions-host]");
    if (!host) return;
    const program = this.store.data.programs.find((item) => item.program_code === this.selectedProgramCode);
    if (!program) {
      host.innerHTML = `
        <section class="surface resource-card" data-detail-placeholder>
          <div class="resource-card__header">
            <div><h2>程序版本历史</h2><p>${this.store.data.programs.length ? "请在上方程序列表中选择一个程序查看版本历史。" : "暂无程序，请先新增。"}</p></div>
          </div>
        </section>`;
      return;
    }
    const editable = this.app.isEditable() && this.app.isFeatureEnabled("program_manage");
    const versions = this.store.data.program_versions
      .filter((item) => String(item.program_code) === String(program.program_code))
      .sort((a, b) => compareVersionsDesc(a.program_version, b.program_version));
    const body = versions.map((version) => {
      const id = String(version.id);
      const description = this.versionDrafts.has(id) ? this.versionDrafts.get(id) : String(version.version_description || "");
      const descriptionCell = editable
        ? `<input class="resource-table-input program-remark-input" type="text" data-version-id="${escapeHtml(id)}" data-version-field="version_description" value="${escapeHtml(description)}" aria-label="备注">`
        : escapeHtml(description || "—");
      const hasManifest = version.file_count !== null && version.file_count !== undefined;
      const archiveHash = shortHash(version.sha256);
      const archiveHashCell = `<input class="resource-table-input program-archive-sha-input" type="text" readonly value="${escapeHtml(archiveHash)}" title="${escapeHtml(version.sha256 || "")}" aria-label="压缩包SHA256">`;
      const manifestCell = `<button class="btn small" type="button" data-program-manifest-view="${escapeHtml(id)}" ${hasManifest ? "" : 'disabled title="该版本没有程序清单"'}>SHA清单</button>`;
      const href = downloadHref(version.download_url);
      const canDownload = this.app.isFeatureEnabled("program_download");
      const downloadCell = href
        ? (canDownload
          ? `<a class="btn small" href="${escapeHtml(href)}" target="_blank" rel="noreferrer">下载</a>`
          : '<span class="resource-muted" title="程序下载功能已关闭">下载已关闭</span>')
        : '<span class="resource-muted">—</span>';
      const planCount = this._plansForVersion(version.id).length;
      const planCell = `<button class="btn small" type="button" data-program-plan-manager="${escapeHtml(id)}" ${editable ? "" : "disabled"}>程序计划设置（${planCount}）</button>`;
      const deleteCell = `<button class="btn small danger" type="button" data-version-delete="${escapeHtml(id)}" ${editable ? "" : "disabled"}>删除</button>`;
      return `<tr data-version-row="${escapeHtml(id)}">
        <td><strong>${escapeHtml(version.program_version || "")}</strong></td>
        <td>${archiveHashCell}</td>
        <td>${manifestCell}</td>
        <td class="resource-status-cell">${renderStatusToggle("program_versions", id, version.enabled, editable)}</td>
        <td>${downloadCell}</td>
        <td>${planCell}</td>
        <td>${descriptionCell}</td>
        <td>${deleteCell}</td>
      </tr>`;
    }).join("");
    const table = versions.length
      ? `<div class="table-scroll resource-table-scroll">
          <table class="data-table resource-table program-version-table">
            <thead><tr><th>版本</th><th>压缩包SHA256</th><th>源文件SHA256</th><th>状态</th><th>下载</th><th>程序计划设置</th><th>备注</th><th>删除</th></tr></thead>
            <tbody>${body}</tbody>
          </table>
        </div>`
      : renderEmpty("该程序暂无版本记录", true);
    host.innerHTML = `
      <section class="surface resource-card" data-program-versions-card>
        <div class="resource-card__header">
          <div>
            <h2>程序版本历史：${escapeHtml(program.program_code)}</h2>
            <p>${escapeHtml(program.program_name || "")} · 共 ${versions.length} 个版本，按版本号从新到旧展示。</p>
          </div>
          ${editable ? `<div class="resource-actions">
            <button class="btn small" type="button" data-reset-version-descriptions hidden>取消版本修改</button>
            <button class="btn primary small" type="button" data-save-version-descriptions disabled>保存备注</button>
          </div>` : ""}
        </div>
        ${table}
        <div class="form-error" data-version-error role="alert"></div>
      </section>`;
    if (editable) this._bindVersions(program, versions);
    this._bindManifestButtons();
    this._syncVersionButtons();
  }

  _bindManifestButtons() {
    this.container.querySelectorAll("[data-program-manifest-view]").forEach((button) => {
      button.addEventListener("click", () => this._openProgramManifest(button.dataset.programManifestView));
    });
  }

  _openProgramManifest(versionId) {
    const version = this.store.data.program_versions.find((item) => String(item.id) === String(versionId));
    if (!version) return;
    const program = this.store.data.programs.find(
      (item) => String(item.program_code) === String(version.program_code),
    ) || { program_code: version.program_code || "", program_name: "" };
    const modal = openModal({
      title: `程序清单 · ${program.program_code || ""} ${version.program_version || ""}`.trim(),
      className: "program-manifest-modal",
      content: '<div class="program-manifest-state">正在读取程序清单…</div>',
    });
    this._loadProgramManifest(modal, version);
  }

  async _loadProgramManifest(modal, version) {
    try {
      const manifest = await this.store.getProgramManifest(version.id);
      this._renderProgramManifestModal(modal, version, manifest);
    } catch (error) {
      const message = error.message || String(error);
      modal.body.innerHTML = `<div class="program-manifest-state program-manifest-state--error" role="alert">读取程序清单失败：${escapeHtml(message)}</div>`;
    }
  }

  _renderProgramManifestModal(modal, version, manifest) {
    const files = Array.isArray(manifest?.files) ? manifest.files : [];
    const rawCount = manifest?.fileCount;
    const fileCount = rawCount !== null && rawCount !== undefined && Number.isInteger(Number(rawCount))
      ? Number(rawCount)
      : files.length;
    const manifestHash = String(manifest?.manifestHash || "");
    const rows = files.map((file) => `
      <div class="program-manifest-row" role="row">
        <div class="program-manifest-cell" role="cell">
          <span class="program-manifest-label">路径</span>
          <span class="program-manifest-path">${escapeHtml(file?.path || "")}</span>
        </div>
        <div class="program-manifest-cell" role="cell">
          <span class="program-manifest-label">SHA256</span>
          <code class="program-manifest-sha">${escapeHtml(file?.sha256 || "")}</code>
        </div>
      </div>`).join("");
    const list = files.length
      ? `<div class="program-manifest-list" role="table" aria-label="程序清单">
          <div class="program-manifest-row program-manifest-row--head" role="row">
            <span role="columnheader">路径</span>
            <span role="columnheader">SHA256</span>
          </div>
          ${rows}
        </div>`
      : '<div class="empty-state compact">当前程序清单没有文件</div>';
    modal.body.innerHTML = `
      <div class="program-manifest-manager">
        <div class="program-manifest-summary">
          <div class="program-manifest-summary__item">
            <span>版本</span>
            <strong>${escapeHtml(version.program_version || "")}</strong>
          </div>
          <div class="program-manifest-summary__item">
            <span>文件数</span>
            <strong data-program-manifest-count>${escapeHtml(String(fileCount))}</strong>
          </div>
          <div class="program-manifest-summary__item program-manifest-summary__item--wide">
            <span>manifestHash</span>
            <code class="program-manifest-summary__hash">${escapeHtml(manifestHash)}</code>
          </div>
        </div>
        ${list}
        <div class="unit-manager-footer">
          <span class="unit-manager-hint">按路径排序，SHA256 为大写十六进制</span>
          <button class="btn primary" type="button" data-program-manifest-done>关闭</button>
        </div>
      </div>`;
    modal.body.querySelector("[data-program-manifest-done]")?.addEventListener("click", () => modal.close());
  }

  _bindVersions(program, versions) {
    const versionById = new Map(versions.map((item) => [String(item.id), item]));
    this.container.querySelectorAll("[data-version-id][data-version-field]").forEach((input) => {
      input.addEventListener("input", () => {
        const id = input.dataset.versionId;
        const version = versionById.get(id);
        if (!version) return;
        const original = String(version.version_description || "");
        if (input.value === original) this.versionDrafts.delete(id);
        else this.versionDrafts.set(id, input.value);
        this.versionDirty = this._dirtyVersionIds().length > 0;
        input.closest("tr")?.classList.toggle("is-dirty", input.value !== original);
        this._syncVersionButtons();
      });
    });
    this.container.querySelector("[data-reset-version-descriptions]")?.addEventListener("click", () => {
      this.versionDrafts.clear();
      this.versionDirty = false;
      this._renderVersions();
    });
    this.container.querySelector("[data-save-version-descriptions]")?.addEventListener("click", () => this._saveVersionDescriptions());
    this.container.querySelectorAll("[data-status-toggle]").forEach((button) => {
      button.addEventListener("click", () => this._toggleVersionEnabled(button, versionById));
    });
    this.container.querySelectorAll("[data-version-delete]").forEach((button) => {
      button.addEventListener("click", () => this._deleteVersion(program, versionById.get(button.dataset.versionDelete)));
    });
    this.container.querySelectorAll("[data-program-plan-manager]").forEach((button) => {
      button.addEventListener("click", () => this._openProgramPlanManager(button.dataset.programPlanManager));
    });
  }

  _toggleVersionEnabled(button, versionById) {
    const id = button.dataset.recordId;
    const version = versionById.get(String(id));
    if (!version) return;
    toggleStatusButton({
      button,
      store: this.store,
      app: this.app,
      key: "program_versions",
      recordId: id,
      onApplied: (enabled) => {
        version.enabled = enabled;
        this._renderVersions();
      },
    });
  }

  _dirtyVersionIds() {
    const byId = new Map(this.store.data.program_versions.map((item) => [String(item.id), item]));
    return [...this.versionDrafts.entries()]
      .filter(([id, text]) => {
        const version = byId.get(String(id));
        return version && text !== String(version.version_description || "");
      })
      .map(([id]) => Number(id));
  }

  async _saveVersionDescriptions() {
    const errorEl = this.container.querySelector("[data-version-error]");
    if (errorEl) errorEl.textContent = "";
    const ids = this._dirtyVersionIds();
    if (!ids.length) return;
    try {
      for (const id of ids) {
        const text = this.versionDrafts.get(String(id)) ?? "";
        await api.patch(`/api/ui/program-versions/${id}`, { version_description: text });
      }
      this.versionDrafts.clear();
      this.versionDirty = false;
      await this.app.reload();
      this.app.notify("备注已保存", "success");
    } catch (error) {
      const message = error.message || String(error);
      if (errorEl) errorEl.textContent = `保存备注失败：${message}`;
      this.app.notify(`保存备注失败：${message}`, "error");
    }
  }

  async _deleteVersion(program, version) {
    if (!version) return;
    const confirmed = await this.app.confirm({
      title: "确认删除程序版本",
      message: `确定删除程序 ${program.program_code} 的版本 ${version.program_version} 吗？\n被引用的版本将停用；未被引用时才物理删除。`,
      confirmLabel: "确认删除",
      danger: true,
    });
    if (!confirmed) return;
    try {
      const result = await api.delete(`/api/ui/program-version/${version.id}`);
      await this.app.reload();
      this.app.notify(`版本 ${version.program_version} 已${result?.disabled ? "停用" : "删除"}`, "success");
    } catch (error) {
      this.app.notify(`删除程序版本失败：${error.message || error}`, "error");
    }
  }

  _plansForVersion(versionId) {
    return (this.store.data.program_plans || [])
      .filter((item) => String(item.program_version_id) === String(versionId))
      .sort((a, b) => Number(a.id) - Number(b.id));
  }

  _openProgramPlanManager(versionId) {
    if (!this.app.isEditable()) return;
    const version = this.store.data.program_versions.find((item) => String(item.id) === String(versionId));
    if (!version) return;
    const program = this.store.data.programs.find(
      (item) => String(item.program_code) === String(version.program_code),
    ) || { program_code: version.program_code || "", program_name: "" };
    const modal = openModal({
      title: `程序计划设置 · ${program.program_code || ""} ${version.program_version || ""}`.trim(),
      className: "unit-manager-modal program-plan-modal",
      content: "",
    });
    this._renderProgramPlanModal(modal, version, program);
  }

  _renderProgramPlanModal(modal, version, program) {
    const plans = this._plansForVersion(version.id);
    const editable = this.app.isEditable() && this.app.isFeatureEnabled("program_manage");
    const items = plans.length
      ? plans.map((plan) => {
          const planId = escapeHtml(String(plan.id));
          const planName = escapeHtml(plan.program_plan_name || "");
          return `
          <div class="program-plan-item" data-program-plan-modal-item="${planId}">
            ${editable
              ? `<input class="resource-table-input program-plan-item__input" type="text" data-program-plan-input="${planId}" value="${planName}" aria-label="程序计划名称" autocomplete="off">`
              : `<span class="program-plan-item__name">${planName}</span>`}
            ${editable ? `<button class="btn small primary" type="button" data-program-plan-save="${planId}">保存</button>
            <button class="btn small danger" type="button" data-program-plan-delete="${planId}">删除</button>` : ""}
          </div>`;
        }).join("")
      : '<div class="empty-state compact">当前版本还没有程序计划</div>';
    modal.body.innerHTML = `
      <div class="program-plan-manager">
        <div class="program-plan-summary">
          <span>共 <strong data-program-plan-modal-count>${plans.length}</strong> 个程序计划</span>
        </div>
        <div class="program-plan-list">${items}</div>
        ${editable ? `<div class="program-plan-add">
          <input class="program-plan-add__input" type="text" data-program-plan-new-input placeholder="输入程序计划名称" aria-label="程序计划名称" autocomplete="off">
          <button class="btn primary" type="button" data-program-plan-add>新增程序计划</button>
        </div>` : ""}
        <div class="form-error" data-program-plan-error role="alert"></div>
        <div class="unit-manager-footer">
          <span class="unit-manager-hint">${editable ? "每行修改后保存；被组件程序绑定的计划不能删除" : "只读账号不可编辑"}</span>
          <button class="btn primary" type="button" data-program-plan-modal-done>完成</button>
        </div>
      </div>`;
    this._bindProgramPlanModal(modal, version, program);
    if (editable) modal.body.querySelector("[data-program-plan-new-input]")?.focus();
  }

  _bindProgramPlanModal(modal, version, program) {
    const errorEl = modal.body.querySelector("[data-program-plan-error]");
    const input = modal.body.querySelector("[data-program-plan-new-input]");
    const addButton = modal.body.querySelector("[data-program-plan-add]");
    const setError = (message) => {
      if (errorEl) errorEl.textContent = message || "";
    };

    const addPlan = async () => {
      if (!this.app.isEditable()) return;
      const name = cleanText(input?.value);
      setError("");
      if (!name) {
        setError("程序计划名称不能为空");
        input?.focus();
        return;
      }
      if (this._plansForVersion(version.id).some((plan) => String(plan.program_plan_name || "") === name)) {
        setError(`程序计划 ${name} 已存在`);
        input?.focus();
        return;
      }
      if (addButton) addButton.disabled = true;
      try {
        await this.store.addProgramPlan(version.id, name);
        await this.app.reload();
        this._renderProgramPlanModal(modal, version, program);
        this.app.notify(`程序计划 ${name} 已新增`, "success");
      } catch (error) {
        const message = error.message || String(error);
        setError(`新增程序计划失败：${message}`);
        this.app.notify(`新增程序计划失败：${message}`, "error");
        if (addButton) addButton.disabled = false;
      }
    };

    const savePlan = async (button) => {
      if (!this.app.isEditable()) return;
      const planId = button.dataset.programPlanSave;
      const plan = this._plansForVersion(version.id).find((item) => String(item.id) === String(planId));
      const planInput = button.closest("[data-program-plan-modal-item]")?.querySelector("[data-program-plan-input]");
      if (!plan || !planInput) return;
      const name = cleanText(planInput.value);
      setError("");
      if (!name) {
        setError("程序计划名称不能为空");
        planInput.focus();
        return;
      }
      if (name === String(plan.program_plan_name || "")) return;
      if (this._plansForVersion(version.id).some(
        (item) => String(item.id) !== String(planId) && String(item.program_plan_name || "") === name,
      )) {
        setError(`程序计划 ${name} 已存在`);
        planInput.focus();
        return;
      }
      button.disabled = true;
      try {
        await this.store.updateProgramPlan(version.id, planId, name);
        await this.app.reload();
        this._renderProgramPlanModal(modal, version, program);
        this.app.notify(`程序计划已改名为 ${name}`, "success");
      } catch (error) {
        const message = error.message || String(error);
        setError(`修改程序计划失败：${message}`);
        this.app.notify(`修改程序计划失败：${message}`, "error");
        button.disabled = false;
      }
    };

    addButton?.addEventListener("click", addPlan);
    input?.addEventListener("keydown", (event) => {
      if (event.key !== "Enter") return;
      event.preventDefault();
      addPlan();
    });
    modal.body.querySelectorAll("[data-program-plan-save]").forEach((button) => {
      button.addEventListener("click", () => savePlan(button));
      const planInput = button.closest("[data-program-plan-modal-item]")?.querySelector("[data-program-plan-input]");
      planInput?.addEventListener("keydown", (event) => {
        if (event.key !== "Enter") return;
        event.preventDefault();
        savePlan(button);
      });
    });
    modal.body.querySelector("[data-program-plan-modal-done]")?.addEventListener("click", () => modal.close());
    modal.body.querySelectorAll("[data-program-plan-delete]").forEach((button) => {
      button.addEventListener("click", async () => {
        const planId = button.dataset.programPlanDelete;
        const plan = this._plansForVersion(version.id).find((item) => String(item.id) === String(planId));
        if (!plan) return;
        const confirmed = await this.app.confirm({
          title: "确认删除程序计划",
          message: `确定删除程序计划 ${plan.program_plan_name} 吗？`,
          confirmLabel: "确认删除",
          danger: true,
        });
        if (!confirmed) return;
        button.disabled = true;
        setError("");
        try {
          await this.store.deleteProgramPlan(version.id, planId);
          await this.app.reload();
          this._renderProgramPlanModal(modal, version, program);
          this.app.notify(`程序计划 ${plan.program_plan_name} 已删除`, "success");
        } catch (error) {
          const message = error.message || String(error);
          setError(`删除程序计划失败：${message}`);
          this.app.notify(`删除程序计划失败：${message}`, "error");
          button.disabled = false;
        }
      });
    });
  }

  _matches(row) {
    const query = this.filter.trim().toLowerCase();
    if (!query) return true;
    const status = toBool(row.enabled, true) ? "启用" : "停用";
    return ["program_code", "program_name", "remark", status].some((field) =>
      String(row[field] ?? "").toLowerCase().includes(query),
    );
  }

  _applyFilter() {
    const rows = [...this.container.querySelectorAll("tr[data-program-index]")];
    rows.forEach((tr) => {
      const index = Number(tr.dataset.programIndex);
      tr.hidden = !this._matches(this.programDrafts[index] || {});
    });
    const visible = rows.filter((tr) => !tr.hidden).length;
    const empty = this.container.querySelector("[data-program-filter-empty]");
    if (empty) empty.hidden = !(rows.length > 0 && visible === 0 && this.filter.trim());
  }

  _visibleCount() {
    const rows = [...this.container.querySelectorAll("tr[data-program-index]")];
    if (!rows.length) return 0;
    return rows.filter((tr) => !tr.hidden).length;
  }

  _syncVersionButtons() {
    const save = this.container.querySelector("[data-save-version-descriptions]");
    const reset = this.container.querySelector("[data-reset-version-descriptions]");
    if (save) save.disabled = !this.versionDirty;
    if (reset) reset.hidden = !this.versionDirty;
  }

  _syncButtons() {
    const save = this.container.querySelector("[data-program-save]");
    const reset = this.container.querySelector("[data-program-reset]");
    if (save) save.disabled = !this.dirtyPrograms;
    if (reset) reset.hidden = !this.dirtyPrograms;
    const meta = this.container.querySelector("[data-program-list-meta]");
    if (meta) {
      const total = this.programDrafts?.length || 0;
      const visible = this._visibleCount();
      let text = total === 0 ? "暂无程序" : this.filter.trim() ? `显示 ${visible} / ${total} 条` : `共 ${total} 条`;
      if (this.dirtyPrograms) text += " · 有未保存修改";
      meta.textContent = text;
    }
    this._syncVersionButtons();
  }
}