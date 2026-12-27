/** 工序、组件、设备、治具、载具共用的主数据表格视图。 */
import {
  cleanText,
  cloneRows,
  escapeHtml,
  renderEmpty,
  renderStatusToggle,
  syncStatusToggle,
  toBool,
  toggleStatusButton,
  toNonNegativeInt,
  toPositiveInt,
} from "./shared.js";
import { openModal } from "../shared/modal.js";

function rowIsEmpty(row, fields) {
  return fields
    .filter((field) => !["checkbox", "enabled-count", "stations", "testunits", "usage"].includes(field.type))
    .every((field) => cleanText(row[field.field]) === "");
}

function stationStatesFor(record) {
  const count = toPositiveInt(record?.station_count) ?? 1;
  const stored = new Map();
  for (const item of Array.isArray(record?.station_states) ? record.station_states : []) {
    const stationNo = toNonNegativeInt(item?.station_no);
    if (stationNo !== null && stationNo < count) stored.set(stationNo, toBool(item?.enabled, true));
  }
  return Array.from({ length: count }, (_, index) => {
    const stationNo = index;
    return { station_no: stationNo, enabled: stored.get(stationNo) ?? true };
  });
}

function stationManagerButtonTitle(editable, deviceEnabled) {
  if (!editable) return "只读账号不可切换";
  if (!deviceEnabled) return "设备已停用，可查看工位状态";
  return "打开工位设置";
}

function syncStationManagerButton(button, deviceEnabled, editable) {
  if (!button) return;
  button.classList.toggle("is-device-disabled", !deviceEnabled);
  button.disabled = !editable;
  button.title = stationManagerButtonTitle(editable, deviceEnabled);
}

function renderStationManagerButton(record, editable, rowIndex) {
  const deviceEnabled = toBool(record?.enabled, true);
  return `<button class="btn small resource-unit-manage-btn${deviceEnabled ? "" : " is-device-disabled"}" type="button" data-station-manager data-row-index="${rowIndex}" title="${escapeHtml(stationManagerButtonTitle(editable, deviceEnabled))}"${editable ? "" : " disabled"}>设置工位</button>`;
}

function renderStationManagerContent(record) {
  const deviceEnabled = toBool(record?.enabled, true);
  const stations = stationStatesFor(record);
  const enabledCount = deviceEnabled ? stations.filter((state) => state.enabled).length : 0;
  const deviceId = cleanText(record?.device_id);
  const deviceName = cleanText(record?.device_name) || "未命名设备";
  const deviceModel = cleanText(record?.device_model);
  const meta = [deviceId, deviceModel].filter(Boolean).join(" · ");
  const items = stations.map((state) => {
    const effectiveEnabled = deviceEnabled && state.enabled;
    return `
      <div class="unit-manager-item ${effectiveEnabled ? "is-enabled" : "is-disabled"}" data-station-modal-item="${state.station_no}">
        <div class="unit-manager-item__info">
          <span class="unit-manager-item__name">工位 ${state.station_no + 1}</span>
          <span class="unit-manager-item__status" data-station-modal-status>${effectiveEnabled ? "已启用" : "已停用"}</span>
        </div>
        <button class="unit-switch ${effectiveEnabled ? "is-on" : "is-off"}" type="button" role="switch" aria-checked="${effectiveEnabled}" aria-label="工位 ${state.station_no + 1}" data-station-modal-toggle data-station-no="${state.station_no}" data-station-enabled="${state.enabled}"${deviceEnabled ? "" : " disabled"}>
          <span class="unit-switch__thumb" aria-hidden="true"></span>
        </button>
      </div>`;
  }).join("");
  return `
    <div class="unit-manager">
      <div class="unit-manager-summary">
        <div class="unit-manager-device">
          <strong>${escapeHtml(deviceName)}</strong>
          <span>${escapeHtml(meta || "—")}</span>
        </div>
        <span class="unit-manager-count${enabledCount === 0 ? " is-empty" : ""}" data-station-modal-count>${enabledCount} / ${stations.length} 启用</span>
      </div>
      ${deviceEnabled ? "" : '<div class="unit-manager-notice">设备当前已停用。请先在设备列表中启用设备，再设置工位。</div>'}
      <div class="unit-manager-grid">${items}</div>
      <div class="unit-manager-footer">
        <span class="unit-manager-hint">${deviceEnabled ? "切换后立即生效" : "设备停用期间不可修改"}</span>
        <button class="btn primary" type="button" data-station-modal-done>完成</button>
      </div>
    </div>`;
}

