/** 工艺视图：工艺 → 工序 → 设备型号 → 工位治具 / 组件程序绑定。 */
import {
  cleanText,
  cloneRows,
  compareVersionsDesc,
  escapeHtml,
  renderEmpty,
  renderStatusToggle,
  toBool,
  toggleStatusButton,
  toNonNegativeInt,
  toPositiveInt,
  uniqueSorted,
} from "./shared.js";
import { openModal } from "../shared/modal.js";

function normalizeProcessRow(row) {
  const code = cleanText(row?.process_code);
  return {
    id: row?.id ?? null,
    process_code: code,
    process_name: cleanText(row?.process_name) || code,
    enabled: toBool(row?.enabled, true),
    remark: cleanText(row?.remark),
  };
}

function validateProcesses(rows) {
  const result = [];
  const seen = new Set();
  for (const row of rows) {
    const code = cleanText(row.process_code);
    const name = cleanText(row.process_name);
    const remark = cleanText(row.remark);
    if (!code && !name && !remark) continue;
    if (!code) return { rows: null, error: "工艺号不能为空" };
    if (seen.has(code)) return { rows: null, error: "工艺号不能重复" };
    seen.add(code);
    result.push({
      id: row.id ?? null,
      process_code: code,
      process_name: name || code,
      enabled: toBool(row.enabled, true),
      remark,
    });
  }
  return { rows: result, error: null };
}

function validateRoutes(rows) {
  const result = [];
  const seenSteps = new Set();
  const seenSeq = new Set();
  for (const row of rows) {
    const stepNo = cleanText(row.step_no);
    const rawSeq = cleanText(row.sequence_no);
    if (!stepNo && !rawSeq && !cleanText(row.remark)) continue;
    const sequenceNo = toPositiveInt(rawSeq);
    if (sequenceNo === null) return { rows: null, error: "顺序号必须是大于 0 的整数" };
    if (!stepNo) return { rows: null, error: "请选择工序" };
    if (seenSteps.has(stepNo)) return { rows: null, error: "同一工艺中工序不能重复" };
    if (seenSeq.has(sequenceNo)) return { rows: null, error: "同一工艺中顺序号不能重复" };
    seenSteps.add(stepNo);
    seenSeq.add(sequenceNo);
    result.push({
      id: row.id ?? null,
      sequence_no: sequenceNo,
      step_no: stepNo,
      remark: cleanText(row.remark),
    });
  }
  return { rows: result, error: null };
}

function stationCountsByModel(devices) {
  const counts = new Map();
  for (const item of devices || []) {
    const model = cleanText(item?.device_model);
    if (!model) continue;
    const count = Math.max(1, Number(item?.station_count) || 1);
    counts.set(model, Math.max(counts.get(model) || 1, count));
  }
  return counts;
}

function optionHtml(options, selected, emptyLabel = "请选择") {
  const values = uniqueSorted([...(options || []), selected ? cleanText(selected) : ""]);
  return `<option value="">${escapeHtml(emptyLabel)}</option>${values.map((value) => `<option value="${escapeHtml(value)}" ${String(value) === String(selected || "") ? "selected" : ""}>${escapeHtml(value)}</option>`).join("")}`;
}

function labeledOptionsHtml(options, selected, emptyLabel = "请选择") {
  const seen = new Set();
  const items = [];
  for (const option of options || []) {
    const value = cleanText(option?.value);
    if (!value || seen.has(value)) continue;
    seen.add(value);
    items.push({ value, label: cleanText(option?.label) || value });
  }
  const current = cleanText(selected);
  if (current && !seen.has(current)) items.push({ value: current, label: `${current}（已失效）` });
  return `<option value="">${escapeHtml(emptyLabel)}</option>${items.map((item) => `<option value="${escapeHtml(item.value)}" ${item.value === current ? "selected" : ""}>${escapeHtml(item.label)}</option>`).join("")}`;
}

function blankDeviceModel() {
  return { device_model: "", station_fixtures: [], program_bindings: [] };
}

function blankStepDraft(processCode, stepNo, routeStepId = null) {
  return {
    process_code: processCode,
    step_no: stepNo,
    route_step_id: routeStepId,
    tray_models: [],
    device_models: [],
  };
}


function normalizeBindingFromRow(row) {
  return {
    id: row?.id ?? null,
    component_id: row?.component_id ?? "",
    component_code: cleanText(row?.component_code),
    component_name: cleanText(row?.component_name),
    program_code: cleanText(row?.program_code),
    program_version: cleanText(row?.program_version),
    program_plan_id: row?.program_plan_id ?? "",
    program_plan_name: cleanText(row?.program_plan_name),
  };
}

function buildStepDraft(store, processCode, stepNo) {
  const route = (store.data.process_routes || []).find(
    (item) => cleanText(item.process_code) === processCode && cleanText(item.step_no) === stepNo,
  );
  const routeStepId = route?.id ?? null;
  const trayModels = (store.data.process_step_tray_models || [])
    .filter((row) => String(row.route_step_id) === String(routeStepId))
    .map((row) => cleanText(row.tray_model))
    .filter(Boolean);
  const deviceModels = (store.data.process_step_device_models || [])
    .filter((row) => String(row.route_step_id) === String(routeStepId))
    .map((row) => {
      const fixtures = (store.data.process_step_station_fixtures || [])
        .filter((item) => String(item.step_device_model_id) === String(row.id))
        .map((item) => ({
          id: item.id,
          station_no: Number(item.station_no),
          fixture_model: cleanText(item.fixture_model),
        }))
        .sort((a, b) => Number(a.station_no) - Number(b.station_no));
      const bindings = (store.data.process_step_program_bindings || [])
        .filter((item) => String(item.step_device_model_id) === String(row.id))
        .map(normalizeBindingFromRow);
      return {
        id: row.id,
        device_model: cleanText(row.device_model),
        station_fixtures: fixtures,
        program_bindings: bindings,
      };
    });
  return {
    route_step_id: routeStepId,
    process_code: processCode,
    step_no: stepNo,
    tray_models: trayModels,
    device_models: deviceModels,
  };
}

function findPlan(store, planId) {
  return (store.data.program_plans || []).find((item) => String(item.id) === String(planId)) || null;
}

function bindingProgramValid(store, binding) {
  const plan = findPlan(store, binding.program_plan_id);
  if (!plan) return false;
  const program = (store.data.programs || []).find(
    (item) => cleanText(item.program_code) === cleanText(plan.program_code),
  );
  const version = (store.data.program_versions || []).find(
    (item) => cleanText(item.program_code) === cleanText(plan.program_code)
      && cleanText(item.program_version) === cleanText(plan.program_version),
  );
  return Boolean(
    program && version && toBool(program.enabled, true) && toBool(version.enabled, true),
  );
}

function stepBindingValid(store, draft, componentId) {
  return (draft?.device_models || []).some((model) =>
    (model.program_bindings || []).some((binding) =>
      String(binding.component_id) === String(componentId) && bindingProgramValid(store, binding),
    ),
  );
}

function stepPayloadFromDraft(store, processCode, stepNo, draft) {
  return {
    process_code: processCode,
    step_no: stepNo,
    tray_models: [...new Set((draft.tray_models || []).map(cleanText).filter(Boolean))],
    device_models: (draft.device_models || []).map((model) => ({
      device_model: cleanText(model.device_model),
      station_fixtures: (model.station_fixtures || []).map((fixture) => ({
        station_no: fixture.station_no,
        fixture_model: cleanText(fixture.fixture_model),
      })),
      program_bindings: (model.program_bindings || [])
        .filter((binding) => cleanText(binding.component_id) || cleanText(binding.program_plan_id))
        .map((binding) => ({
          component_id: Number(binding.component_id),
          program_plan_id: Number(binding.program_plan_id),
        })),
    })),
  };
}

function configRowsForProcess(store, processCode) {
  const routes = (store.data.process_routes || [])
    .filter((route) => cleanText(route.process_code) === processCode)
    .sort((a, b) => Number(a.sequence_no || 0) - Number(b.sequence_no || 0));
  return routes.map((route) => {
    const stepNo = cleanText(route.step_no);
    return stepPayloadFromDraft(store, processCode, stepNo, buildStepDraft(store, processCode, stepNo));
  });
}

