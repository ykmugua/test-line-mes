/** 工序、组件、设备、治具、载具共用的主数据表格视图。 */
import {
  cleanText,
  cloneRows,
  escapeHtml,
  renderEmpty,
  renderStatusToggle,
  toBool,
  toggleStatusButton,
  toPositiveInt,
} from "./shared.js";

function rowIsEmpty(row, fields) {
  return fields
    .filter((field) => field.type !== "checkbox")
    .every((field) => cleanText(row[field.field]) === "");
}

function renderCreateField(field) {
  if (field.type === "checkbox") return "";
  const type = field.type === "number" ? "number" : "text";
  const min = field.type === "number" ? ` min="${field.min ?? 1}" step="1"` : "";
  const value = field.default !== undefined ? field.default : "";
  return `<label class="field-label">${escapeHtml(field.label)}<input type="${type}"${min} data-create-field="${escapeHtml(field.field)}" value="${escapeHtml(value)}" placeholder="${escapeHtml(field.placeholder || "")}" autocomplete="off"></label>`;
}

function renderTableCell(field, value, index, editable, record, config) {
  if (field.type === "checkbox") {
    return renderStatusToggle(config.key, record?.[config.idField] ?? "", value, editable, index);
  }
  if (!editable) return escapeHtml(value ?? "");
  if (field.type === "number") {
    return `<input class="resource-table-input resource-table-input--number" type="number" min="${field.min ?? 1}" step="1" data-row-index="${index}" data-field="${escapeHtml(field.field)}" value="${escapeHtml(value ?? "")}" aria-label="${escapeHtml(field.label)}">`;
  }
  return `<input class="resource-table-input" type="text" data-row-index="${index}" data-field="${escapeHtml(field.field)}" value="${escapeHtml(value ?? "")}" aria-label="${escapeHtml(field.label)}">`;
}

export class SimpleResourceView {
  constructor({ container, store, app, config }) {
    this.container = container;
    this.store = store;
    this.app = app;
    this.config = config;
    this.drafts = null;
    this.dirty = false;
    this.filter = "";
  }

  reset() {
    this.drafts = cloneRows(this.store.data[this.config.key]);
    this.dirty = false;
  }

  render() {
    if (this.drafts === null) this.reset();
    const editable = this.app.isEditable();
    const rows = this.drafts || [];
    this.container.innerHTML = `
      ${editable ? this._renderCreate() : ""}
      ${this._renderList(editable, rows)}
    `;
    if (editable) this._bindCreate();
    this._bindList(editable);
    this._applyFilter();
    this._syncButtons();
  }

  _renderCreate() {
    const { config } = this;
    const templateField = config.templateField;
    const templateOptions = templateField
      ? `<label class="field-label">从原有模板中新建
          <select data-create-template>
            <option value="">空白新增</option>
            ${(this.store.data[config.key] || []).map((row) => `<option value="${escapeHtml(row[templateField])}">${escapeHtml(row[templateField])}</option>`).join("")}
          </select>
        </label>`
      : "";
    return `
      <section class="surface resource-card" data-create-card>
        <div class="resource-card__header">
          <div>
            <h2>新增${escapeHtml(config.title)}</h2>
            <p>${escapeHtml(config.createHint || "")}</p>
          </div>
        </div>
        <form class="resource-create-form" data-create-form novalidate>
          ${templateOptions}
          ${config.fields.map((field) => renderCreateField(field)).join("")}
          <button class="btn primary" type="submit" data-create-submit>新增${escapeHtml(config.title)}</button>
        </form>
        <div class="form-error" data-create-error role="alert"></div>
      </section>`;
  }

