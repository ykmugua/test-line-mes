/** 工艺视图：新增/列表/工艺路线/工序资源。 */
import {
  cleanText,
  cloneRows,
  compareVersionsDesc,
  escapeHtml,
  normalizeResourceRow,
  readMultiSelect,
  renderEmpty,
  renderMultiSelectHtml,
  renderStatusToggle,
  toBool,
  toggleStatusButton,
  toNonNegativeInt,
  toPositiveInt,
  uniqueSorted,
} from "./shared.js";

function normalizeProcessRow(row) {
  const code = cleanText(row?.process_code);
  return {
    process_code: code,
    process_name: cleanText(row?.process_name) || code,
    component_no: cleanText(row?.component_no),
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
    const component = cleanText(row.component_no);
    const remark = cleanText(row.remark);
    if (!code && !name && !component && !remark) continue;
    if (!code) return { rows: null, error: "工艺号不能为空" };
    if (seen.has(code)) return { rows: null, error: "工艺号不能重复" };
    seen.add(code);
    result.push({
      process_code: code,
      process_name: name || code,
      component_no: component,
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
    if (!stepNo && !rawSeq) continue;
    const sequenceNo = toPositiveInt(rawSeq);
    if (sequenceNo === null) return { rows: null, error: "顺序号必须是大于 0 的整数" };
    if (!stepNo) return { rows: null, error: "请选择工序" };
    if (seenSteps.has(stepNo)) return { rows: null, error: "同一工艺中工序不能重复" };
    if (seenSeq.has(sequenceNo)) return { rows: null, error: "同一工艺中顺序号不能重复" };
    seenSteps.add(stepNo);
    seenSeq.add(sequenceNo);
    result.push({ sequence_no: sequenceNo, step_no: stepNo });
  }
  return { rows: result, error: null };
}

function validateStationFixtures(rows, stationCounts = new Map()) {
  const result = [];
  const seen = new Set();
  for (const row of rows || []) {
    const deviceModel = cleanText(row?.device_model);
    const fixtureModel = cleanText(row?.fixture_model);
    const rawStation = cleanText(row?.station_no);
    if (!deviceModel && !fixtureModel && rawStation === "") continue;
    if (!deviceModel) return { rows: null, error: "工位配置必须选择设备型号" };
    const stationNo = toNonNegativeInt(rawStation);
    if (stationNo === null) return { rows: null, error: "工位号必须是大于等于 1 的整数" };
    const limit = stationCounts.get(deviceModel);
    if (limit && stationNo >= limit) {
      return { rows: null, error: `设备型号 ${deviceModel} 工位 ${stationNo + 1} 超出最大工位数 ${limit}` };
    }
    const key = `${deviceModel}::${stationNo}`;
    if (seen.has(key)) return { rows: null, error: `设备型号 ${deviceModel} 工位 ${stationNo + 1} 重复` };
    seen.add(key);
    result.push({ device_model: deviceModel, station_no: stationNo, fixture_model: fixtureModel });
  }
  return { rows: result, error: null };
}

function withSelected(options, selected) {
  return uniqueSorted([...(options || []), ...(selected ? [selected] : [])]);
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

function nextStationFixture(devices, rows) {
  const counts = stationCountsByModel(devices);
  const models = uniqueSorted([...counts.keys()]);
  if (!models.length) return null;
  const current = Array.isArray(rows) ? rows : [];
  const preferred = cleanText(current[current.length - 1]?.device_model) || models[0];
  const modelOrder = [preferred, ...models.filter((model) => model !== preferred)];
  for (const model of modelOrder) {
    const used = new Set(
      current
        .filter((row) => cleanText(row?.device_model) === model)
        .map((row) => Number(row?.station_no))
        .filter((station) => Number.isInteger(station) && station >= 0),
    );
    const limit = counts.get(model) || 1;
    for (let station = 0; station < limit; station += 1) {
      if (!used.has(station)) {
        return { device_model: model, station_no: station, fixture_model: "" };
      }
    }
  }
  return null;
}

function blankResource(processCode, stepNo) {
  return {
    process_code: processCode,
    step_no: stepNo,
    program_code: "",
    program_version: "",
    program_plan_name: "",
    station_fixtures: [],
    tray_models: [],
    remark: "",
  };
}

function optionHtml(options, selected, emptyLabel = "请选择") {
  const values = withSelected(options, selected);
  return `<option value="">${escapeHtml(emptyLabel)}</option>${values.map((value) => `<option value="${escapeHtml(value)}" ${String(value) === String(selected || "") ? "selected" : ""}>${escapeHtml(value)}</option>`).join("")}`;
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
    this.resourceDrafts = new Map();
    this.resourceDirtySteps = new Map();
    this.activeStepByProcess = new Map();
  }

  reset() {
    this.processDrafts = cloneRows(this.store.data.processes);
    this.dirtyProcesses = false;
    this.routeDrafts.clear();
    this.routeDirty.clear();
    this.resourceDrafts.clear();
    this.resourceDirtySteps.clear();
    this.activeStepByProcess.clear();
    const codes = new Set(this.store.data.processes.map((item) => item.process_code));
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
    const componentCodes = uniqueSorted(this.store.data.components.map((item) => item.component_code));
    const templateOptions = (this.store.data.processes || []).map(
      (item) => `<option value="${escapeHtml(item.process_code)}">${escapeHtml(item.process_code)} - ${escapeHtml(item.process_name || "")}</option>`,
    ).join("");
    return `
      <section class="surface resource-card" data-process-create-card>
        <div class="resource-card__header">
          <div>
            <h2>新增工艺</h2>
            <p>工艺号唯一；可从现有工艺复制工艺路线与工序资源。</p>
          </div>
        </div>
        <form class="resource-create-form resource-process-form" data-process-create-form novalidate>
          <label class="field-label resource-process-form__template">从原有模板中新建<select data-process-template><option value="">空白新增</option>${templateOptions}</select></label>
          <label class="field-label">工艺号<input type="text" data-process-create-field="process_code" placeholder="例如 PROC-003" autocomplete="off"></label>
          <label class="field-label">工艺名称<input type="text" data-process-create-field="process_name" placeholder="例如 电源板工艺B" autocomplete="off"></label>
          <label class="field-label">绑定组件<select data-process-create-field="component_no">${optionHtml(componentCodes, "", "未绑定")}</select></label>
          <label class="field-label resource-process-form__remark">备注<input type="text" data-process-create-field="remark" placeholder="可选" autocomplete="off"></label>
          <button class="btn primary resource-process-form__submit" type="submit" data-process-create-submit>新增工艺</button>
        </form>
        <div class="resource-muted" data-process-template-hint></div>
        <div class="form-error" data-process-create-error role="alert"></div>
      </section>`;
  }

  _renderList(editable) {
    const componentCodes = uniqueSorted(this.store.data.components.map((item) => item.component_code));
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
      const componentCell = editable
        ? `<select class="resource-table-select" data-process-index="${index}" data-process-field="component_no" aria-label="绑定组件">${optionHtml(componentCodes, draft.component_no || "", "未绑定")}</select>`
        : escapeHtml(draft.component_no || "—");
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
        <td>${componentCell}</td>
        <td>${remarkCell}</td>
        ${actionCell}
      </tr>`;
    }).join("");
    const table = rows.length
      ? `<div class="table-scroll resource-table-scroll">
          <table class="data-table resource-table process-table data-table--selectable">
            <thead><tr><th>工艺号</th><th>工艺名称</th><th>状态</th><th>绑定组件</th><th>备注</th>${editable ? "<th>操作</th>" : ""}</tr></thead>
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
        hint.textContent = template ? `将复制模板工艺 ${template.process_code} 的路线与工序资源。` : "";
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
      component_no: values.component_no,
      enabled: true,
      remark: values.remark,
    });
    const submit = this.container.querySelector("[data-process-create-submit]");
    if (submit) submit.disabled = true;
    try {
      const processes = [...this.store.data.processes.map(normalizeProcessRow), newProcess];
      await this.store.post("processes", processes);
      if (templateCode) {
        const templateRoutes = this.store.data.process_routes.filter((route) => route.process_code === templateCode);
        if (templateRoutes.length) {
          const otherRoutes = this.store.data.process_routes
            .filter((route) => route.process_code !== templateCode)
            .map((route) => ({ process_code: route.process_code, sequence_no: Number(route.sequence_no), step_no: String(route.step_no) }));
          const copiedRoutes = templateRoutes.map((route) => ({
            process_code: code,
            sequence_no: Number(route.sequence_no),
            step_no: String(route.step_no),
          }));
          await this.store.post("process_routes", [...otherRoutes, ...copiedRoutes]);
        }
        const templateResources = this.store.data.process_step_resources
          .filter((row) => row.process_code === templateCode)
          .map((row) => ({ ...normalizeResourceRow(row), process_code: code }));
        if (templateResources.length) {
          const otherResources = this._otherResourceRows(null);
          await this.store.post("process_step_resources", [...otherResources, ...templateResources]);
        }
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
    const selectedIndex = this.store.data.processes.findIndex((item) => item.process_code === this.selectedCode);
    const newSelectedCode = selectedIndex >= 0 ? cleanText(this.processDrafts?.[selectedIndex]?.process_code) : this.selectedCode;
    try {
      await this.store.post("processes", validated.rows);
      if (newSelectedCode) this.selectedCode = newSelectedCode;
      await this.app.reload();
      this.app.notify("工艺已保存", "success");
    } catch (error) {
      const message = error.message || String(error);
      if (errorEl) errorEl.textContent = `保存失败：${message}`;
      this.app.notify(`保存工艺失败：${message}`, "error");
    }
  }

  async _deleteProcess(index) {
    if (this.dirtyProcesses) {
      this.app.notify("请先保存或取消当前修改，再删除", "info");
      return;
    }
    const target = this.store.data.processes[index];
    if (!target) return;
    const confirmed = await this.app.confirm({
      title: "确认删除工艺",
      message: `确定删除工艺 ${target.process_code} - ${target.process_name || ""} 吗？\n删除后其工序路线与工序资源会一并删除，绑定的组件将不再有工艺配置。`,
      confirmLabel: "确认删除",
      danger: true,
    });
    if (!confirmed) return;
    const code = target.process_code;
    try {
      const remainingProcesses = this.store.data.processes
        .filter((item) => item.process_code !== code)
        .map(normalizeProcessRow);
      const remainingRoutes = this.store.data.process_routes
        .filter((item) => item.process_code !== code)
        .map((item) => ({ process_code: item.process_code, sequence_no: Number(item.sequence_no), step_no: String(item.step_no) }));
      const remainingResources = this._otherResourceRows(code);
      await this.store.post("processes", remainingProcesses);
      await this.store.post("process_routes", remainingRoutes);
      await this.store.post("process_step_resources", remainingResources);
      if (this.selectedCode === code) this.selectedCode = "";
      await this.app.reload();
      this.app.notify(`工艺 ${code} 已删除`, "success");
    } catch (error) {
      this.app.notify(`删除工艺失败：${error.message || error}`, "error");
      await this.app.reload();
    }
  }

  _currentRoutes(code) {
    return this.store.data.process_routes
      .filter((route) => route.process_code === code)
      .sort((a, b) => Number(a.sequence_no || 0) - Number(b.sequence_no || 0))
      .map((route) => ({ sequence_no: Number(route.sequence_no) || 0, step_no: String(route.step_no || "") }));
  }

  _ensureRouteDraft(code) {
    if (!this.routeDrafts.has(code)) {
      this.routeDrafts.set(code, this._currentRoutes(code));
    }
    return this.routeDrafts.get(code);
  }

  _otherResourceRows(excludeCode) {
    return this.store.data.process_step_resources
      .filter((row) => {
        const code = cleanText(row.process_code);
        return code && cleanText(row.step_no) && code !== excludeCode;
      })
      .map(normalizeResourceRow);
  }

  _resourceDraft(code, stepNo) {
    if (!this.resourceDrafts.has(code)) this.resourceDrafts.set(code, new Map());
    const byStep = this.resourceDrafts.get(code);
    if (!byStep.has(stepNo)) {
      const existing = this.store.data.process_step_resources.find(
        (row) => cleanText(row.process_code) === code && cleanText(row.step_no) === stepNo,
      );
      byStep.set(stepNo, existing ? normalizeResourceRow(existing) : blankResource(code, stepNo));
    }
    return byStep.get(stepNo);
  }

  _setStepDirty(code, stepNo, dirty) {
    if (!this.resourceDirtySteps.has(code)) this.resourceDirtySteps.set(code, new Set());
    const set = this.resourceDirtySteps.get(code);
    if (dirty) set.add(stepNo);
    else set.delete(stepNo);
    if (!set.size) this.resourceDirtySteps.delete(code);
  }

  _isStepDirty(code, stepNo) {
    return this.resourceDirtySteps.get(code)?.has(stepNo) || false;
  }

  _isResourceDirty(code) {
    return (this.resourceDirtySteps.get(code)?.size || 0) > 0;
  }

  _stepLabel(stepNo) {
    const step = this.store.data.steps.find((item) => String(item.step_no) === String(stepNo));
    return step ? `${step.step_no} - ${step.step_name || ""}` : String(stepNo);
  }

  _stepOptions(currentStep) {
    const enabled = this.store.data.steps.filter((step) => toBool(step.enabled, true));
    const options = enabled.map((step) => ({ value: String(step.step_no), label: `${step.step_no} - ${step.step_name || ""}` }));
    const current = String(currentStep || "");
    if (current && !options.some((item) => item.value === current)) {
      const step = this.store.data.steps.find((item) => String(item.step_no) === current);
      options.push({ value: current, label: step ? `${step.step_no} - ${step.step_name || ""}（已停用）` : `${current}（未配置）` });
    }
    return options;
  }

  _renderDetail() {
    const host = this.container.querySelector("[data-detail-host]");
    if (!host) return;
    const process = this.store.data.processes.find((item) => item.process_code === this.selectedCode);
    if (!process) {
      host.innerHTML = `
        <section class="surface resource-card" data-detail-placeholder>
          <div class="resource-card__header">
            <div><h2>工艺详情</h2><p>请在上方工艺列表中选择一个工艺查看路线与工序资源。</p></div>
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
    if (activeStep) this._resourceDraft(code, activeStep);
    host.innerHTML = `
      <section class="surface resource-card process-detail" data-detail-card>
        <div class="resource-card__header">
          <div>
            <h2>工艺详情：${escapeHtml(process.process_code)}</h2>
            <p>${escapeHtml(process.process_name || "")}${process.component_no ? ` · 绑定组件 ${escapeHtml(process.component_no)}` : ""}</p>
          </div>
          <span class="resource-badge ${toBool(process.enabled, true) ? "enabled" : "disabled"}">${toBool(process.enabled, true) ? "启用" : "停用"}</span>
        </div>
        <div class="notice-banner compact" data-detail-warning hidden>工艺列表有未保存修改，请先保存或取消后再编辑路线与工序资源。</div>
        <div class="process-detail__section">
          <div class="section-heading">
            <div><h3>工艺路线</h3><p>串行路线按顺序号从小到大执行；下一工序由顺序推导。</p></div>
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
            <div><h3>工序资源</h3><p>按工序配置程序、设备工位治具和转运载具型号。</p></div>
          </div>
          ${this._renderResourceSection(code, orderedSteps, activeStep, editable)}
        </div>
      </section>`;
    if (editable) this._bindDetail(process, routeDraft, orderedSteps, activeStep);
    this._syncDetailControls();
  }

  _renderRouteTable(routeDraft, editable) {
    if (!routeDraft.length) return renderEmpty("暂无工艺路线，请点击“新增路线”配置工序。", true);
    const body = routeDraft.map((route, index) => {
      const options = [{ value: "", label: "请选择工序" }, ...this._stepOptions(route.step_no)];
      const stepCell = editable
        ? `<select class="resource-table-select" data-route-index="${index}" data-route-field="step_no" aria-label="工序">${options.map((option) => `<option value="${escapeHtml(option.value)}" ${String(option.value) === String(route.step_no || "") ? "selected" : ""}>${escapeHtml(option.label)}</option>`).join("")}</select>`
        : escapeHtml(this._stepLabel(route.step_no));
      const seqCell = editable
        ? `<input class="resource-table-input resource-table-input--number" type="number" min="1" step="1" data-route-index="${index}" data-route-field="sequence_no" value="${escapeHtml(route.sequence_no ?? "")}" aria-label="顺序号">`
        : escapeHtml(route.sequence_no ?? "");
      const action = editable
        ? `<td><button class="btn small danger" type="button" data-delete-route="${index}">删除</button></td>`
        : "";
      return `<tr data-route-index="${index}">
        <td>${seqCell}</td>
        <td>${stepCell}</td>
        ${action}
      </tr>`;
    }).join("");
    return `<div class="table-scroll resource-table-scroll">
      <table class="data-table resource-table route-table">
        <thead><tr><th>顺序号</th><th>工序</th>${editable ? "<th>操作</th>" : ""}</tr></thead>
        <tbody>${body}</tbody>
      </table>
    </div>`;
  }
  _renderResourceSection(code, orderedSteps, activeStep, editable) {
    if (!orderedSteps.length) return renderEmpty("请先配置工艺路线", true);
    const tabs = orderedSteps.map((step) => `
      <button class="resource-step-tab ${step === activeStep ? "active" : ""}" type="button" data-resource-step="${escapeHtml(step)}">${escapeHtml(this._stepLabel(step))}</button>`).join("");
    const draft = this._resourceDraft(code, activeStep);
    const programCodes = uniqueSorted(this.store.data.programs.map((item) => item.program_code));
    const versions = this.store.data.program_versions
      .filter((item) => String(item.program_code) === String(draft.program_code))
      .map((item) => String(item.program_version))
      .sort(compareVersionsDesc);
    if (draft.program_version && !versions.includes(draft.program_version)) versions.push(draft.program_version);
    const devicesByModel = stationCountsByModel(this.store.data.devices);
    const deviceOptions = withSelected(
      uniqueSorted(this.store.data.devices.map((item) => item.device_model)),
      ...(draft.station_fixtures || []).map((item) => item.device_model),
    );
    const fixtureOptions = withSelected(
      uniqueSorted(this.store.data.fixtures.map((item) => item.fixture_model)),
      ...(draft.station_fixtures || []).map((item) => item.fixture_model),
    );
    const trayOptions = withSelected(uniqueSorted(this.store.data.trays.map((item) => item.tray_model)), ...(draft.tray_models || []));
    const dirty = this._isStepDirty(code, activeStep);
    const stationRows = draft.station_fixtures || [];
    const stationEditor = stationRows.length
      ? stationRows.map((row, index) => {
          const limit = devicesByModel.get(row.device_model) || 0;
          return `
          <div class="station-fixture-row" data-station-row="${index}">
            <label class="field-label"><span>设备型号</span><select data-station-index="${index}" data-station-field="device_model">${optionHtml(deviceOptions, row.device_model, "请选择设备型号")}</select></label>
            <label class="field-label"><span>工位号${limit ? `（最大 ${limit}）` : ""}</span><input type="number" min="1"${limit ? ` max="${limit}"` : ""} step="1" data-station-index="${index}" data-station-field="station_no" value="${escapeHtml(Number.isInteger(Number(row.station_no)) ? Number(row.station_no) + 1 : "")}"></label>
            <label class="field-label"><span>治具型号</span><select data-station-index="${index}" data-station-field="fixture_model"><option value="">不使用治具</option>${fixtureOptions.map((model) => `<option value="${escapeHtml(model)}" ${String(model) === String(row.fixture_model || "") ? "selected" : ""}>${escapeHtml(model)}</option>`).join("")}</select></label>
            <button class="btn small danger" type="button" data-delete-station-fixture="${index}">删除</button>
          </div>`;
        }).join("")
      : '<div class="empty-state compact">当前工序尚未配置设备工位，请点击“新增设备工位”。</div>';
    const stationSummary = stationRows.length
      ? stationRows.map((row) => `${row.device_model} · 工位 ${Number(row.station_no ?? 0) + 1} → ${row.fixture_model || "不使用治具"}`).join("；")
      : "—";
    const formHtml = editable
      ? `<div class="resource-form-grid">
          <label class="field-label">程序号<select data-resource-field="program_code">${optionHtml(programCodes, draft.program_code, "未绑定")}</select></label>
          <label class="field-label">程序版本<select data-resource-field="program_version">${optionHtml(versions, draft.program_version, "未选择")}</select></label>
          <label class="field-label">程序方案名<input type="text" data-resource-field="program_plan_name" value="${escapeHtml(draft.program_plan_name || "")}" placeholder="可选"></label>
        </div>
        <div class="station-fixture-editor">
          <div class="station-fixture-editor__head">
            <div><strong>设备工位治具配置</strong><span>同一工序内，每个设备型号的每个工位只能对应一种治具型号。</span></div>
            <button class="btn small" type="button" data-add-station-fixture>新增设备工位</button>
          </div>
          ${stationEditor}
        </div>
        <div class="resource-model-grid">
          <div class="field-label"><span>转运载具型号</span>${renderMultiSelectHtml("tray-models", trayOptions, draft.tray_models)}</div>
        </div>
        <div class="resource-actions">
          <button class="btn small" type="button" data-clear-resource>清空当前工序</button>
          <button class="btn small" type="button" data-reset-resource ${dirty ? "" : "hidden"}>取消当前工序修改</button>
          <button class="btn primary small" type="button" data-save-resources disabled>保存工序资源</button>
        </div>
        <div class="form-error" data-resource-error role="alert"></div>`
      : `<div class="resource-info-grid">
          <div class="resource-info-item"><span>程序号</span><strong>${escapeHtml(draft.program_code || "—")}</strong></div>
          <div class="resource-info-item"><span>程序版本</span><strong>${escapeHtml(draft.program_version || "—")}</strong></div>
          <div class="resource-info-item"><span>程序方案名</span><strong>${escapeHtml(draft.program_plan_name || "—")}</strong></div>
          <div class="resource-info-item resource-info-item--wide"><span>设备工位治具</span><strong>${escapeHtml(stationSummary)}</strong></div>
          <div class="resource-info-item"><span>转运载具型号</span><strong>${escapeHtml((draft.tray_models || []).join("、") || "—")}</strong></div>
        </div>`;
    return `<div class="resource-step-tabs" role="tablist" aria-label="工序资源步骤">${tabs}</div>
      <div data-resource-form>${formHtml}</div>`;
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
      const nextStep = this.store.data.steps.find((step) => toBool(step.enabled, true) && !used.has(String(step.step_no)));
      if (!nextStep) this.app.notify("当前没有可新增的已启用工序，请先启用工序或删除已有路线", "info");
      routeDraft.push({ sequence_no: maxSeq + 1, step_no: nextStep ? String(nextStep.step_no) : "" });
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

    const draft = this._resourceDraft(code, activeStep);
    const markResourceDirty = () => {
      this._setStepDirty(code, activeStep, true);
      this._syncDetailControls();
    };
    this.container.querySelectorAll("[data-resource-field]").forEach((input) => {
      const eventName = input.tagName === "SELECT" ? "change" : "input";
      input.addEventListener(eventName, () => {
        const field = input.dataset.resourceField;
        draft[field] = input.value;
        if (field === "program_code") {
          const validVersions = this.store.data.program_versions
            .filter((item) => String(item.program_code) === String(draft.program_code))
            .map((item) => String(item.program_version));
          if (draft.program_version && !validVersions.includes(draft.program_version)) draft.program_version = "";
          markResourceDirty();
          this._renderDetail();
          return;
        }
        markResourceDirty();
      });
    });
    this.container.querySelectorAll("[data-multi-select] input[type=checkbox]").forEach((input) => {
      input.addEventListener("change", () => {
        const holder = input.closest("[data-multi-select]");
        const name = holder?.dataset.multiSelect;
        if (name === "tray-models") {
          draft.tray_models = readMultiSelect(this.container.querySelector("[data-resource-form]"), name);
          markResourceDirty();
        }
      });
    });
    this.container.querySelector("[data-add-station-fixture]")?.addEventListener("click", () => {
      if (!Array.isArray(draft.station_fixtures)) draft.station_fixtures = [];
      const next = nextStationFixture(this.store.data.devices, draft.station_fixtures);
      if (!next) {
        const hasDeviceModels = stationCountsByModel(this.store.data.devices).size > 0;
        const message = hasDeviceModels
          ? "当前工序已配置全部设备的可行工位"
          : "请先在设备页维护设备型号和工位数";
        this.app.notify(message, "info");
        return;
      }
      draft.station_fixtures.push(next);
      markResourceDirty();
      this._renderDetail();
    });
    const stationCounts = stationCountsByModel(this.store.data.devices);
    this.container.querySelectorAll("[data-station-field]").forEach((input) => {
      const eventName = input.tagName === "SELECT" ? "change" : "input";
      input.addEventListener(eventName, () => {
        const index = Number(input.dataset.stationIndex);
        const field = input.dataset.stationField;
        const current = draft.station_fixtures?.[index];
        if (!current) return;
        if (field === "station_no") {
          const limit = stationCounts.get(cleanText(current.device_model)) || 0;
          let displayNo = Number(input.value);
          if (input.value !== "" && Number.isFinite(displayNo) && displayNo < 1) {
            displayNo = 1;
            input.value = "1";
          } else if (limit && input.value !== "" && Number.isFinite(displayNo) && displayNo > limit) {
            displayNo = limit;
            input.value = String(limit);
          }
          current.station_no = input.value === "" || !Number.isFinite(displayNo) ? NaN : displayNo - 1;
        } else {
          current[field] = input.value;
        }
        markResourceDirty();
        if (field === "device_model") {
          const limit = stationCounts.get(cleanText(current.device_model)) || 0;
          const currentStation = Number(current.station_no);
          if (limit && (!Number.isFinite(currentStation) || currentStation < 0)) {
            current.station_no = 0;
          } else if (limit && currentStation >= limit) {
            current.station_no = limit - 1;
          }
          this._renderDetail();
        }
      });
    });
    this.container.querySelectorAll("[data-delete-station-fixture]").forEach((button) => {
      button.addEventListener("click", () => {
        const index = Number(button.dataset.deleteStationFixture);
        draft.station_fixtures?.splice(index, 1);
        markResourceDirty();
        this._renderDetail();
      });
    });
    this.container.querySelector("[data-clear-resource]")?.addEventListener("click", () => {
      this.resourceDrafts.get(code).set(activeStep, blankResource(code, activeStep));
      this._setStepDirty(code, activeStep, true);
      this._renderDetail();
    });
    this.container.querySelector("[data-reset-resource]")?.addEventListener("click", () => {
      const existing = this.store.data.process_step_resources.find(
        (row) => cleanText(row.process_code) === code && cleanText(row.step_no) === activeStep,
      );
      this.resourceDrafts.get(code).set(activeStep, existing ? normalizeResourceRow(existing) : blankResource(code, activeStep));
      this._setStepDirty(code, activeStep, false);
      this._renderDetail();
    });
    this.container.querySelector("[data-save-resources]")?.addEventListener("click", () => this._saveResources(process, orderedSteps, activeStep));
  }
  _syncDetailControls() {
    const code = this.selectedCode;
    if (!code) return;
    const warning = this.container.querySelector("[data-detail-warning]");
    if (warning) warning.hidden = !this.dirtyProcesses;
    const routeDirty = this.routeDirty.has(code);
    const resourceDirty = this._isResourceDirty(code);
    const saveRoutes = this.container.querySelector("[data-save-routes]");
    if (saveRoutes) saveRoutes.disabled = this.dirtyProcesses || !routeDirty;
    const resetRoutes = this.container.querySelector("[data-reset-routes]");
    if (resetRoutes) resetRoutes.hidden = !routeDirty;
    const saveResources = this.container.querySelector("[data-save-resources]");
    if (saveResources) saveResources.disabled = this.dirtyProcesses || routeDirty || !resourceDirty;
    const activeStep = this.activeStepByProcess.get(code);
    const resetResource = this.container.querySelector("[data-reset-resource]");
    if (resetResource) resetResource.hidden = !this._isStepDirty(code, activeStep);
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
    const otherRoutes = this.store.data.process_routes
      .filter((route) => route.process_code !== code)
      .map((route) => ({ process_code: route.process_code, sequence_no: Number(route.sequence_no), step_no: String(route.step_no) }));
    const selectedRoutes = validated.rows.map((route) => ({ process_code: code, ...route }));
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

  async _saveResources(process, orderedSteps, activeStep) {
    const code = process.process_code;
    const errorEl = this.container.querySelector("[data-resource-error]");
    if (errorEl) errorEl.textContent = "";
    if (this.dirtyProcesses) {
      this.app.notify("请先保存或取消工艺列表修改", "info");
      return;
    }
    if (this.routeDirty.has(code)) {
      this.app.notify("请先保存工艺路线修改，再保存工序资源", "info");
      return;
    }
    const selectedRows = [];
    const stationCounts = stationCountsByModel(this.store.data.devices);
    for (const stepNo of orderedSteps) {
      const draft = this._resourceDraft(code, stepNo);
      if (draft.program_version && !draft.program_code) {
        const message = `工序 ${stepNo} 选择了程序版本，但未选择程序号`;
        if (errorEl) errorEl.textContent = message;
        this.app.notify(message, "error");
        return;
      }
      const validatedStations = validateStationFixtures(draft.station_fixtures, stationCounts);
      if (validatedStations.error) {
        const message = `工序 ${stepNo}：${validatedStations.error}`;
        if (errorEl) errorEl.textContent = message;
        this.app.notify(message, "error");
        return;
      }
      selectedRows.push({
        ...normalizeResourceRow({ ...draft, station_fixtures: validatedStations.rows }),
        process_code: code,
        step_no: stepNo,
      });
    }
    const allRows = [...this._otherResourceRows(code), ...selectedRows];
    try {
      await this.store.post("process_step_resources", allRows);
      await this.app.reload();
      this.app.notify("工序资源已保存", "success");
    } catch (error) {
      if (errorEl) errorEl.textContent = `保存失败：${error.message || error}`;
      this.app.notify(`保存工序资源失败：${error.message || error}`, "error");
    }
  }

  _matches(row) {
    const query = this.filter.trim().toLowerCase();
    if (!query) return true;
    const status = toBool(row.enabled, true) ? "启用" : "停用";
    return ["process_code", "process_name", "component_no", "remark", status].some((field) =>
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