function validateStepDraft(store, draft, stationCounts) {
  const processCode = cleanText(draft.process_code);
  const stepNo = cleanText(draft.step_no);
  const seenModels = new Set();
  const models = [];
  for (const model of draft.device_models || []) {
    const modelName = cleanText(model.device_model);
    if (!modelName) return { error: `工序 ${stepNo} 存在未选择设备型号的配置` };
    if (!stationCounts.has(modelName)) {
      return { error: `设备型号 ${modelName} 未在设备主数据中配置` };
    }
    if (seenModels.has(modelName)) {
      return { error: `工序 ${stepNo} 的设备型号 ${modelName} 重复` };
    }
    seenModels.add(modelName);
    const limit = stationCounts.get(modelName) || 1;
    const seenStations = new Set();
    const fixtures = [];
    for (const fixture of model.station_fixtures || []) {
      const stationNo = toNonNegativeInt(fixture.station_no);
      if (stationNo === null) return { error: `设备型号 ${modelName} 的工位号必须是非负整数` };
      if (stationNo >= limit) {
        return { error: `工序 ${stepNo}：设备型号 ${modelName} 工位 ${stationNo + 1} 超出该型号最大工位数 ${limit}` };
      }
      if (seenStations.has(stationNo)) {
        return { error: `工序 ${stepNo}：设备型号 ${modelName} 工位 ${stationNo + 1} 重复` };
      }
      seenStations.add(stationNo);
      fixtures.push({ station_no: stationNo, fixture_model: cleanText(fixture.fixture_model) });
    }
    const seenComponents = new Set();
    const bindings = [];
    for (const binding of model.program_bindings || []) {
      const componentId = cleanText(binding.component_id);
      const planId = cleanText(binding.program_plan_id);
      if (!componentId && !planId) continue;
      if (!componentId) return { error: `设备型号 ${modelName} 的组件程序绑定缺少组件` };
      if (!planId) return { error: `设备型号 ${modelName} 的组件程序绑定缺少程序计划` };
      if (seenComponents.has(componentId)) {
        return { error: `工序 ${stepNo} 设备型号 ${modelName} 下同一组件只能绑定一个程序计划` };
      }
      if (!bindingProgramValid(store, binding)) {
        return { error: `设备型号 ${modelName} 选中的程序计划不存在或已失效` };
      }
      seenComponents.add(componentId);
      bindings.push({ component_id: Number(componentId), program_plan_id: Number(planId) });
    }
    models.push({
      device_model: modelName,
      station_fixtures: fixtures,
      program_bindings: bindings,
    });
  }
  return {
    error: null,
    payload: {
      process_code: processCode,
      step_no: stepNo,
      tray_models: [...new Set((draft.tray_models || []).map(cleanText).filter(Boolean))],
      device_models: models,
    },
  };
}


export class ProcessesView {
  constructor({ container, store, app }) {
    this.container = container;
    this.store = store;
    this.app = app;
    this.processDrafts = null;
    this.dirtyProcesses = false;
    this.filter = "";
    this.selectedCode = "";
    this.routeDrafts = new Map();
    this.routeDirty = new Set();
    this.stepDrafts = new Map();
    this.stepDirty = new Map();
    this.activeStepByProcess = new Map();
  }

  reset() {
    this.processDrafts = cloneRows(this.store.data.processes || []).map(normalizeProcessRow);
    this.dirtyProcesses = false;
    this.routeDrafts.clear();
    this.routeDirty.clear();
    this.stepDrafts.clear();
    this.stepDirty.clear();
    this.activeStepByProcess.clear();
    const codes = new Set((this.store.data.processes || []).map((item) => cleanText(item.process_code)));
    if (!codes.has(this.selectedCode)) this.selectedCode = "";
  }

  render() {
    if (this.processDrafts === null) this.reset();
    const editable = this.app.isEditable();
    this.container.innerHTML = `
      ${editable ? this._renderCreate() : ""}
      ${this._renderList(editable)}
      <div data-detail-host></div>
    `;
    if (editable) this._bindCreate();
    this._bindList(editable);
    this._renderDetail();
    this._applyFilter();
    this._syncButtons();
  }

  _renderCreate() {
    const templateOptions = (this.store.data.processes || [])
      .map((item) => `<option value="${escapeHtml(item.process_code)}">${escapeHtml(item.process_code)} - ${escapeHtml(item.process_name || "")}</option>`)
      .join("");
    return `
      <section class="surface resource-card" data-process-create-card>
        <div class="resource-card__header">
          <div>
            <h2>新增工艺</h2>
            <p>工艺号唯一；可从现有工艺复制路线、设备型号、工位治具与组件程序绑定。</p>
          </div>
        </div>
        <form class="resource-create-form resource-process-form" data-process-create-form novalidate>
          <label class="field-label resource-process-form__template">从原有模板中新建<select data-process-template><option value="">空白新增</option>${templateOptions}</select></label>
          <label class="field-label">工艺号<input type="text" data-process-create-field="process_code" placeholder="例如 PROC-003" autocomplete="off"></label>
          <label class="field-label">工艺名称<input type="text" data-process-create-field="process_name" placeholder="例如 电源板工艺B" autocomplete="off"></label>
          <label class="field-label resource-process-form__remark">备注<input type="text" data-process-create-field="remark" placeholder="可选" autocomplete="off"></label>
          <button class="btn primary resource-process-form__submit" type="submit" data-process-create-submit>新增工艺</button>
        </form>
        <div class="resource-muted" data-process-template-hint></div>
        <div class="form-error" data-process-create-error role="alert"></div>
      </section>`;
  }

  _renderList(editable) {
    const rows = this.processDrafts || [];
    const body = rows.map((draft, index) => {
      const original = this.store.data.processes[index] || draft;
      const selected = this.selectedCode === original.process_code;
      const codeCell = editable
        ? `<input class="resource-table-input" type="text" data-process-index="${index}" data-process-field="process_code" value="${escapeHtml(draft.process_code || "")}" aria-label="工艺号">`
        : escapeHtml(draft.process_code || "");
      const nameCell = editable
        ? `<input class="resource-table-input" type="text" data-process-index="${index}" data-process-field="process_name" value="${escapeHtml(draft.process_name || "")}" aria-label="工艺名称">`
        : escapeHtml(draft.process_name || "");
      const enabledCell = renderStatusToggle("processes", original.process_code, draft.enabled, editable, index);
      const remarkCell = editable
        ? `<input class="resource-table-input" type="text" data-process-index="${index}" data-process-field="remark" value="${escapeHtml(draft.remark || "")}" aria-label="备注">`
        : escapeHtml(draft.remark || "");
      const actionCell = editable
        ? `<td><button class="btn small danger" type="button" data-process-delete="${index}">删除</button></td>`
        : "";
      return `<tr data-process-index="${index}" class="${selected ? "is-selected" : ""}" tabindex="0" role="button" aria-selected="${selected}">
        <td>${codeCell}</td>
        <td>${nameCell}</td>
        <td class="resource-status-cell">${enabledCell}</td>
        <td>${remarkCell}</td>
        ${actionCell}
      </tr>`;
    }).join("");
    const table = rows.length
      ? `<div class="table-scroll resource-table-scroll">
          <table class="data-table resource-table process-table data-table--selectable">
            <thead><tr><th>工艺号</th><th>工艺名称</th><th>状态</th><th>备注</th>${editable ? "<th>操作</th>" : ""}</tr></thead>
            <tbody>${body}</tbody>
          </table>
        </div>
        <div class="empty-state compact" data-process-filter-empty hidden>没有匹配当前筛选条件的工艺</div>`
      : renderEmpty("暂无工艺，请新增");
    return `
      <section class="surface resource-card" data-process-list-card>
        <div class="resource-card__header">
          <div>
            <h2>工艺列表</h2>
            <p data-process-list-meta></p>
          </div>
          <div class="resource-toolbar">
            <input class="resource-filter-input" type="search" data-process-filter value="${escapeHtml(this.filter)}" placeholder="筛选工艺号、名称或备注" aria-label="筛选工艺">
            ${editable ? '<button class="btn" type="button" data-process-reset hidden>取消修改</button><button class="btn primary" type="button" data-process-save disabled>保存修改</button>' : ""}
          </div>
        </div>
        ${table}
        <div class="form-error" data-process-list-error role="alert"></div>
      </section>`;
  }