  _renderList(editable, rows) {
    const { config } = this;
    const headers = config.fields.map((field) => `<th>${escapeHtml(field.label)}</th>`).join("");
    const actionHeader = editable ? "<th>操作</th>" : "";
    const body = rows.map((row, index) => {
      const original = this.store.data[config.key]?.[index] || row;
      return `
        <tr data-row-index="${index}">
          ${config.fields.map((field) => {
            const cellClass = field.type === "checkbox" ? ' class="resource-status-cell"' : "";
            return `<td${cellClass}>${renderTableCell(field, row[field.field], index, editable, original, config)}</td>`;
          }).join("")}
          ${editable ? `<td><button class="btn small danger" type="button" data-delete-row="${index}">删除</button></td>` : ""}
        </tr>`;
    }).join("");
    const table = rows.length
      ? `<div class="table-scroll resource-table-scroll">
          <table class="data-table resource-table">
            <thead><tr>${headers}${actionHeader}</tr></thead>
            <tbody>${body}</tbody>
          </table>
        </div>
        <div class="empty-state compact" data-filter-empty hidden>没有匹配当前筛选条件的${escapeHtml(config.title)}</div>`
      : renderEmpty(`暂无${config.title}，请新增`);
    return `
      <section class="surface resource-card" data-list-card>
        <div class="resource-card__header">
          <div>
            <h2>${escapeHtml(config.listTitle || config.title)}</h2>
            <p data-list-meta></p>
          </div>
          <div class="resource-toolbar">
            <input class="resource-filter-input" type="search" data-list-filter value="${escapeHtml(this.filter)}" placeholder="${escapeHtml(config.filterPlaceholder || "按内容筛选")}" aria-label="筛选${escapeHtml(config.title)}">
            ${editable ? '<button class="btn" type="button" data-reset-edits hidden>取消修改</button><button class="btn primary" type="button" data-save-edits disabled>保存修改</button>' : ""}
          </div>
        </div>
        ${table}
        <div class="form-error" data-list-error role="alert"></div>
      </section>`;
  }