function syncStationManager(modal, record, editable) {
  const deviceEnabled = toBool(record?.enabled, true);
  const stations = stationStatesFor(record);
  const enabledCount = deviceEnabled ? stations.filter((state) => state.enabled).length : 0;
  const count = modal.body.querySelector("[data-station-modal-count]");
  if (count) {
    count.textContent = `${enabledCount} / ${stations.length} 启用`;
    count.classList.toggle("is-empty", enabledCount === 0);
  }
  for (const state of stations) {
    const item = modal.body.querySelector(`[data-station-modal-item="${state.station_no}"]`);
    if (!item) continue;
    const effectiveEnabled = deviceEnabled && state.enabled;
    item.classList.toggle("is-enabled", effectiveEnabled);
    item.classList.toggle("is-disabled", !effectiveEnabled);
    const status = item.querySelector("[data-station-modal-status]");
    if (status) status.textContent = effectiveEnabled ? "已启用" : "已停用";
    const button = item.querySelector("[data-station-modal-toggle]");
    if (!button) continue;
    button.classList.toggle("is-on", effectiveEnabled);
    button.classList.toggle("is-off", !effectiveEnabled);
    button.dataset.stationEnabled = String(state.enabled);
    button.disabled = !editable || !deviceEnabled;
    button.setAttribute("aria-checked", String(effectiveEnabled));
  }
}

function applyStationState(record, stationNo, enabled) {
  if (!record) return;
  const list = Array.isArray(record.station_states) ? record.station_states : [];
  const target = list.find((item) => Number(item?.station_no) === Number(stationNo));
  if (target) target.enabled = Boolean(enabled);
  else list.push({ station_no: Number(stationNo), enabled: Boolean(enabled) });
  record.station_states = list;
}

function testunitStatesFor(record) {
  const count = toPositiveInt(record?.unit_count) ?? 1;
  const stored = new Map();
  for (const item of Array.isArray(record?.testunit_states) ? record.testunit_states : []) {
    const unitNo = toNonNegativeInt(item?.fixture_unit_no);
    if (unitNo === null || unitNo >= count) continue;
    const usageCount = Math.max(0, Number(item?.usage_count) || 0);
    const rawMax = item?.max_usage_count;
    const maxUsage = rawMax === null || rawMax === undefined || rawMax === ""
      ? null
      : toPositiveInt(rawMax);
    stored.set(unitNo, {
      fixture_unit_no: unitNo,
      enabled: toBool(item?.enabled, true),
      usage_count: usageCount,
      max_usage_count: maxUsage,
      usage_limit_reached: maxUsage !== null && usageCount >= maxUsage,
    });
  }
  return Array.from({ length: count }, (_, index) => {
    const unitNo = index;
    return stored.get(unitNo) || {
      fixture_unit_no: unitNo,
      enabled: true,
      usage_count: 0,
      max_usage_count: null,
      usage_limit_reached: false,
    };
  });
}

function resourceChildrenFor(record, key) {
  if (key === "devices") return stationStatesFor(record);
  if (key === "fixtures") return testunitStatesFor(record);
  return [];
}

function resourceEffectiveEnabled(record, key) {
  if (key === "devices" || key === "fixtures") {
    const parentEnabled = toBool(record?.enabled, true);
    return parentEnabled && resourceChildrenFor(record, key).some((state) => state.enabled);
  }
  return toBool(record?.enabled, true);
}

function resourceEffectiveEnabledCount(record, key) {
  if (!toBool(record?.enabled, true)) return 0;
  if (key === "devices" || key === "fixtures") {
    return resourceChildrenFor(record, key).filter((state) => state.enabled).length;
  }
  return 0;
}

function fixtureHighestUsageState(record) {
  const units = testunitStatesFor(record);
  const limited = units.filter((state) => state.max_usage_count !== null);
  if (limited.length) {
    return limited.reduce((best, current) => {
      const currentRate = current.usage_count * best.max_usage_count;
      const bestRate = best.usage_count * current.max_usage_count;
      if (currentRate !== bestRate) return currentRate > bestRate ? current : best;
      if (current.usage_count !== best.usage_count) {
        return current.usage_count > best.usage_count ? current : best;
      }
      return current.fixture_unit_no < best.fixture_unit_no ? current : best;
    });
  }
  if (!units.length) return null;
  return units.reduce((best, current) => {
    if (current.usage_count !== best.usage_count) {
      return current.usage_count > best.usage_count ? current : best;
    }
    return current.fixture_unit_no < best.fixture_unit_no ? current : best;
  });
}

function fixtureHighestUsageText(record) {
  const state = fixtureHighestUsageState(record);
  if (!state) return "0 / 不限";
  return `${state.usage_count} / ${state.max_usage_count === null ? "不限" : state.max_usage_count}`;
}

function fixtureTestunitStatusLabel(state, fixtureEnabled) {
  if (!fixtureEnabled || !state.enabled) return "已停用";
  return state.usage_limit_reached ? "已达上限" : "已启用";
}

function fixtureTestunitUsageLabel(state) {
  return state.max_usage_count === null
    ? `已用 ${state.usage_count} 次 / 不限`
    : `已用 ${state.usage_count} / ${state.max_usage_count} 次`;
}