  _bindCreate() {
    const form = this.container.querySelector("[data-process-create-form]");
    if (!form) return;
    const templateSelect = form.querySelector("[data-process-template]");
    const hint = this.container.querySelector("[data-process-template-hint]");
    templateSelect?.addEventListener("change", () => {
      const template = this.store.data.processes.find((item) => item.process_code === templateSelect.value);
      form.querySelectorAll("[data-process-create-field]").forEach((input) => {
        const name = input.dataset.processCreateField;
        if (name === "process_code") {
          input.value = "";
          return;
        }
        input.value = template ? (template[name] ?? "") : "";
      });
      if (hint) {
        hint.textContent = template ? `将复制模板工艺 ${template.process_code} 的路线、设备型号、工位治具和组件程序绑定。` : "";
      }
    });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      this._createProcess();
    });
  }

  _bindList(editable) {
    const filter = this.container.querySelector("[data-process-filter]");
    filter?.addEventListener("input", () => {
      this.filter = filter.value;
      this._applyFilter();
      this._syncButtons();
    });
    this.container.querySelector("[data-process-reset]")?.addEventListener("click", () => {
      this.reset();
      this.render();
    });
    this.container.querySelector("[data-process-save]")?.addEventListener("click", () => this._saveProcesses());
    this.container.querySelectorAll("tr[data-process-index]").forEach((row) => {
      const select = () => this._selectProcess(Number(row.dataset.processIndex));
      row.addEventListener("click", (event) => {
        if (event.target.closest("input, select, textarea, button, a, label")) return;
        select();
      });
      row.addEventListener("keydown", (event) => {
        if (event.target !== row || !["Enter", " "].includes(event.key)) return;
        event.preventDefault();
        select();
      });
    });
    this.container.querySelectorAll("[data-status-toggle]").forEach((button) => {
      button.addEventListener("click", () => this._toggleProcessEnabled(button));
    });
    if (!editable) return;
    this.container.querySelectorAll("[data-process-index][data-process-field]").forEach((input) => {
      const eventName = input.tagName === "SELECT" ? "change" : "input";
      input.addEventListener(eventName, () => {
        const index = Number(input.dataset.processIndex);
        const field = input.dataset.processField;
        if (!this.processDrafts[index]) return;
        this.processDrafts[index][field] = input.value;
        this.dirtyProcesses = true;
        input.closest("tr")?.classList.add("is-dirty");
        this._syncButtons();
      });
    });
    this.container.querySelectorAll("[data-process-delete]").forEach((button) => {
      button.addEventListener("click", () => this._deleteProcess(Number(button.dataset.processDelete)));
    });
  }

  _selectProcess(index) {
    const process = this.store.data.processes[index];
    if (!process) return;
    if (this.selectedCode === process.process_code) {
      this.selectedCode = "";
      this._renderDetail();
      this._markSelectedRow();
      return;
    }
    this.selectedCode = process.process_code;
    this._renderDetail();
    this._markSelectedRow();
  }

  _markSelectedRow() {
    this.container.querySelectorAll("tr[data-process-index]").forEach((tr) => {
      const original = this.store.data.processes[Number(tr.dataset.processIndex)];
      const selected = original?.process_code === this.selectedCode;
      tr.classList.toggle("is-selected", selected);
      tr.setAttribute("aria-selected", String(selected));
    });
  }

  _toggleProcessEnabled(button) {
    const index = Number(button.dataset.rowIndex);
    const original = this.store.data.processes[index];
    if (!original) return;
    toggleStatusButton({
      button,
      store: this.store,
      app: this.app,
      key: "processes",
      recordId: original.process_code,
      onApplied: (enabled) => {
        if (this.processDrafts?.[index]) this.processDrafts[index].enabled = enabled;
        original.enabled = enabled;
        this._renderDetail();
        this._applyFilter();
      },
    });
  }

  _readCreateForm() {
    const form = this.container.querySelector("[data-process-create-form]");
    const values = {};
    form?.querySelectorAll("[data-process-create-field]").forEach((input) => {
      values[input.dataset.processCreateField] = input.value;
    });
    return values;
  }

  async _createProcess() {
    const errorEl = this.container.querySelector("[data-process-create-error]");
    if (errorEl) errorEl.textContent = "";
    if (this.dirtyProcesses) {
      if (errorEl) errorEl.textContent = "请先保存或取消工艺列表修改，再新增工艺";
      return;
    }
    const values = this._readCreateForm();
    const code = cleanText(values.process_code);
    if (!code) {
      if (errorEl) errorEl.textContent = "工艺号不能为空";
      return;
    }
    if (this.store.data.processes.some((item) => item.process_code === code)) {
      if (errorEl) errorEl.textContent = "工艺号已存在";
      return;
    }
    const templateCode = cleanText(this.container.querySelector("[data-process-template]")?.value);
    const newProcess = normalizeProcessRow({
      process_code: code,
      process_name: values.process_name,
      enabled: true,
      remark: values.remark,
    });
    const submit = this.container.querySelector("[data-process-create-submit]");
    if (submit) submit.disabled = true;
    try {
      const processes = [...(this.store.data.processes || []).map(normalizeProcessRow), newProcess];
      await this.store.post("processes", processes);
      if (templateCode) {
        const templateRoutes = (this.store.data.process_routes || []).filter((route) => route.process_code === templateCode);
        const existingRoutes = (this.store.data.process_routes || [])
          .map((route) => ({ id: route.id, process_code: route.process_code, sequence_no: Number(route.sequence_no), step_no: String(route.step_no), remark: route.remark || "" }));
        const copiedRoutes = templateRoutes.map((route) => ({
          process_code: code,
          sequence_no: Number(route.sequence_no),
          step_no: String(route.step_no),
          remark: route.remark || "",
        }));
        await this.store.post("process_routes", [...existingRoutes, ...copiedRoutes]);
        const templateConfigs = configRowsForProcess(this.store, templateCode).map((row) => ({ ...row, process_code: code }));
        if (templateConfigs.length) await this.store.post("process_step_configuration", templateConfigs);
      }
      this.selectedCode = code;
      await this.app.reload();
      this.app.notify(
        templateCode ? `工艺 ${code} 已新增（从原有模板 ${templateCode} 新建）` : `工艺 ${code} 已新增`,
        "success",
      );
    } catch (error) {
      const message = error.message || String(error);
      if (errorEl) errorEl.textContent = `新增工艺失败：${message}`;
      this.app.notify(`新增工艺失败：${message}`, "error");
      await this.app.reload();
    } finally {
      if (submit) submit.disabled = false;
    }
  }

  async _saveProcesses() {
    const errorEl = this.container.querySelector("[data-process-list-error]");
    if (errorEl) errorEl.textContent = "";
    const validated = validateProcesses(this.processDrafts || []);
    if (validated.error) {
      if (errorEl) errorEl.textContent = validated.error;
      this.app.notify(validated.error, "error");
      return;
    }
    const selectedIndex = (this.store.data.processes || []).findIndex((item) => item.process_code === this.selectedCode);
    const newSelectedCode = selectedIndex >= 0
      ? cleanText(this.processDrafts?.[selectedIndex]?.process_code)
      : this.selectedCode;
    const saveButton = this.container.querySelector("[data-process-save]");
    if (saveButton) saveButton.disabled = true;
    try {
      await this.store.post("processes", validated.rows);
      this.selectedCode = newSelectedCode || "";
      await this.app.reload();
      this.app.notify("工艺列表已保存", "success");
    } catch (error) {
      if (errorEl) errorEl.textContent = `保存失败：${error.message || error}`;
      this.app.notify(`保存工艺列表失败：${error.message || error}`, "error");
      await this.app.reload();
    } finally {
      if (saveButton) saveButton.disabled = false;
    }
  }

  async _deleteProcess(index) {
    const target = this.store.data.processes[index];
    if (!target) return;
    const confirmed = await this.app.confirm({
      title: "确认删除工艺",
      message: `确定删除工艺 ${target.process_code} - ${target.process_name || ""} 吗？\n删除后其工序路线、设备型号配置和组件程序绑定会一并删除。`,
      confirmLabel: "确认删除",
      danger: true,
    });
    if (!confirmed) return;
    const code = target.process_code;
    try {
      const remainingProcesses = (this.store.data.processes || [])
        .filter((item) => item.process_code !== code)
        .map(normalizeProcessRow);
      const remainingRoutes = (this.store.data.process_routes || [])
        .filter((item) => item.process_code !== code)
        .map((item) => ({ id: item.id, process_code: item.process_code, sequence_no: Number(item.sequence_no), step_no: String(item.step_no), remark: item.remark || "" }));
      await this.store.post("processes", remainingProcesses);
      await this.store.post("process_routes", remainingRoutes);
      if (this.selectedCode === code) this.selectedCode = "";
      await this.app.reload();
      this.app.notify(`工艺 ${code} 已删除`, "success");
    } catch (error) {
      this.app.notify(`删除工艺失败：${error.message || error}`, "error");
      await this.app.reload();
    }
  }

  _currentRoutes(code) {
    return (this.store.data.process_routes || [])
      .filter((route) => route.process_code === code)
      .sort((a, b) => Number(a.sequence_no || 0) - Number(b.sequence_no || 0))
      .map((route) => ({
        id: route.id ?? null,
        sequence_no: Number(route.sequence_no) || 0,
        step_no: String(route.step_no || ""),
        remark: cleanText(route.remark),
      }));
  }

  _ensureRouteDraft(code) {
    if (!this.routeDrafts.has(code)) {
      this.routeDrafts.set(code, this._currentRoutes(code));
    }
    return this.routeDrafts.get(code);
  }

  _stepDraft(code, stepNo) {
    if (!this.stepDrafts.has(code)) this.stepDrafts.set(code, new Map());
    const byStep = this.stepDrafts.get(code);
    if (!byStep.has(stepNo)) {
      byStep.set(stepNo, buildStepDraft(this.store, code, stepNo));
    }
    return byStep.get(stepNo);
  }

  _setStepDirty(code, stepNo, dirty) {
    if (!this.stepDirty.has(code)) this.stepDirty.set(code, new Set());
    const set = this.stepDirty.get(code);
    if (dirty) set.add(stepNo);
    else set.delete(stepNo);
    if (!set.size) this.stepDirty.delete(code);
  }

  _isStepDirty(code, stepNo) {
    return this.stepDirty.get(code)?.has(stepNo) || false;
  }

  _isProcessConfigDirty(code) {
    return (this.stepDirty.get(code)?.size || 0) > 0;
  }

  _stepLabel(stepNo) {
    const step = (this.store.data.steps || []).find((item) => String(item.step_no) === String(stepNo));
    return step ? `${step.step_no} - ${step.step_name || ""}` : String(stepNo);
  }

  _stepOptions(currentStep) {
    const enabled = (this.store.data.steps || []).filter((step) => toBool(step.enabled, true));
    const options = enabled.map((step) => ({ value: String(step.step_no), label: `${step.step_no} - ${step.step_name || ""}` }));
    const current = String(currentStep || "");
    if (current && !options.some((item) => item.value === current)) {
      const step = (this.store.data.steps || []).find((item) => String(item.step_no) === current);
      options.push({ value: current, label: step ? `${step.step_no} - ${step.step_name || ""}（已停用）` : `${current}（未配置）` });
    }
    return options;
  }

  _renderDetail() {
    const host = this.container.querySelector("[data-detail-host]");
    if (!host) return;
    const process = (this.store.data.processes || []).find((item) => item.process_code === this.selectedCode);
    if (!process) {
      host.innerHTML = `
        <section class="surface resource-card" data-detail-placeholder>
          <div class="resource-card__header">
            <div><h2>工艺详情</h2><p>请在上方工艺列表中选择一个工艺查看路线与工序配置。</p></div>
          </div>
        </section>`;
      return;
    }
    const editable = this.app.isEditable();
    const code = process.process_code;
    const routeDraft = this._ensureRouteDraft(code);
    const routeDirty = this.routeDirty.has(code);
    const orderedSteps = [...routeDraft]
      .filter((route) => cleanText(route.step_no))
      .sort((a, b) => Number(a.sequence_no || 0) - Number(b.sequence_no || 0))
      .map((route) => cleanText(route.step_no))
      .filter((step, index, list) => list.indexOf(step) === index);
    let activeStep = this.activeStepByProcess.get(code) || orderedSteps[0] || "";
    if (!orderedSteps.includes(activeStep)) activeStep = orderedSteps[0] || "";
    this.activeStepByProcess.set(code, activeStep);
    if (activeStep) this._stepDraft(code, activeStep);
    host.innerHTML = `
      <section class="surface resource-card process-detail" data-detail-card>
        <div class="resource-card__header">
          <div>
            <h2>工艺详情：${escapeHtml(process.process_code)}</h2>
            <p>${escapeHtml(process.process_name || "")} · 组件可用性由每个工序的组件程序绑定共同决定</p>
          </div>
          <span class="resource-badge ${toBool(process.enabled, true) ? "enabled" : "disabled"}">${toBool(process.enabled, true) ? "启用" : "停用"}</span>
        </div>
        <div class="notice-banner compact" data-detail-warning hidden>工艺列表有未保存修改，请先保存或取消后再编辑路线与工序配置。</div>
        <div class="process-detail__section">
          <div class="section-heading">
            <div><h3>组件可用工艺判断</h3><p>组件必须在每个工序下至少有一条有效组件程序绑定，才可将该工艺视为可用。</p></div>
          </div>
          ${this._renderAvailability(code, orderedSteps)}
        </div>
        <div class="process-detail__section">
          <div class="section-heading">
            <div><h3>工艺路线</h3><p>串行路线按顺序号从小到大执行；下一工序由顺序推导，每个工序可填写工序备注。</p></div>
            ${editable ? `<div class="resource-actions">
              <button class="btn small" type="button" data-add-route>新增路线</button>
              <button class="btn small" type="button" data-reset-routes ${routeDirty ? "" : "hidden"}>取消路线修改</button>
              <button class="btn primary small" type="button" data-save-routes disabled>保存工艺路线</button>
            </div>` : ""}
          </div>
          ${this._renderRouteTable(routeDraft, editable)}
          <div class="form-error" data-route-error role="alert"></div>
        </div>
        <div class="process-detail__section">
          <div class="section-heading">
            <div><h3>工序配置</h3><p>按工序维护允许载具型号、设备型号、工位治具配置以及组件程序绑定。</p></div>
          </div>
          ${this._renderStepSection(code, orderedSteps, activeStep, editable)}
        </div>
      </section>`;
    if (editable) this._bindDetail(process, routeDraft, orderedSteps, activeStep);
    this._syncDetailControls();
  }

  _renderAvailability(code, orderedSteps) {
    if (!orderedSteps.length) {
      return '<div class="resource-availability-note">暂无工艺路线，无法判断组件可用工艺。</div>';
    }
    const drafts = orderedSteps.map((step) => this._stepDraft(code, step));
    const configuredComponentIds = new Set();
    for (const draft of drafts) {
      for (const model of draft.device_models || []) {
        for (const binding of model.program_bindings || []) {
          const componentId = cleanText(binding.component_id);
          if (componentId) configuredComponentIds.add(componentId);
        }
      }
    }
    if (!configuredComponentIds.size) {
      return renderEmpty("当前工艺尚未配置组件程序绑定。", true);
    }
    const components = [...(this.store.data.components || [])]
      .filter((item) => configuredComponentIds.has(String(item.id)))
      .sort((a, b) => cleanText(a.component_code).localeCompare(cleanText(b.component_code)));
    if (!components.length) {
      return renderEmpty("当前工艺没有可匹配的已配置组件。", true);
    }
    const rows = components.map((component) => {
      const componentId = component.id;
      const enabled = toBool(component.enabled, true);
      const stepStates = orderedSteps.map((step, index) => ({
        step,
        bound: stepBindingValid(this.store, drafts[index], componentId),
      }));
      const missing = stepStates.filter((item) => !item.bound).map((item) => item.step);
      const usable = enabled && missing.length === 0;
      const statusText = !enabled
        ? "组件已停用"
        : usable
          ? "全部工序已绑定"
          : `缺少工序 ${missing.join("、")}`;
      const cells = stepStates.map((item) => `<span class="binding-step-chip ${item.bound ? "is-bound" : "is-missing"}" data-step-binding-status="${escapeHtml(item.step)}">${escapeHtml(this._stepLabel(item.step))} ${item.bound ? "✓" : "未绑定"}</span>`).join("");
      return `<tr data-component-binding-status="${escapeHtml(String(componentId))}" data-usable="${usable}">
        <td><strong>${escapeHtml(component.component_code || "")}</strong>${component.component_name ? `<span class="resource-muted"> · ${escapeHtml(component.component_name)}</span>` : ""}</td>
        <td><span class="resource-badge ${usable ? "enabled" : "disabled"}">${escapeHtml(usable ? "可用" : "不可用")}</span></td>
        <td>${escapeHtml(statusText)}</td>
        <td><div class="binding-step-chips">${cells}</div></td>
      </tr>`;
    }).join("");
    return `<div class="resource-binding-availability" data-binding-availability>
      <div class="table-scroll resource-table-scroll">
        <table class="data-table resource-table binding-status-table">
          <thead><tr><th>组件</th><th>工艺可用性</th><th>绑定状态</th><th>各工序绑定</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
  }

  _renderRouteTable(routeDraft, editable) {
    if (!routeDraft.length) return renderEmpty("暂无工艺路线，请点击“新增路线”配置工序。", true);
    const body = routeDraft.map((route, index) => {
      const options = [{ value: "", label: "请选择工序" }, ...this._stepOptions(route.step_no)];
      const stepCell = editable
        ? `<select class="resource-table-select" data-route-index="${index}" data-route-field="step_no" aria-label="工序">${labeledOptionsHtml(options, route.step_no, "请选择工序")}</select>`
        : escapeHtml(this._stepLabel(route.step_no));
      const seqCell = editable
        ? `<input class="resource-table-input resource-table-input--number" type="number" min="1" step="1" data-route-index="${index}" data-route-field="sequence_no" value="${escapeHtml(route.sequence_no ?? "")}" aria-label="顺序号">`
        : escapeHtml(route.sequence_no ?? "");
      const remarkCell = editable
        ? `<input class="resource-table-input" type="text" data-route-index="${index}" data-route-field="remark" value="${escapeHtml(route.remark || "")}" aria-label="工序备注" placeholder="可选">`
        : escapeHtml(route.remark || "—");
      const action = editable
        ? `<td><button class="btn small danger" type="button" data-delete-route="${index}">删除</button></td>`
        : "";
      return `<tr data-route-index="${index}">
        <td>${seqCell}</td>
        <td>${stepCell}</td>
        <td>${remarkCell}</td>
        ${action}
      </tr>`;
    }).join("");
    return `<div class="table-scroll resource-table-scroll">
      <table class="data-table resource-table route-table">
        <thead><tr><th>顺序号</th><th>工序</th><th>工序备注</th>${editable ? "<th>操作</th>" : ""}</tr></thead>
        <tbody>${body}</tbody>
      </table>
    </div>`;
  }

  _componentOptions(selectedId) {
    const options = (this.store.data.components || [])
      .map((item) => ({
        value: String(item.id),
        label: `${cleanText(item.component_code)}${item.component_name ? ` - ${cleanText(item.component_name)}` : ""}${toBool(item.enabled, true) ? "" : "（已停用）"}`,
      }));
    return labeledOptionsHtml(options, selectedId, "请选择组件");
  }

  _programOptions(selectedCode) {
    const options = (this.store.data.programs || [])
      .filter((item) => toBool(item.enabled, true) || cleanText(item.program_code) === cleanText(selectedCode))
      .map((item) => ({
        value: cleanText(item.program_code),
        label: `${cleanText(item.program_code)}${item.program_name ? ` - ${cleanText(item.program_name)}` : ""}`,
      }));
    return labeledOptionsHtml(options, selectedCode, "请选择程序");
  }

  _versionOptions(programCode, selectedVersion = "") {
    const code = cleanText(programCode);
    if (!code) return '<option value="">请先选择程序</option>';
    const versionRows = (this.store.data.program_versions || [])
      .filter((item) => cleanText(item.program_code) === code)
      .filter((item) => toBool(item.enabled, true) || cleanText(item.program_version) === cleanText(selectedVersion));
    const versions = [...new Set(versionRows.map((item) => cleanText(item.program_version)).filter(Boolean))]
      .sort(compareVersionsDesc);
    return labeledOptionsHtml(versions.map((version) => ({ value: version, label: version })), selectedVersion, "请选择程序版本");
  }

  _planOptions(programCode, programVersion, selectedPlanId = "") {
    const code = cleanText(programCode);
    const version = cleanText(programVersion);
    if (!code || !version) return '<option value="">请先选择程序与版本</option>';
    const options = (this.store.data.program_plans || [])
      .filter((item) => cleanText(item.program_code) === code && cleanText(item.program_version) === version)
      .map((item) => ({ value: String(item.id), label: cleanText(item.program_plan_name) }));
    return labeledOptionsHtml(options, selectedPlanId, "请选择程序计划");
  }

  _renderStationFixtureRow(modelIndex, fixtureIndex, fixture, deviceModel, stationCounts, fixtureOptions) {
    const limit = deviceModel ? (stationCounts.get(deviceModel) || 0) : 0;
    const displayNo = Number.isInteger(Number(fixture.station_no)) && fixture.station_no !== ""
      ? Number(fixture.station_no) + 1
      : "";
    return `<div class="station-fixture-row" data-station-row="${fixtureIndex}">
      <label class="field-label"><span>工位号${limit ? `（最大 ${limit}）` : ""}</span><input type="number" min="1"${limit ? ` max="${limit}"` : ""} step="1" data-station-model="${modelIndex}" data-station-index="${fixtureIndex}" data-station-field="station_no" value="${escapeHtml(displayNo)}"></label>
      <label class="field-label"><span>治具型号</span><select data-station-model="${modelIndex}" data-station-index="${fixtureIndex}" data-station-field="fixture_model"><option value="">不使用治具</option>${fixtureOptions.map((value) => `<option value="${escapeHtml(value)}" ${String(value) === String(fixture.fixture_model || "") ? "selected" : ""}>${escapeHtml(value)}</option>`).join("")}</select></label>
      <button class="btn small danger" type="button" data-delete-station-fixture="${modelIndex}:${fixtureIndex}">删除</button>
    </div>`;
  }

  _renderProgramBindingRow(modelIndex, bindingIndex, binding) {
    const programCode = cleanText(binding.program_code);
    const programVersion = cleanText(binding.program_version);
    const planId = binding.program_plan_id ?? "";
    return `<div class="program-binding-row" data-program-binding-row="${bindingIndex}">
      <label class="field-label"><span>组件</span><select data-binding-model="${modelIndex}" data-binding-index="${bindingIndex}" data-binding-field="component_id">${this._componentOptions(binding.component_id)}</select></label>
      <label class="field-label"><span>程序</span><select data-binding-model="${modelIndex}" data-binding-index="${bindingIndex}" data-binding-field="program_code">${this._programOptions(programCode)}</select></label>
      <label class="field-label"><span>程序版本</span><select data-binding-model="${modelIndex}" data-binding-index="${bindingIndex}" data-binding-field="program_version">${this._versionOptions(programCode, programVersion)}</select></label>
      <label class="field-label"><span>程序计划</span><select data-binding-model="${modelIndex}" data-binding-index="${bindingIndex}" data-binding-field="program_plan_id">${this._planOptions(programCode, programVersion, planId)}</select></label>
      <button class="btn small danger" type="button" data-delete-program-binding="${modelIndex}:${bindingIndex}">删除</button>
    </div>`;
  }

  _renderTraySetting(draft, editable = false) {
    const selected = uniqueSorted(draft.tray_models || []);
    const summary = selected.length
      ? selected.map((model) => `<span class="tray-model-chip">${escapeHtml(model)}</span>`).join("")
      : '<span class="resource-muted">不使用载具</span>';
    return `<div class="step-tray-setting" data-step-tray-setting>
      <div class="step-tray-setting__summary">
        <span class="step-tray-setting__title">允许载具型号</span>
        <div class="tray-model-chips" data-tray-summary>${summary}</div>
      </div>
      ${editable ? '<button class="btn small" type="button" data-select-tray-models>选择载具型号</button>' : ""}
    </div>`;
  }

  _openTrayModelModal(code, stepNo, draft) {
    const options = uniqueSorted([
      ...(this.store.data.trays || []).map((item) => item.tray_model),
      ...(draft.tray_models || []),
    ]);
    const selected = new Set((draft.tray_models || []).map(cleanText).filter(Boolean));
    const modal = openModal({
      title: `允许载具型号 · ${this._stepLabel(stepNo)}`,
      className: "unit-manager-modal tray-model-modal",
    });
    if (!options.length) {
      modal.body.innerHTML = `
        <div class="empty-state compact">暂无可选载具型号，请先在载具页维护载具型号。</div>
        <div class="modal__actions"><button class="btn" type="button" data-tray-modal-cancel>关闭</button></div>`;
      modal.body.querySelector("[data-tray-modal-cancel]")?.addEventListener("click", () => modal.close());
      return;
    }
    modal.body.innerHTML = `
      <div class="tray-model-manager">
        <div class="tray-model-manager__hint">勾选当前工序允许使用的载具型号；全部不选表示该工序不使用载具。</div>
        <div class="tray-model-options">
          ${options.map((model) => `
            <label class="check-chip tray-model-option">
              <input type="checkbox" value="${escapeHtml(model)}" ${selected.has(model) ? "checked" : ""}>
              <span>${escapeHtml(model)}</span>
            </label>`).join("")}
        </div>
        <div class="modal__actions">
          <button class="btn" type="button" data-tray-modal-cancel>取消</button>
          <button class="btn primary" type="button" data-tray-modal-confirm>确定</button>
        </div>
      </div>`;
    modal.body.querySelector("[data-tray-modal-cancel]")?.addEventListener("click", () => modal.close());
    modal.body.querySelector("[data-tray-modal-confirm]")?.addEventListener("click", () => {
      const next = uniqueSorted(
        [...modal.body.querySelectorAll(".tray-model-option input[type=checkbox]:checked")]
          .map((input) => input.value),
      );
      const previous = uniqueSorted(draft.tray_models || []);
      draft.tray_models = next;
      if (JSON.stringify(next) !== JSON.stringify(previous)) {
        this._setStepDirty(code, stepNo, true);
      }
      modal.close();
      this._renderDetail();
    });
  }

  _renderStepSection(code, orderedSteps, activeStep, editable) {
    if (!orderedSteps.length) return renderEmpty("请先配置工艺路线", true);
    const tabs = orderedSteps.map((step) => `
      <button class="resource-step-tab ${step === activeStep ? "active" : ""}" type="button" data-resource-step="${escapeHtml(step)}">${escapeHtml(this._stepLabel(step))}</button>`).join("");
    const draft = this._stepDraft(code, activeStep);
    const stationCounts = stationCountsByModel(this.store.data.devices);
    const deviceModels = uniqueSorted([
      ...(this.store.data.devices || []).map((item) => item.device_model),
      ...(draft.device_models || []).map((item) => item.device_model),
    ]);
    const fixtureModels = uniqueSorted([
      ...(this.store.data.fixtures || []).map((item) => item.fixture_model),
      ...(draft.device_models || []).flatMap((item) => (item.station_fixtures || []).map((fixture) => fixture.fixture_model)),
    ]);
    const dirty = this._isStepDirty(code, activeStep);
    const deviceCards = (draft.device_models || []).map((model, index) => this._renderDeviceModelCard(model, index, stationCounts, deviceModels, fixtureModels)).join("");
    const deviceEditor = draft.device_models?.length
      ? `<div class="device-model-list">${deviceCards}</div>`
      : renderEmpty("当前工序尚未配置设备型号，请点击“新增设备型号”。", true);
    const traySetting = this._renderTraySetting(draft, editable);
    const formHtml = editable
      ? `${traySetting}
        <div class="device-model-editor">
          <div class="station-fixture-editor__head">
            <div><strong>设备型号配置</strong><span>设备型号下可分别维护工位治具配置和组件程序绑定；同一设备型号下同一组件只能绑定一个程序计划。</span></div>
            <button class="btn small" type="button" data-add-device-model>新增设备型号</button>
          </div>
          ${deviceEditor}
        </div>
        <div class="resource-actions">
          <button class="btn small" type="button" data-clear-step-config>清空当前工序</button>
          <button class="btn small" type="button" data-reset-step-config ${dirty ? "" : "hidden"}>取消当前工序修改</button>
          <button class="btn primary small" type="button" data-save-step-config disabled>保存当前工序配置</button>
        </div>
        <div class="form-error" data-step-error role="alert"></div>`
      : this._renderReadonlyStepConfig(draft);
    return `<div class="resource-step-tabs" role="tablist" aria-label="工序配置步骤">${tabs}</div>
      <div data-step-config>${formHtml}</div>`;
  }

  _renderDeviceModelCard(model, modelIndex, stationCounts, deviceModels, fixtureModels) {
    const deviceModel = cleanText(model.device_model);
    const limit = deviceModel ? (stationCounts.get(deviceModel) || 0) : 0;
    const deviceOptions = deviceModels.map((value) => ({ value, label: value }));
    const stations = (model.station_fixtures || []).map((fixture, fixtureIndex) =>
      this._renderStationFixtureRow(modelIndex, fixtureIndex, fixture, deviceModel, stationCounts, fixtureModels),
    ).join("");
    const bindings = (model.program_bindings || []).map((binding, bindingIndex) =>
      this._renderProgramBindingRow(modelIndex, bindingIndex, binding),
    ).join("");
    return `<div class="device-model-card" data-device-model-card="${modelIndex}">
      <div class="device-model-card__head">
        <label class="field-label"><span>设备型号</span><select data-device-model-index="${modelIndex}" data-device-model-field="device_model">${labeledOptionsHtml(deviceOptions, deviceModel, "请选择设备型号")}</select></label>
        <span class="resource-muted">${limit ? `最大工位数 ${limit}` : "请选择设备主数据中的设备型号"}</span>
        <button class="btn small danger" type="button" data-delete-device-model="${modelIndex}">删除设备型号</button>
      </div>
      <div class="device-model-card__sections">
        <div class="device-model-card__section">
          <div class="device-model-card__section-head">
            <div><strong>工位治具配置</strong><span>同一设备型号下每个工位最多配置一种治具；空值表示不使用治具。</span></div>
            <button class="btn small" type="button" data-add-station-fixture="${modelIndex}">新增工位</button>
          </div>
          ${stations || '<div class="empty-state compact">尚未配置工位治具。</div>'}
        </div>
        <div class="device-model-card__section">
          <div class="device-model-card__section-head">
            <div><strong>组件程序绑定</strong><span>先选组件、程序和版本，再选择该版本下的有效程序计划。</span></div>
            <button class="btn small" type="button" data-add-program-binding="${modelIndex}">新增绑定</button>
          </div>
          ${bindings || '<div class="empty-state compact">尚未绑定组件程序。</div>'}
        </div>
      </div>
    </div>`;
  }

  _renderReadonlyStepConfig(draft) {
    const cards = (draft.device_models || []).map((model) => {
      const stations = (model.station_fixtures || [])
        .map((fixture) => `工位 ${Number(fixture.station_no) + 1} → ${fixture.fixture_model || "不使用治具"}`)
        .join("；") || "暂无工位治具";
      const bindings = (model.program_bindings || [])
        .map((binding) => `${binding.component_code || binding.component_id} → ${binding.program_code || "?"} / ${binding.program_version || "?"} / ${binding.program_plan_name || binding.program_plan_id || "?"}`)
        .join("；") || "暂无组件程序绑定";
      return `<div class="resource-info-item resource-info-item--wide" data-device-model-card>
        <span>设备型号 ${escapeHtml(model.device_model || "—")}</span>
        <strong>工位治具：${escapeHtml(stations)}</strong>
        <strong>组件程序：${escapeHtml(bindings)}</strong>
      </div>`;
    }).join("");
    return `${this._renderTraySetting(draft, false)}
    <div class="resource-info-grid">
      ${cards || renderEmpty("当前工序尚未配置设备型号。", true)}
    </div>`;
  }

  _bindDetail(process, routeDraft, orderedSteps, activeStep) {
    const code = process.process_code;
    this.container.querySelectorAll("[data-resource-step]").forEach((button) => {
      button.addEventListener("click", () => {
        this.activeStepByProcess.set(code, button.dataset.resourceStep);
        this._renderDetail();
      });
    });
    this.container.querySelector("[data-add-route]")?.addEventListener("click", () => {
      const maxSeq = routeDraft.reduce((max, route) => Math.max(max, Number(route.sequence_no) || 0), 0);
      const used = new Set(routeDraft.map((route) => cleanText(route.step_no)));
      const nextStep = (this.store.data.steps || []).find((step) => toBool(step.enabled, true) && !used.has(String(step.step_no)));
      if (!nextStep) this.app.notify("当前没有可新增的已启用工序，请先启用工序或删除已有路线", "info");
      routeDraft.push({ id: null, sequence_no: maxSeq + 1, step_no: nextStep ? String(nextStep.step_no) : "", remark: "" });
      this.routeDirty.add(code);
      this._renderDetail();
    });
    this.container.querySelector("[data-reset-routes]")?.addEventListener("click", () => {
      this.routeDrafts.set(code, this._currentRoutes(code));
      this.routeDirty.delete(code);
      this._renderDetail();
    });
    this.container.querySelector("[data-save-routes]")?.addEventListener("click", () => this._saveRoutes(process, routeDraft));
    this.container.querySelectorAll("[data-route-index][data-route-field]").forEach((input) => {
      const eventName = input.tagName === "SELECT" ? "change" : "input";
      input.addEventListener(eventName, () => {
        const index = Number(input.dataset.routeIndex);
        const field = input.dataset.routeField;
        if (!routeDraft[index]) return;
        routeDraft[index][field] = input.value;
        this.routeDirty.add(code);
        input.closest("tr")?.classList.add("is-dirty");
        if (field === "step_no") this._renderDetail();
        else this._syncDetailControls();
      });
    });
    this.container.querySelectorAll("[data-delete-route]").forEach((button) => {
      button.addEventListener("click", () => {
        const index = Number(button.dataset.deleteRoute);
        routeDraft.splice(index, 1);
        this.routeDirty.add(code);
        this._renderDetail();
      });
    });

    if (!activeStep) return;
    const draft = this._stepDraft(code, activeStep);
    const markDirty = (rerender = false) => {
      this._setStepDirty(code, activeStep, true);
      if (rerender) this._renderDetail();
      else this._syncDetailControls();
    };
    this.container.querySelector("[data-select-tray-models]")?.addEventListener("click", () => {
      this._openTrayModelModal(code, activeStep, draft);
    });
    this.container.querySelector("[data-add-device-model]")?.addEventListener("click", () => {
      const used = new Set((draft.device_models || []).map((item) => cleanText(item.device_model)));
      const candidates = uniqueSorted((this.store.data.devices || []).map((item) => item.device_model));
      const nextModel = candidates.find((model) => !used.has(model)) || "";
      if (!candidates.length) {
        this.app.notify("请先在设备页维护设备型号和工位数", "info");
        return;
      }
      draft.device_models = draft.device_models || [];
      draft.device_models.push({ ...blankDeviceModel(), device_model: nextModel });
      markDirty(true);
    });
    this.container.querySelectorAll("[data-device-model-field]").forEach((input) => {
      input.addEventListener("change", () => {
        const modelIndex = Number(input.dataset.deviceModelIndex);
        const model = draft.device_models?.[modelIndex];
        if (!model) return;
        model.device_model = input.value;
        const limit = stationCountsByModel(this.store.data.devices).get(model.device_model) || 0;
        if (limit) {
          for (const fixture of model.station_fixtures || []) {
            if (!Number.isInteger(Number(fixture.station_no)) || Number(fixture.station_no) < 0) fixture.station_no = 0;
            if (Number(fixture.station_no) >= limit) fixture.station_no = limit - 1;
          }
        }
        markDirty(true);
      });
    });
    this.container.querySelectorAll("[data-delete-device-model]").forEach((button) => {
      button.addEventListener("click", () => {
        const modelIndex = Number(button.dataset.deleteDeviceModel);
        draft.device_models?.splice(modelIndex, 1);
        markDirty(true);
      });
    });
    this._bindStationFixtureControls(draft, markDirty);
    this._bindProgramBindingControls(draft, markDirty);
    this.container.querySelector("[data-clear-step-config]")?.addEventListener("click", () => {
      this.stepDrafts.get(code).set(activeStep, blankStepDraft(code, activeStep, draft.route_step_id));
      this._setStepDirty(code, activeStep, true);
      this._renderDetail();
    });
    this.container.querySelector("[data-reset-step-config]")?.addEventListener("click", () => {
      this.stepDrafts.get(code).set(activeStep, buildStepDraft(this.store, code, activeStep));
      this._setStepDirty(code, activeStep, false);
      this._renderDetail();
    });
    this.container.querySelector("[data-save-step-config]")?.addEventListener("click", () => this._saveStepConfig(process, orderedSteps, activeStep));
  }

  _bindStationFixtureControls(draft, markDirty) {
    const stationCounts = stationCountsByModel(this.store.data.devices);
    this.container.querySelectorAll("[data-add-station-fixture]").forEach((button) => {
      button.addEventListener("click", () => {
        const modelIndex = Number(button.dataset.addStationFixture);
        const model = draft.device_models?.[modelIndex];
        if (!model) return;
        const limit = stationCounts.get(cleanText(model.device_model)) || 0;
        if (!limit) {
          this.app.notify("请先为设备型号配置设备主数据与工位数", "info");
          return;
        }
        model.station_fixtures = model.station_fixtures || [];
        const used = new Set(model.station_fixtures.map((item) => Number(item.station_no)));
        const next = Array.from({ length: limit }, (_, index) => index).find((index) => !used.has(index));
        if (next === undefined) {
          this.app.notify(`设备型号 ${model.device_model} 的工位已全部配置`, "info");
          return;
        }
        model.station_fixtures.push({ id: null, station_no: next, fixture_model: "" });
        markDirty(true);
      });
    });
    this.container.querySelectorAll("[data-station-field]").forEach((input) => {
      const eventName = input.tagName === "SELECT" ? "change" : "input";
      input.addEventListener(eventName, () => {
        const modelIndex = Number(input.dataset.stationModel);
        const fixtureIndex = Number(input.dataset.stationIndex);
        const field = input.dataset.stationField;
        const model = draft.device_models?.[modelIndex];
        const fixture = model?.station_fixtures?.[fixtureIndex];
        if (!fixture) return;
        if (field === "station_no") {
          const limit = stationCounts.get(cleanText(model.device_model)) || 0;
          let displayNo = Number(input.value);
          if (input.value !== "" && Number.isFinite(displayNo)) {
            if (displayNo < 1) displayNo = 1;
            if (limit && displayNo > limit) displayNo = limit;
            fixture.station_no = displayNo - 1;
            input.value = String(displayNo);
          } else {
            fixture.station_no = "";
          }
        } else {
          fixture.fixture_model = input.value;
        }
        markDirty(false);
      });
    });
    this.container.querySelectorAll("[data-delete-station-fixture]").forEach((button) => {
      button.addEventListener("click", () => {
        const [modelIndex, fixtureIndex] = String(button.dataset.deleteStationFixture).split(":").map(Number);
        draft.device_models?.[modelIndex]?.station_fixtures?.splice(fixtureIndex, 1);
        markDirty(true);
      });
    });
  }

  _bindProgramBindingControls(draft, markDirty) {
    this.container.querySelectorAll("[data-add-program-binding]").forEach((button) => {
      button.addEventListener("click", () => {
        const modelIndex = Number(button.dataset.addProgramBinding);
        const model = draft.device_models?.[modelIndex];
        if (!model) return;
        model.program_bindings = model.program_bindings || [];
        model.program_bindings.push({
          id: null,
          component_id: "",
          component_code: "",
          component_name: "",
          program_code: "",
          program_version: "",
          program_plan_id: "",
          program_plan_name: "",
        });
        markDirty(true);
      });
    });
    this.container.querySelectorAll("[data-binding-field]").forEach((input) => {
      const eventName = input.tagName === "SELECT" ? "change" : "input";
      input.addEventListener(eventName, () => {
        const modelIndex = Number(input.dataset.bindingModel);
        const bindingIndex = Number(input.dataset.bindingIndex);
        const field = input.dataset.bindingField;
        const binding = draft.device_models?.[modelIndex]?.program_bindings?.[bindingIndex];
        if (!binding) return;
        if (field === "component_id") {
          binding.component_id = input.value ? Number(input.value) : "";
          const component = (this.store.data.components || []).find((item) => String(item.id) === String(input.value));
          binding.component_code = cleanText(component?.component_code);
          binding.component_name = cleanText(component?.component_name);
          markDirty(true);
          return;
        }
        if (field === "program_code") {
          binding.program_code = cleanText(input.value);
          binding.program_version = "";
          binding.program_plan_id = "";
          binding.program_plan_name = "";
          markDirty(true);
          return;
        }
        if (field === "program_version") {
          binding.program_version = cleanText(input.value);
          binding.program_plan_id = "";
          binding.program_plan_name = "";
          markDirty(true);
          return;
        }
        if (field === "program_plan_id") {
          binding.program_plan_id = input.value ? Number(input.value) : "";
          const plan = findPlan(this.store, input.value);
          binding.program_plan_name = cleanText(plan?.program_plan_name);
          if (plan) {
            binding.program_code = cleanText(plan.program_code);
            binding.program_version = cleanText(plan.program_version);
          }
          markDirty(true);
        }
      });
    });
    this.container.querySelectorAll("[data-delete-program-binding]").forEach((button) => {
      button.addEventListener("click", () => {
        const [modelIndex, bindingIndex] = String(button.dataset.deleteProgramBinding).split(":").map(Number);
        draft.device_models?.[modelIndex]?.program_bindings?.splice(bindingIndex, 1);
        markDirty(true);
      });
    });
  }

  _syncDetailControls() {
    const code = this.selectedCode;
    if (!code) return;
    const warning = this.container.querySelector("[data-detail-warning]");
    if (warning) warning.hidden = !this.dirtyProcesses;
    const routeDirty = this.routeDirty.has(code);
    const saveRoutes = this.container.querySelector("[data-save-routes]");
    if (saveRoutes) saveRoutes.disabled = this.dirtyProcesses || !routeDirty;
    const resetRoutes = this.container.querySelector("[data-reset-routes]");
    if (resetRoutes) resetRoutes.hidden = !routeDirty;
    const activeStep = this.activeStepByProcess.get(code);
    const stepDirty = this._isStepDirty(code, activeStep);
    const saveStep = this.container.querySelector("[data-save-step-config]");
    if (saveStep) saveStep.disabled = this.dirtyProcesses || routeDirty || !stepDirty;
    const resetStep = this.container.querySelector("[data-reset-step-config]");
    if (resetStep) resetStep.hidden = !stepDirty;
  }

  async _saveRoutes(process, routeDraft) {
    const code = process.process_code;
    const errorEl = this.container.querySelector("[data-route-error]");
    if (errorEl) errorEl.textContent = "";
    if (this.dirtyProcesses) {
      this.app.notify("请先保存或取消工艺列表修改", "info");
      return;
    }
    const validated = validateRoutes(routeDraft);
    if (validated.error) {
      if (errorEl) errorEl.textContent = validated.error;
      this.app.notify(validated.error, "error");
      return;
    }
    const otherRoutes = (this.store.data.process_routes || [])
      .filter((route) => route.process_code !== code)
      .map((route) => ({
        id: route.id,
        process_code: route.process_code,
        sequence_no: Number(route.sequence_no),
        step_no: String(route.step_no),
        remark: route.remark || "",
      }));
    const selectedRoutes = validated.rows.map((route) => ({ ...route, process_code: code }));
    try {
      await this.store.post("process_routes", [...otherRoutes, ...selectedRoutes]);
      this.routeDrafts.set(code, validated.rows);
      this.routeDirty.delete(code);
      await this.app.reload();
      this.app.notify("工艺路线已保存", "success");
    } catch (error) {
      this.app.notify(`保存工艺路线失败：${error.message || error}`, "error");
      await this.app.reload();
    }
  }

  async _saveStepConfig(process, orderedSteps, activeStep) {
    const code = process.process_code;
    const errorEl = this.container.querySelector("[data-step-error]");
    if (errorEl) errorEl.textContent = "";
    if (this.dirtyProcesses) {
      this.app.notify("请先保存或取消工艺列表修改", "info");
      return;
    }
    if (this.routeDirty.has(code)) {
      this.app.notify("请先保存工艺路线修改，再保存工序配置", "info");
      return;
    }
    const stationCounts = stationCountsByModel(this.store.data.devices);
    const payloads = [];
    for (const stepNo of orderedSteps) {
      const draft = this._stepDraft(code, stepNo);
      const validated = validateStepDraft(this.store, draft, stationCounts);
      if (validated.error) {
        const message = validated.error.startsWith("工序 ") ? validated.error : `工序 ${stepNo}：${validated.error}`;
        if (errorEl) errorEl.textContent = message;
        this.app.notify(message, "error");
        return;
      }
      payloads.push(validated.payload);
    }
    const saveButton = this.container.querySelector("[data-save-step-config]");
    if (saveButton) saveButton.disabled = true;
    try {
      await this.store.post("process_step_configuration", payloads);
      this._setStepDirty(code, activeStep, false);
      await this.app.reload();
      this.app.notify("工序配置已保存", "success");
    } catch (error) {
      const message = `保存失败：${error.message || error}`;
      if (errorEl) errorEl.textContent = message;
      this.app.notify(`保存工序配置失败：${error.message || error}`, "error");
    } finally {
      if (saveButton) saveButton.disabled = false;
    }
  }

  _matches(row) {
    const query = this.filter.trim().toLowerCase();
    if (!query) return true;
    const status = toBool(row.enabled, true) ? "启用" : "停用";
    return ["process_code", "process_name", "remark", status].some((field) =>
      String(row[field] ?? "").toLowerCase().includes(query),
    );
  }

  _applyFilter() {
    const rows = [...this.container.querySelectorAll("tr[data-process-index]")];
    rows.forEach((tr) => {
      const index = Number(tr.dataset.processIndex);
      tr.hidden = !this._matches(this.processDrafts[index] || {});
    });
    const visible = rows.filter((tr) => !tr.hidden).length;
    const empty = this.container.querySelector("[data-process-filter-empty]");
    if (empty) empty.hidden = !(rows.length > 0 && visible === 0 && this.filter.trim());
  }

  _visibleCount() {
    const rows = [...this.container.querySelectorAll("tr[data-process-index]")];
    if (!rows.length) return 0;
    return rows.filter((tr) => !tr.hidden).length;
  }

  _syncButtons() {
    const save = this.container.querySelector("[data-process-save]");
    const reset = this.container.querySelector("[data-process-reset]");
    if (save) save.disabled = !this.dirtyProcesses;
    if (reset) reset.hidden = !this.dirtyProcesses;
    const meta = this.container.querySelector("[data-process-list-meta]");
    if (meta) {
      const total = this.processDrafts?.length || 0;
      const visible = this._visibleCount();
      let text = total === 0 ? "暂无工艺" : this.filter.trim() ? `显示 ${visible} / ${total} 条` : `共 ${total} 条`;
      if (this.dirtyProcesses) text += " · 有未保存修改";
      meta.textContent = text;
    }
    this._syncDetailControls();
  }
}