  _bindCreate() {
    const form = this.container.querySelector("[data-create-form]");
    if (!form) return;
    const templateSelect = form.querySelector("[data-create-template]");
    templateSelect?.addEventListener("change", () => {
      const template = (this.store.data[this.config.key] || []).find(
        (row) => String(row[this.config.templateField]) === templateSelect.value,
      );
      if (!template) return;
      for (const field of this.config.fields) {
        const input = form.querySelector(`[data-create-field="${field.field}"]`);
        if (!input) continue;
        if (field.field === this.config.idField) {
          input.value = "";
          continue;
        }
        input.value = template[field.field] ?? "";
      }
    });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      this._create();
    });
  }

  _bindList(editable) {
    const filter = this.container.querySelector("[data-list-filter]");
    filter?.addEventListener("input", () => {
      this.filter = filter.value;
      this._applyFilter();
      this._syncButtons();
    });
    this.container.querySelector("[data-reset-edits]")?.addEventListener("click", () => {
      this.reset();
      this.render();
    });
    this.container.querySelector("[data-save-edits]")?.addEventListener("click", () => this._saveEdits());
    this.container.querySelectorAll("[data-status-toggle]").forEach((button) => {
      button.addEventListener("click", () => this._toggleEnabled(button));
    });
    if (!editable) return;
    this.container.querySelectorAll("[data-row-index][data-field]").forEach((input) => {
      input.addEventListener("input", () => {
        const index = Number(input.dataset.rowIndex);
        const fieldName = input.dataset.field;
        const field = this.config.fields.find((item) => item.field === fieldName);
        if (!field || !this.drafts[index]) return;
        this.drafts[index][fieldName] = input.value;
        this.dirty = true;
        input.closest("tr")?.classList.add("is-dirty");
        this._syncButtons();
      });
    });
    this.container.querySelectorAll("[data-delete-row]").forEach((button) => {
      button.addEventListener("click", () => this._deleteRow(Number(button.dataset.deleteRow)));
    });
  }

  _readCreateRow() {
    const row = {};
    for (const field of this.config.fields) {
      if (field.type === "checkbox") {
        row[field.field] = true;
        continue;
      }
      const input = this.container.querySelector(`[data-create-field="${field.field}"]`);
      if (!input) continue;
      row[field.field] = input.value;
    }
    return row;
  }

  _toggleEnabled(button) {
    const index = Number(button.dataset.rowIndex);
    const original = this.store.data[this.config.key]?.[index];
    if (!original) return;
    toggleStatusButton({
      button,
      store: this.store,
      app: this.app,
      key: this.config.key,
      recordId: original[this.config.idField],
      onApplied: (enabled) => {
        if (this.drafts?.[index]) this.drafts[index].enabled = enabled;
        original.enabled = enabled;
        this._applyFilter();
      },
    });
  }

  async _create() {
    const errorEl = this.container.querySelector("[data-create-error]");
    if (errorEl) errorEl.textContent = "";
    if (this.dirty) {
      if (errorEl) errorEl.textContent = "请先保存或取消当前修改，再新增";
      return;
    }
    const row = this._readCreateRow();
    if (rowIsEmpty(row, this.config.fields)) {
      if (errorEl) errorEl.textContent = "请填写要新增的内容";
      return;
    }
    const current = this.store.data[this.config.key] || [];
    const validated = this.config.validate([...current, row]);
    if (validated.error) {
      if (errorEl) errorEl.textContent = validated.error;
      return;
    }
    const submit = this.container.querySelector("[data-create-submit]");
    if (submit) submit.disabled = true;
    try {
      await this.store.post(this.config.key, validated.rows);
      await this.app.reload();
      this.app.notify(this.config.createSuccess, "success");
    } catch (error) {
      if (errorEl) errorEl.textContent = `新增失败：${error.message || error}`;
    } finally {
      if (submit) submit.disabled = false;
    }
  }

  async _saveEdits() {
    const errorEl = this.container.querySelector("[data-list-error]");
    if (errorEl) errorEl.textContent = "";
    const validated = this.config.validate(this.drafts || []);
    if (validated.error) {
      if (errorEl) errorEl.textContent = validated.error;
      this.app.notify(validated.error, "error");
      return;
    }
    try {
      await this.store.post(this.config.key, validated.rows);
      await this.app.reload();
      this.app.notify(this.config.saveSuccess, "success");
    } catch (error) {
      if (errorEl) errorEl.textContent = `保存失败：${error.message || error}`;
    }
  }

  async _deleteRow(index) {
    if (this.dirty) {
      this.app.notify("请先保存或取消当前修改，再删除", "info");
      return;
    }
    const target = this.drafts?.[index];
    if (!target) return;
    const confirmed = await this.app.confirm(this.config.deleteConfirm(target));
    if (!confirmed) return;
    const remaining = (this.drafts || []).filter((_, rowIndex) => rowIndex !== index);
    const validated = this.config.validate(remaining);
    if (validated.error) {
      this.app.notify(validated.error, "error");
      return;
    }
    try {
      await this.store.post(this.config.key, validated.rows);
      await this.app.reload();
      this.app.notify(this.config.deleteSuccess, "success");
    } catch (error) {
      this.app.notify(`删除失败：${error.message || error}`, "error");
    }
  }

  _matches(row) {
    const query = this.filter.trim().toLowerCase();
    if (!query) return true;
    return this.config.fields.some((field) => {
      const value = field.type === "checkbox"
        ? (toBool(row[field.field], field.default ?? true) ? "启用" : "停用")
        : String(row[field.field] ?? "");
      return value.toLowerCase().includes(query);
    });
  }

  _applyFilter() {
    const rows = [...this.container.querySelectorAll("tr[data-row-index]")];
    rows.forEach((tr) => {
      const index = Number(tr.dataset.rowIndex);
      tr.hidden = !this._matches(this.drafts[index] || {});
    });
    const visible = rows.filter((tr) => !tr.hidden).length;
    const empty = this.container.querySelector("[data-filter-empty]");
    if (empty) empty.hidden = !(rows.length > 0 && visible === 0 && this.filter.trim());
  }

  _visibleCount() {
    const rows = [...this.container.querySelectorAll("tr[data-row-index]")];
    if (!rows.length) return 0;
    return rows.filter((tr) => !tr.hidden).length;
  }

  _syncButtons() {
    const save = this.container.querySelector("[data-save-edits]");
    const reset = this.container.querySelector("[data-reset-edits]");
    if (save) save.disabled = !this.dirty;
    if (reset) reset.hidden = !this.dirty;
    const meta = this.container.querySelector("[data-list-meta]");
    if (!meta) return;
    const total = this.drafts?.length || 0;
    const visible = this._visibleCount();
    let text = total === 0 ? `暂无${this.config.title}` : this.filter.trim() ? `显示 ${visible} / ${total} 条` : `共 ${total} 条`;
    if (this.dirty) text += " · 有未保存修改";
    meta.textContent = text;
  }
}