function renderFixtureUsageSummary(record) {
  const state = fixtureHighestUsageState(record);
  const value = fixtureHighestUsageText(record);
  const title = state
    ? `测试单元 ${state.fixture_unit_no + 1}：${value}${state.usage_limit_reached ? "（已达上限）" : ""}`
    : "暂无测试单元";
  return `<span class="resource-usage-value${state?.usage_limit_reached ? " is-limit" : ""}" title="${escapeHtml(title)}">${escapeHtml(value)}</span>`;
}

function fixtureTestunitManagerButtonTitle(editable, fixtureEnabled) {
  if (!editable) return "只读账号不可切换";
  if (!fixtureEnabled) return "治具已停用，可查看测试单元状态";
  return "打开测试单元设置";
}

function syncFixtureTestunitManagerButton(button, fixtureEnabled, editable) {
  if (!button) return;
  button.classList.toggle("is-device-disabled", !fixtureEnabled);
  button.disabled = !editable;
  button.title = fixtureTestunitManagerButtonTitle(editable, fixtureEnabled);
}

function renderFixtureTestunitManagerButton(record, editable, rowIndex) {
  const fixtureEnabled = toBool(record?.enabled, true);
  return `<button class="btn small resource-unit-manage-btn${fixtureEnabled ? "" : " is-device-disabled"}" type="button" data-testunit-manager data-row-index="${rowIndex}" title="${escapeHtml(fixtureTestunitManagerButtonTitle(editable, fixtureEnabled))}"${editable ? "" : " disabled"}>设置单元</button>`;
}

function renderFixtureTestunitManagerContent(record) {
  const fixtureEnabled = toBool(record?.enabled, true);
  const units = testunitStatesFor(record);
  const enabledCount = fixtureEnabled ? units.filter((state) => state.enabled).length : 0;
  const fixtureCode = cleanText(record?.fixture_code);
  const fixtureName = cleanText(record?.fixture_name) || "未命名治具";
  const fixtureModel = cleanText(record?.fixture_model);
  const meta = [fixtureCode, fixtureModel].filter(Boolean).join(" · ");
  const items = units.map((state) => {
    const effectiveEnabled = fixtureEnabled && state.enabled;
    const limitDisabled = !fixtureEnabled;
    return `
      <div class="unit-manager-item unit-manager-item--fixture ${effectiveEnabled ? "is-enabled" : "is-disabled"}${state.usage_limit_reached ? " is-limit" : ""}" data-testunit-modal-item="${state.fixture_unit_no}">
        <div class="unit-manager-item__main">
          <div class="unit-manager-item__info">
            <span class="unit-manager-item__name">测试单元 ${state.fixture_unit_no + 1}</span>
            <span class="unit-manager-item__status" data-testunit-modal-status>${fixtureTestunitStatusLabel(state, fixtureEnabled)}</span>
          </div>
          <button class="unit-switch ${effectiveEnabled ? "is-on" : "is-off"}" type="button" role="switch" aria-checked="${effectiveEnabled}" aria-label="测试单元 ${state.fixture_unit_no + 1}" data-testunit-modal-toggle data-testunit-no="${state.fixture_unit_no}" data-testunit-enabled="${state.enabled}"${fixtureEnabled ? "" : " disabled"}>
            <span class="unit-switch__thumb" aria-hidden="true"></span>
          </button>
        </div>
        <div class="unit-manager-item__usage">
          <span class="unit-manager-item__usage-text" data-testunit-modal-usage>${fixtureTestunitUsageLabel(state)}</span>
          <label class="unit-manager-limit-field">上限
            <input class="unit-manager-limit-input" type="number" min="1" step="1" placeholder="不限" value="${state.max_usage_count ?? ""}" data-testunit-limit-input aria-label="测试单元 ${state.fixture_unit_no + 1} 使用次数上限"${limitDisabled ? " disabled" : ""}>
          </label>
          <button class="btn small unit-manager-reset-btn" type="button" data-testunit-reset${(!fixtureEnabled || state.usage_count <= 0) ? " disabled" : ""}>重置</button>
        </div>
      </div>`;
  }).join("");
  return `
    <div class="unit-manager">
      <div class="unit-manager-summary">
        <div class="unit-manager-device">
          <strong>${escapeHtml(fixtureName)}</strong>
          <span>${escapeHtml(meta || "—")}</span>
        </div>
        <span class="unit-manager-count${enabledCount === 0 ? " is-empty" : ""}" data-testunit-modal-count>${enabledCount} / ${units.length} 启用</span>
      </div>
      ${fixtureEnabled ? "" : '<div class="unit-manager-notice">治具当前已停用。请先在治具列表中启用治具，再设置测试单元。</div>'}
      <div class="unit-manager-grid">${items}</div>
      <div class="unit-manager-footer">
        <span class="unit-manager-hint">${fixtureEnabled ? "启停、上限修改和重置后立即生效" : "治具停用期间不可修改"}</span>
        <button class="btn primary" type="button" data-testunit-modal-done>完成</button>
      </div>
    </div>`;
}