export const SIMPLE_CONFIGS = {
  steps: {
    key: "steps",
    title: "工序",
    listTitle: "工序列表",
    idField: "step_no",
    templateField: "step_no",
    createHint: "工序号全厂唯一，只能包含英文字母和数字；可从现有工序复制其余字段。",
    filterPlaceholder: "筛选工序号、名称或备注",
    createSuccess: "工序已新增",
    saveSuccess: "工序已保存",
    deleteSuccess: "工序已删除",
    fields: [
      { field: "step_no", label: "工序号", type: "text", placeholder: "例如 5" },
      { field: "step_name", label: "工序名", type: "text", placeholder: "例如 包装" },
      { field: "enabled", label: "状态", type: "checkbox", default: true },
      { field: "remark", label: "备注", type: "text", placeholder: "可选，用于填写现场说明" },
    ],
    validate(rows) {
      const result = [];
      const seen = new Set();
      for (const row of rows) {
        const step_no = cleanText(row.step_no);
        const step_name = cleanText(row.step_name);
        const remark = cleanText(row.remark);
        const enabled = toBool(row.enabled, true);
        if (!step_no && !step_name && !remark) continue;
        if (!step_no || !step_name) return { rows: null, error: "工序号和工序名不能为空" };
        if (!/^[A-Za-z0-9]+$/.test(step_no)) return { rows: null, error: "工序号只能包含英文字母和数字" };
        if (seen.has(step_no)) return { rows: null, error: "工序号不能重复" };
        seen.add(step_no);
        result.push({ step_no, step_name, enabled, remark });
      }
      return { rows: result, error: null };
    },
    deleteConfirm(row) {
      return {
        title: "确认删除工序",
        message: `确定删除工序 ${row.step_no} - ${row.step_name} 吗？\n删除后，历史程序中的该工序引用将显示为“未配置工序”。`,
        confirmLabel: "确认删除",
        danger: true,
      };
    },
  },
  components: {
    key: "components",
    title: "组件",
    listTitle: "组件列表",
    idField: "component_code",
    templateField: "component_code",
    createHint: "组件号唯一；组件名称留空时默认使用组件号。",
    filterPlaceholder: "筛选组件号、名称或备注",
    createSuccess: "组件已新增",
    saveSuccess: "组件已保存",
    deleteSuccess: "组件已删除",
    fields: [
      { field: "component_code", label: "组件号", type: "text", placeholder: "例如 P-1003" },
      { field: "component_name", label: "组件名称", type: "text", placeholder: "留空默认使用组件号" },
      { field: "enabled", label: "状态", type: "checkbox", default: true },
      { field: "remark", label: "备注", type: "text", placeholder: "可选" },
    ],
    validate(rows) {
      const result = [];
      const seen = new Set();
      for (const row of rows) {
        const component_code = cleanText(row.component_code);
        const component_name = cleanText(row.component_name);
        const remark = cleanText(row.remark);
        const enabled = toBool(row.enabled, true);
        if (!component_code && !component_name && !remark) continue;
        if (!component_code) return { rows: null, error: "组件号不能为空" };
        const key = component_code.toLowerCase();
        if (seen.has(key)) return { rows: null, error: "组件号不能重复" };
        seen.add(key);
        result.push({ component_code, component_name, enabled, remark });
      }
      return { rows: result, error: null };
    },
    deleteConfirm(row) {
      return {
        title: "确认删除组件",
        message: `确定删除组件 ${row.component_code} - ${row.component_name || ""} 吗？\n删除后，关联工艺中的组件绑定需要重新配置。`,
        confirmLabel: "确认删除",
        danger: true,
      };
    },
  },
  devices: {
    key: "devices",
    title: "设备",
    listTitle: "设备列表",
    idField: "device_id",
    templateField: "device_id",
    createHint: "设备编号、名称、型号和工位数必填；工位数至少为 1。",
    filterPlaceholder: "筛选设备编号、名称、型号或工位数",
    createSuccess: "设备已新增",
    saveSuccess: "设备已保存",
    deleteSuccess: "设备已删除",
    fields: [
      { field: "device_id", label: "设备编号", type: "text", placeholder: "例如 TEST-05" },
      { field: "device_name", label: "设备名称", type: "text", placeholder: "例如 包装检测机" },
      { field: "device_model", label: "设备型号", type: "text", placeholder: "例如 DM-100" },
      { field: "station_count", label: "工位数", type: "number", min: 1, default: 1 },
      { field: "enabled", label: "状态", type: "checkbox", default: true },
      { field: "remark", label: "备注", type: "text", placeholder: "可选" },
    ],
    validate(rows) {
      const result = [];
      const seen = new Set();
      for (const row of rows) {
        const device_id = cleanText(row.device_id);
        const device_name = cleanText(row.device_name);
        const device_model = cleanText(row.device_model);
        const station_count = toPositiveInt(row.station_count === "" || row.station_count === undefined ? 1 : row.station_count);
        const remark = cleanText(row.remark);
        const enabled = toBool(row.enabled, true);
        if (!device_id && !device_name && !device_model && !remark) continue;
        if (!device_id || !device_name || !device_model) return { rows: null, error: "设备编号、设备名称和设备型号不能为空" };
        if (station_count === null) return { rows: null, error: "设备工位数必须是大于 0 的整数" };
        const key = device_id.toLowerCase();
        if (seen.has(key)) return { rows: null, error: "设备编号不能重复" };
        seen.add(key);
        result.push({ device_id, device_name, device_model, station_count, enabled, remark });
      }
      return { rows: result, error: null };
    },
    deleteConfirm(row) {
      return {
        title: "确认删除设备",
        message: `确定删除设备 ${row.device_id} - ${row.device_name} 吗？\n删除后设备将停用，历史数据保留。`,
        confirmLabel: "确认删除",
        danger: true,
      };
    },
  },
  needle_beds: {
    key: "needle_beds",
    title: "治具",
    listTitle: "治具列表",
    idField: "needle_bed_code",
    createHint: "治具码和治具名称必填；测试单元数量必须大于 0。",
    filterPlaceholder: "筛选治具码、名称或型号",
    createSuccess: "治具已添加",
    saveSuccess: "治具已保存",
    deleteSuccess: "治具已删除",
    fields: [
      { field: "needle_bed_code", label: "治具码", type: "text", placeholder: "例如 FJ-001" },
      { field: "needle_bed_name", label: "治具名称", type: "text", placeholder: "例如 01号治具" },
      { field: "needle_bed_number", label: "识别编号", type: "text", placeholder: "例如 NB-NO-001" },
      { field: "needle_bed_model", label: "治具型号", type: "text", placeholder: "例如 NB-MODEL-A" },
      { field: "unit_count", label: "测试单元", type: "number", min: 1, default: 1 },
      { field: "enabled", label: "状态", type: "checkbox", default: true },
      { field: "remark", label: "备注", type: "text", placeholder: "可选" },
    ],
    validate(rows) {
      const result = [];
      const seen = new Set();
      for (const row of rows) {
        const needle_bed_code = cleanText(row.needle_bed_code);
        const needle_bed_name = cleanText(row.needle_bed_name);
        const needle_bed_number = cleanText(row.needle_bed_number);
        const needle_bed_model = cleanText(row.needle_bed_model);
        const rawUnit = cleanText(row.unit_count);
        const unit_count = rawUnit === "" ? 1 : toPositiveInt(rawUnit);
        const remark = cleanText(row.remark);
        const enabled = toBool(row.enabled, true);
        if (!needle_bed_code && !needle_bed_name && !needle_bed_number && !needle_bed_model && !remark) continue;
        if (!needle_bed_code || !needle_bed_name) return { rows: null, error: "治具码和治具名称不能为空" };
        if (unit_count === null) return { rows: null, error: "测试单元必须是大于 0 的整数" };
        const key = needle_bed_code.toLowerCase();
        if (seen.has(key)) return { rows: null, error: "治具码不能重复" };
        seen.add(key);
        result.push({ needle_bed_code, needle_bed_name, needle_bed_number, needle_bed_model, unit_count, enabled, remark });
      }
      return { rows: result, error: null };
    },
    deleteConfirm(row) {
      return {
        title: "确认删除治具",
        message: `确定删除治具 ${row.needle_bed_code} - ${row.needle_bed_name || ""} 吗？\n删除后，引用该治具型号的工序资源需要重新配置。`,
        confirmLabel: "确认删除",
        danger: true,
      };
    },
  },
  trays: {
    key: "trays",
    title: "载具",
    listTitle: "载具列表",
    idField: "traycode",
    templateField: "traycode",
    createHint: "载具码、名称和型号必填；载具载荷必须大于 0。",
    filterPlaceholder: "筛选载具码、名称或型号",
    createSuccess: "载具已添加",
    saveSuccess: "载具已保存",
    deleteSuccess: "载具已删除",
    fields: [
      { field: "traycode", label: "载具码", type: "text", placeholder: "例如 T02001" },
      { field: "tray_name", label: "载具名称", type: "text", placeholder: "例如 01号载具" },
      { field: "tray_model", label: "载具型号", type: "text", placeholder: "例如 TM-A" },
      { field: "capacity", label: "载具载荷", type: "number", min: 1, default: 1 },
      { field: "enabled", label: "状态", type: "checkbox", default: true },
      { field: "remark", label: "备注", type: "text", placeholder: "可选" },
    ],
    validate(rows) {
      const result = [];
      const seen = new Set();
      for (const row of rows) {
        const traycode = cleanText(row.traycode);
        const tray_name = cleanText(row.tray_name);
        const tray_model = cleanText(row.tray_model);
        const rawCapacity = cleanText(row.capacity);
        const capacity = rawCapacity === "" ? 1 : toPositiveInt(rawCapacity);
        const remark = cleanText(row.remark);
        const enabled = toBool(row.enabled, true);
        if (!traycode && !tray_name && !tray_model && !remark) continue;
        if (!traycode || !tray_name || !tray_model) return { rows: null, error: "载具码、载具名称和载具型号不能为空" };
        if (capacity === null) return { rows: null, error: "载具载荷必须是大于 0 的整数" };
        const key = traycode.toLowerCase();
        if (seen.has(key)) return { rows: null, error: "载具码不能重复" };
        seen.add(key);
        result.push({ traycode, tray_name, tray_model, capacity, enabled, remark });
      }
      return { rows: result, error: null };
    },
    deleteConfirm(row) {
      return {
        title: "确认删除载具",
        message: `确定删除载具 ${row.traycode} - ${row.tray_name || ""}（${row.tray_model || ""}）吗？\n删除后，历史数据中的载具号引用将保留，但不再显示为已注册载具。`,
        confirmLabel: "确认删除",
        danger: true,
      };
    },
  },
};