function syncFixtureTestunitManager(modal, record, editable) {
  const fixtureEnabled = toBool(record?.enabled, true);
  const units = testunitStatesFor(record);
  const enabledCount = fixtureEnabled ? units.filter((state) => state.enabled).length : 0;
  const count = modal.body.querySelector("[data-testunit-modal-count]");
  if (count) {
    count.textContent = `${enabledCount} / ${units.length} 启用`;
    count.classList.toggle("is-empty", enabledCount === 0);
  }
  for (const state of units) {
    const item = modal.body.querySelector(`[data-testunit-modal-item="${state.fixture_unit_no}"]`);
    if (!item) continue;
    const effectiveEnabled = fixtureEnabled && state.enabled;
    item.classList.toggle("is-enabled", effectiveEnabled);
    item.classList.toggle("is-disabled", !effectiveEnabled);
    item.classList.toggle("is-limit", state.usage_limit_reached);
    const status = item.querySelector("[data-testunit-modal-status]");
    if (status) status.textContent = fixtureTestunitStatusLabel(state, fixtureEnabled);
    const usage = item.querySelector("[data-testunit-modal-usage]");
    if (usage) usage.textContent = fixtureTestunitUsageLabel(state);
    const button = item.querySelector("[data-testunit-modal-toggle]");
    if (button) {
      button.classList.toggle("is-on", effectiveEnabled);
      button.classList.toggle("is-off", !effectiveEnabled);
      button.dataset.testunitEnabled = String(state.enabled);
      button.disabled = !editable || !fixtureEnabled;
      button.setAttribute("aria-checked", String(effectiveEnabled));
    }
    const limitInput = item.querySelector("[data-testunit-limit-input]");
    if (limitInput) {
      limitInput.value = state.max_usage_count === null ? "" : String(state.max_usage_count);
      limitInput.disabled = !editable || !fixtureEnabled;
    }
    const resetButton = item.querySelector("[data-testunit-reset]");
    if (resetButton) {
      resetButton.disabled = !editable || !fixtureEnabled || state.usage_count <= 0;
    }
  }
}

function applyTestunitPatch(record, unitNo, patch) {
  if (!record) return;
  const list = Array.isArray(record.testunit_states) ? record.testunit_states : [];
  let target = list.find((item) => Number(item?.fixture_unit_no) === Number(unitNo));
  if (!target) {
    target = {
      fixture_unit_no: Number(unitNo),
      enabled: true,
      usage_count: 0,
      max_usage_count: null,
    };
    list.push(target);
  }
  Object.assign(target, patch);
  record.testunit_states = list;
}

function applyTestunitState(record, unitNo, enabled) {
  applyTestunitPatch(record, unitNo, { enabled: Boolean(enabled) });
}

function renderCreateField(field) {
  if (["checkbox", "enabled-count", "stations", "testunits", "usage"].includes(field.type)) return "";
  const type = field.type === "number" ? "number" : "text";
  const min = field.type === "number" ? ` min="${field.min ?? 1}" step="1"` : "";
  const value = field.default !== undefined ? field.default : "";
  return `<label class="field-label">${escapeHtml(field.label)}<input type="${type}"${min} data-create-field="${escapeHtml(field.field)}" value="${escapeHtml(value)}" placeholder="${escapeHtml(field.placeholder || "")}" autocomplete="off"></label>`;
}

function renderTableCell(field, value, index, editable, record, config) {
  if (field.type === "stations") {
    return renderStationManagerButton(record, editable, index);
  }
  if (field.type === "testunits") {
    return renderFixtureTestunitManagerButton(record, editable, index);
  }
  if (field.type === "enabled-count") {
    const count = resourceEffectiveEnabledCount(record, config.key);
    return `<span class="resource-enabled-count${count === 0 ? " is-empty" : ""}" data-derived-enabled-count="${index}">${count}</span>`;
  }
  if (field.type === "usage") {
    return `<div class="resource-usage-summary" data-fixture-usage-summary="${index}">${renderFixtureUsageSummary(record)}</div>`;
  }
  if (field.type === "checkbox") {
    return renderStatusToggle(
      config.key,
      record?.[config.idField] ?? "",
      resourceEffectiveEnabled(record, config.key),
      editable,
      index,
    );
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
        <form class="resource-create-form resource-create-form--${escapeHtml(config.key)}" data-create-form novalidate>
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
    const tableClass = config.tableClass ? ` ${config.tableClass}` : "";
    const body = rows.map((row, index) => {
      const original = this.store.data[config.key]?.[index] || row;
      return `
        <tr data-row-index="${index}">
          ${config.fields.map((field) => {
            const cellClass = field.type === "checkbox"
              ? ' class="resource-status-cell"'
              : ["stations", "testunits"].includes(field.type)
                ? ' class="resource-unit-cell"'
                : field.type === "usage"
                  ? ' class="resource-usage-cell"'
                  : "";
            return `<td${cellClass}>${renderTableCell(field, row[field.field], index, editable, original, config)}</td>`;
          }).join("")}
          ${editable ? `<td><button class="btn small danger" type="button" data-delete-row="${index}">删除</button></td>` : ""}
        </tr>`;
    }).join("");
    const table = rows.length
      ? `<div class="table-scroll resource-table-scroll">
          <table class="data-table resource-table${tableClass}">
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
      const template = templateSelect.value
        ? (this.store.data[this.config.key] || []).find(
          (row) => String(row[this.config.templateField]) === templateSelect.value,
        )
        : null;
      this._applyCreateTemplate(template);
    });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      this._create();
    });
  }

  _applyCreateTemplate(template) {
    const form = this.container.querySelector("[data-create-form]");
    if (!form) return;
    const errorEl = this.container.querySelector("[data-create-error]");
    if (errorEl) errorEl.textContent = "";
    const clearFields = new Set([
      this.config.idField,
      ...(this.config.templateClearFields || []),
    ]);
    for (const field of this.config.fields) {
      const input = form.querySelector(`[data-create-field="${field.field}"]`);
      if (!input) continue;
      if (!template) {
        input.value = field.default !== undefined ? field.default : "";
        continue;
      }
      input.value = clearFields.has(field.field) ? "" : (template[field.field] ?? "");
    }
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
    this.container.querySelectorAll("[data-station-manager]").forEach((button) => {
      button.addEventListener("click", () => this._openStationManager(Number(button.dataset.rowIndex)));
    });
    this.container.querySelectorAll("[data-testunit-manager]").forEach((button) => {
      button.addEventListener("click", () => this._openFixtureTestunitManager(Number(button.dataset.rowIndex)));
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
    if (this.config.key === "devices" || this.config.key === "fixtures") {
      this._toggleAggregateEnabled(button, index);
      return;
    }
    toggleStatusButton({
      button,
      store: this.store,
      app: this.app,
      key: this.config.key,
      recordId: original[this.config.idField],
      onApplied: (enabled) => {
        if (this.drafts?.[index]) this.drafts[index].enabled = enabled;
        original.enabled = enabled;
        const managerButton = this.container.querySelector(`[data-station-manager][data-row-index="${index}"]`);
        syncStationManagerButton(managerButton, enabled, this.app.isEditable());
        const testunitManagerButton = this.container.querySelector(`[data-testunit-manager][data-row-index="${index}"]`);
        syncFixtureTestunitManagerButton(testunitManagerButton, enabled, this.app.isEditable());
        this._applyFilter();
      },
    });
  }

  async _toggleAggregateEnabled(button, index) {
    if (!button || button.disabled || !this.app.isEditable()) return;
    const key = this.config.key;
    const original = this.store.data[key]?.[index];
    const draft = this.drafts?.[index] || original;
    if (!original || !draft) return;
    const recordId = original[this.config.idField];
    const current = resourceEffectiveEnabled(draft, key);
    button.disabled = true;
    button.classList.add("is-loading");
    try {
      if (current) {
        await this.store.setEnabled(key, recordId, false);
        original.enabled = false;
        if (this.drafts?.[index]) this.drafts[index].enabled = false;
      } else {
        const children = resourceChildrenFor(draft, key);
        const enableAllChildren = !children.some((state) => state.enabled);
        const tasks = [];
        if (!toBool(draft.enabled, true)) {
          tasks.push({ kind: "parent" });
        }
        if (enableAllChildren) {
          for (const state of children) {
            tasks.push({
              kind: key === "devices" ? "station" : "testunit",
              no: key === "devices" ? state.station_no : state.fixture_unit_no,
            });
          }
        }
        const results = await Promise.allSettled(tasks.map((task) => {
          if (task.kind === "parent") return this.store.setEnabled(key, recordId, true);
          if (task.kind === "station") return this.store.setStationEnabled(recordId, task.no, true);
          return this.store.setFixtureTestunitEnabled(recordId, task.no, true);
        }));
        let firstError = null;
        results.forEach((result, taskIndex) => {
          if (result.status === "rejected") {
            if (!firstError) firstError = result.reason;
            return;
          }
          const task = tasks[taskIndex];
          if (task.kind === "parent") {
            original.enabled = true;
            if (this.drafts?.[index]) this.drafts[index].enabled = true;
          } else if (task.kind === "station") {
            applyStationState(original, task.no, true);
            applyStationState(this.drafts?.[index], task.no, true);
          } else {
            applyTestunitState(original, task.no, true);
            applyTestunitState(this.drafts?.[index], task.no, true);
          }
        });
        if (firstError) throw firstError;
      }
      this._refreshResourceRow(index);
      this.app.notify(current ? "已停用" : "已启用", "success");
    } catch (error) {
      this._refreshResourceRow(index);
      this.app.notify(`切换状态失败：${error.message || error}`, "error");
    } finally {
      button.classList.remove("is-loading");
      button.disabled = !this.app.isEditable();
    }
  }

  _refreshResourceRow(index) {
    const key = this.config.key;
    const original = this.store.data[key]?.[index];
    const row = this.drafts?.[index] || original;
    if (!row) return;
    const editable = this.app.isEditable();
    const statusButton = this.container.querySelector(`[data-status-toggle][data-row-index="${index}"]`);
    if (statusButton) {
      syncStatusToggle(statusButton, resourceEffectiveEnabled(row, key), editable);
    }
    const count = this.container.querySelector(`[data-derived-enabled-count="${index}"]`);
    if (count) {
      const value = resourceEffectiveEnabledCount(row, key);
      count.textContent = String(value);
      count.classList.toggle("is-empty", value === 0);
    }
    const usage = this.container.querySelector(`[data-fixture-usage-summary="${index}"]`);
    if (usage) usage.innerHTML = renderFixtureUsageSummary(row);
    const stationButton = this.container.querySelector(`[data-station-manager][data-row-index="${index}"]`);
    if (stationButton) syncStationManagerButton(stationButton, toBool(row.enabled, true), editable);
    const testunitButton = this.container.querySelector(`[data-testunit-manager][data-row-index="${index}"]`);
    if (testunitButton) syncFixtureTestunitManagerButton(testunitButton, toBool(row.enabled, true), editable);
    this._applyFilter();
  }

  _openStationManager(index) {
    if (!this.app.isEditable()) return;
    const record = this.store.data[this.config.key]?.[index];
    if (!record) return;
    const modal = openModal({
      title: `工位设置 · ${record[this.config.idField] || ""}`,
      className: "unit-manager-modal",
      content: renderStationManagerContent(record),
    });
    modal.body.querySelectorAll("[data-station-modal-toggle]").forEach((button) => {
      button.addEventListener("click", () => this._toggleStationInModal(button, index, modal));
    });
    modal.body.querySelector("[data-station-modal-done]")?.addEventListener("click", () => modal.close());
  }

  async _toggleStationInModal(button, index, modal) {
    if (!button || button.disabled || !this.app.isEditable()) return;
    const original = this.store.data[this.config.key]?.[index];
    if (!original || !toBool(original.enabled, true)) return;
    const stationNo = Number(button.dataset.stationNo);
    if (!Number.isFinite(stationNo)) return;
    const current = toBool(button.dataset.stationEnabled, true);
    const next = !current;
    button.disabled = true;
    button.classList.add("is-loading");
    try {
      await this.store.setStationEnabled(original[this.config.idField], stationNo, next);
      applyStationState(original, stationNo, next);
      applyStationState(this.drafts?.[index], stationNo, next);
      syncStationManager(modal, original, this.app.isEditable());
      this._refreshResourceRow(index);
      this.app.notify(`工位 ${stationNo + 1} 已${next ? "启用" : "停用"}`, "success");
    } catch (error) {
      syncStationManager(modal, original, this.app.isEditable());
      this.app.notify(`切换工位状态失败：${error.message || error}`, "error");
    } finally {
      button.classList.remove("is-loading");
    }
  }

  _openFixtureTestunitManager(index) {
    if (!this.app.isEditable()) return;
    const record = this.store.data[this.config.key]?.[index];
    if (!record) return;
    const modal = openModal({
      title: `测试单元设置 · ${record[this.config.idField] || ""}`,
      className: "unit-manager-modal fixture-testunit-modal",
      content: renderFixtureTestunitManagerContent(record),
    });
    modal.body.querySelectorAll("[data-testunit-modal-toggle]").forEach((button) => {
      button.addEventListener("click", () => this._toggleFixtureTestunit(button, index, modal));
    });
    modal.body.querySelectorAll("[data-testunit-limit-input]").forEach((input) => {
      input.addEventListener("change", () => this._saveFixtureTestunitUsageLimit(input, index, modal));
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          input.blur();
        }
      });
    });
    modal.body.querySelectorAll("[data-testunit-reset]").forEach((button) => {
      button.addEventListener("click", () => this._resetFixtureTestunitUsage(button, index, modal));
    });
    modal.body.querySelector("[data-testunit-modal-done]")?.addEventListener("click", () => modal.close());
  }

  async _toggleFixtureTestunit(button, index, modal) {
    if (!button || button.disabled || !this.app.isEditable()) return;
    const original = this.store.data[this.config.key]?.[index];
    if (!original || !toBool(original.enabled, true)) return;
    const unitNo = Number(button.dataset.testunitNo);
    if (!Number.isFinite(unitNo)) return;
    const current = toBool(button.dataset.testunitEnabled, true);
    const next = !current;
    button.disabled = true;
    button.classList.add("is-loading");
    try {
      await this.store.setFixtureTestunitEnabled(original[this.config.idField], unitNo, next);
      applyTestunitState(original, unitNo, next);
      applyTestunitState(this.drafts?.[index], unitNo, next);
      syncFixtureTestunitManager(modal, original, this.app.isEditable());
      this._refreshResourceRow(index);
      this.app.notify(`测试单元 ${unitNo + 1} 已${next ? "启用" : "停用"}`, "success");
    } catch (error) {
      syncFixtureTestunitManager(modal, original, this.app.isEditable());
      this.app.notify(`切换测试单元状态失败：${error.message || error}`, "error");
    } finally {
      button.classList.remove("is-loading");
    }
  }

  _refreshFixtureUsageSummary(index) {
    this._refreshResourceRow(index);
  }

  async _saveFixtureTestunitUsageLimit(input, index, modal) {
    if (!input || input.disabled || !this.app.isEditable()) return;
    const original = this.store.data[this.config.key]?.[index];
    if (!original || !toBool(original.enabled, true)) return;
    const item = input.closest("[data-testunit-modal-item]");
    const unitNo = Number(item?.dataset.testunitModalItem);
    if (!Number.isFinite(unitNo)) return;
    const raw = cleanText(input.value);
    let nextLimit = null;
    if (raw !== "") {
      nextLimit = toPositiveInt(raw);
      if (nextLimit === null) {
        this.app.notify("使用次数上限必须是大于 0 的整数，留空表示不限", "error");
        syncFixtureTestunitManager(modal, original, this.app.isEditable());
        return;
      }
    }
    const current = testunitStatesFor(original).find((state) => state.fixture_unit_no === unitNo);
    if (current && current.max_usage_count === nextLimit) return;
    input.disabled = true;
    try {
      const result = await this.store.setFixtureTestunitUsageLimit(
        original[this.config.idField],
        unitNo,
        nextLimit,
      );
      const applied = result?.max_usage_count === undefined ? nextLimit : result.max_usage_count;
      applyTestunitPatch(original, unitNo, { max_usage_count: applied });
      applyTestunitPatch(this.drafts?.[index], unitNo, { max_usage_count: applied });
      syncFixtureTestunitManager(modal, original, this.app.isEditable());
      this._refreshFixtureUsageSummary(index);
      this._applyFilter();
      this.app.notify(`测试单元 ${unitNo + 1} 使用次数上限已更新`, "success");
    } catch (error) {
      syncFixtureTestunitManager(modal, original, this.app.isEditable());
      this.app.notify(`保存使用次数上限失败：${error.message || error}`, "error");
    }
  }

  async _resetFixtureTestunitUsage(button, index, modal) {
    if (!button || button.disabled || !this.app.isEditable()) return;
    const original = this.store.data[this.config.key]?.[index];
    if (!original || !toBool(original.enabled, true)) return;
    const item = button.closest("[data-testunit-modal-item]");
    const unitNo = Number(item?.dataset.testunitModalItem);
    const state = testunitStatesFor(original).find((entry) => entry.fixture_unit_no === unitNo);
    if (!Number.isFinite(unitNo) || !state || state.usage_count <= 0) return;
    const confirmed = await this.app.confirm({
      title: "重置使用次数",
      message: `确定将治具 ${original[this.config.idField]} 测试单元 ${unitNo + 1} 的使用次数重置为 0 吗？`,
      confirmLabel: "确认重置",
    });
    if (!confirmed) return;
    button.disabled = true;
    button.classList.add("is-loading");
    try {
      await this.store.resetFixtureTestunitUsage(original[this.config.idField], unitNo);
      applyTestunitPatch(original, unitNo, { usage_count: 0 });
      applyTestunitPatch(this.drafts?.[index], unitNo, { usage_count: 0 });
      syncFixtureTestunitManager(modal, original, this.app.isEditable());
      this._refreshFixtureUsageSummary(index);
      this._applyFilter();
      this.app.notify(`测试单元 ${unitNo + 1} 使用次数已重置`, "success");
    } catch (error) {
      syncFixtureTestunitManager(modal, original, this.app.isEditable());
      this.app.notify(`重置使用次数失败：${error.message || error}`, "error");
    } finally {
      button.classList.remove("is-loading");
    }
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
    const deviceEnabled = toBool(row?.enabled, true);
    return this.config.fields.some((field) => {
      if (field.type === "stations") {
        const text = stationStatesFor(row)
          .map((state) => `工位${state.station_no + 1}${deviceEnabled && state.enabled ? "启用" : "停用"}`)
          .join(" ");
        return text.toLowerCase().includes(query);
      }
      if (field.type === "testunits") {
        const text = testunitStatesFor(row)
          .map((state) => `测试单元${state.fixture_unit_no + 1}${deviceEnabled && state.enabled ? "启用" : "停用"}`)
          .join(" ");
        return text.toLowerCase().includes(query);
      }
      if (field.type === "usage") {
        const text = fixtureHighestUsageText(row);
        return text.toLowerCase().includes(query);
      }
      if (field.type === "enabled-count") {
        return String(resourceEffectiveEnabledCount(row, this.config.key)).includes(query);
      }
      const value = field.type === "checkbox"
        ? (resourceEffectiveEnabled(row, this.config.key) ? "启用" : "停用")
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
    tableClass: "device-table",
    idField: "device_id",
    templateField: "device_id",
    createHint: "设备编号、名称、型号和工位数必填；工位数至少为 1；新增设备和工位默认启用。",
    filterPlaceholder: "筛选设备编号、名称、型号、工位数或工位状态",
    createSuccess: "设备已新增",
    saveSuccess: "设备已保存",
    deleteSuccess: "设备已删除",
    fields: [
      { field: "device_id", label: "设备编号", type: "text", placeholder: "例如 TEST-05" },
      { field: "device_name", label: "设备名称", type: "text", placeholder: "例如 包装检测机" },
      { field: "device_model", label: "设备型号", type: "text", placeholder: "例如 DM-100" },
      { field: "enabled", label: "设备状态", type: "checkbox", default: true },
      { field: "station_count", label: "工位数", type: "number", min: 1, default: 1 },
      { field: "enabled_station_count", label: "启用工位数", type: "enabled-count" },
      { field: "station_states", label: "工位设置", type: "stations" },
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
  fixtures: {
    key: "fixtures",
    title: "治具",
    listTitle: "治具列表",
    tableClass: "fixture-table",
    idField: "fixture_code",
    templateField: "fixture_code",
    templateClearFields: ["fixture_number"],
    createHint: "治具码和治具名称必填；可从原有模板预填名称、型号、测试单元数和备注；测试单元数必须大于 0；新增治具和测试单元默认启用；使用次数上限在“设置单元”弹窗中配置，留空表示不限。",
    filterPlaceholder: "筛选治具码、名称、型号、测试单元数、使用次数或单元状态",
    createSuccess: "治具已添加",
    saveSuccess: "治具已保存",
    deleteSuccess: "治具已删除",
    fields: [
      { field: "fixture_code", label: "治具码", type: "text", placeholder: "例如 FJ-001" },
      { field: "fixture_name", label: "治具名称", type: "text", placeholder: "例如 01号治具" },
      { field: "fixture_number", label: "识别编号", type: "text", placeholder: "例如 NB-NO-001" },
      { field: "fixture_model", label: "治具型号", type: "text", placeholder: "例如 NB-MODEL-A" },
      { field: "enabled", label: "治具状态", type: "checkbox", default: true },
      { field: "unit_count", label: "测试单元数", type: "number", min: 1, default: 1 },
      { field: "enabled_unit_count", label: "启用单元数", type: "enabled-count" },
      { field: "usage_summary", label: "最高使用率", type: "usage" },
      { field: "testunit_states", label: "测试单元设置", type: "testunits" },
      { field: "remark", label: "备注", type: "text", placeholder: "可选" },
    ],
    validate(rows) {
      const result = [];
      const seen = new Set();
      for (const row of rows) {
        const fixture_code = cleanText(row.fixture_code);
        const fixture_name = cleanText(row.fixture_name);
        const fixture_number = cleanText(row.fixture_number);
        const fixture_model = cleanText(row.fixture_model);
        const rawUnit = cleanText(row.unit_count);
        const unit_count = rawUnit === "" ? 1 : toPositiveInt(rawUnit);
        const remark = cleanText(row.remark);
        const enabled = toBool(row.enabled, true);
        if (!fixture_code && !fixture_name && !fixture_number && !fixture_model && !remark) continue;
        if (!fixture_code || !fixture_name) return { rows: null, error: "治具码和治具名称不能为空" };
        if (unit_count === null) return { rows: null, error: "测试单元必须是大于 0 的整数" };
        const key = fixture_code.toLowerCase();
        if (seen.has(key)) return { rows: null, error: "治具码不能重复" };
        seen.add(key);
        result.push({ fixture_code, fixture_name, fixture_number, fixture_model, unit_count, enabled, remark });
      }
      return { rows: result, error: null };
    },
    deleteConfirm(row) {
      return {
        title: "确认删除治具",
        message: `确定删除治具 ${row.fixture_code} - ${row.fixture_name || ""} 吗？\n删除后，引用该治具型号的工序资源需要重新配置。`,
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