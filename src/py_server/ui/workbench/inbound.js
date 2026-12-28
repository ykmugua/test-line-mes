/** 工位操作台：工件入站扫描工作台。 */
import { api } from "../shared/api.js";
import { escapeHtml } from "../shared/format.js";
import {
  canOperate,
  cleanText,
  currentOperator,
  displayTray,
  renderEmpty,
  setAlert,
  toBool,
} from "./workbench-shared.js";

function productLabel(product) {
  const code = cleanText(product?.component_code);
  const name = cleanText(product?.component_name);
  return name && name !== code ? `${code} ${name}` : code;
}

function processLabel(process) {
  const code = cleanText(process?.process_code);
  const name = cleanText(process?.process_name);
  return name ? `${code} ${name}` : code;
}

function stepLabel(step) {
  const code = cleanText(step?.step_no);
  const name = cleanText(step?.step_name);
  return name ? `${code} ${name}` : code;
}

export class InboundView {
  constructor({ root, app }) {
    this.root = root;
    this.app = app;
    this.master = { components: [], processes: [], trays: [] };
    this.eligibleProducts = [];
    this.processOptions = [];
    this.routeOptions = [];
    this.recipe = null;

    this.selectedProduct = "";
    this.selectedProcess = "";
    this.selectedStep = "";

    this.allowedTrayModels = [];
    this.trayMode = false;
    this.capacity = 0;
    this.slots = [];
    this.activeTray = null;
    this.trayActiveCount = 0;
    this.trayInputValue = "";
    this.submitted = false;
    this.submitting = false;
    this.trayLoading = false;
    this.processLoading = false;
    this.routeLoading = false;
    this.columns = 2;
    this.configExpanded = true;
    this.accountKey = currentOperator() || "guest";
    this.pendingDraft = this._readDraft();

    this.available = false;
    this.masterReady = false;
    this.alert = "正在加载主数据...";
    this.alertTone = "info";
    this.error = "";
    this.message = "";

    this.processToken = 0;
    this.recipeToken = 0;
    this.trayToken = 0;

    this.elements = {
      alert: root.querySelector("#inbound-alert"),
      workspace: root.querySelector("#inbound-workspace"),
      productSelect: root.querySelector("#inbound-product"),
      processSelect: root.querySelector("#inbound-process"),
      stepSelect: root.querySelector("#inbound-step"),
      columnButtons: [...root.querySelectorAll("[data-inbound-columns]")],
      columnsControl: root.querySelector("#inbound-columns-control"),
      configCard: root.querySelector("#inbound-config-card"),
      configToggle: root.querySelector("#inbound-config-toggle"),
      configBody: root.querySelector("#inbound-config-body"),
      configToggleLabel: root.querySelector("#inbound-config-toggle-label"),
      contextNodes: [...root.querySelectorAll("[data-context-node]")],
      traySummary: root.querySelector("#inbound-tray-summary"),
      trayModel: root.querySelector("#inbound-tray-model"),
      scanHint: root.querySelector("#inbound-scan-hint"),
      trayRow: root.querySelector("#inbound-tray-row"),
      trayForm: root.querySelector("#inbound-tray-form"),
      trayInput: root.querySelector("#inbound-tray"),
      traySubmit: root.querySelector("#inbound-tray-submit"),
      trayStatus: root.querySelector("#inbound-tray-status"),
      progressText: root.querySelector("#inbound-progress-text"),
      progressBar: root.querySelector("#inbound-progress"),
      progressFill: root.querySelector("#inbound-progress-fill"),
      batchState: root.querySelector("#inbound-batch-state"),
      slotsHost: root.querySelector("#inbound-slots"),
      clearButton: root.querySelector("#inbound-clear"),
      errorEl: root.querySelector("#inbound-error"),
      successEl: root.querySelector("#inbound-success"),
    };

    this._bind();
    this.render();
  }

  _bind() {
    this.elements.productSelect?.addEventListener("change", () => {
      void this._handleProductChange();
    });
    this.elements.processSelect?.addEventListener("change", () => {
      void this._handleProcessChange();
    });
    this.elements.stepSelect?.addEventListener("change", () => {
      this._handleStepChange();
    });
    this.elements.configToggle?.addEventListener("click", () => {
      this.configExpanded = !this.configExpanded;
      this.render();
    });
    this.elements.contextNodes.forEach((node) => {
      node.addEventListener("click", () => {
        if (node.disabled) return;
        if (!this.configExpanded) {
          this.configExpanded = true;
          this.render();
        }
        this._jumpToContextTarget(node.dataset.contextTarget || "");
      });
    });
    this.elements.traySummary?.addEventListener("click", () => {
      if (this.elements.traySummary.disabled) return;
      this._jumpToContextTarget("#inbound-tray");
    });
    this.elements.columnButtons.forEach((button) => {
      button.addEventListener("click", () => {
        if (!this.trayMode || !this.available || this.submitting || this.trayLoading) return;
        const value = Number(button.dataset.inboundColumns);
        if (!Number.isInteger(value) || value < 1 || value > 4) return;
        this.columns = value;
        this.render();
      });
    });
    this.elements.trayInput?.addEventListener("input", () => {
      this.trayInputValue = this.elements.trayInput.value;
      this._persistDraft();
    });
    this.elements.trayForm?.addEventListener("submit", (event) => {
      event.preventDefault();
      void this._scanTray();
    });
    this.elements.clearButton?.addEventListener("click", () => {
      this._clearBatch(true);
    });
    this.elements.slotsHost?.addEventListener("input", (event) => {
      const input = event.target.closest("[data-slot-input]");
      if (!input) return;
      const index = Number(input.dataset.slotInput);
      const slot = this.slots[index];
      if (!slot) return;
      slot.value = input.value;
      this._updateProgress();
      this._persistDraft();
    });
    this.elements.slotsHost?.addEventListener("keydown", (event) => {
      const input = event.target.closest("[data-slot-input]");
      if (!input || event.key !== "Enter") return;
      event.preventDefault();
      this._commitSlot(Number(input.dataset.slotInput));
    });
    this.elements.slotsHost?.addEventListener("change", (event) => {
      const input = event.target.closest("[data-slot-input]");
      if (input) {
        const index = Number(input.dataset.slotInput);
        const slot = this.slots[index];
        if (slot) slot.value = input.value;
        this._commitSlot(index);
        this._persistDraft();
        return;
      }
      const checkbox = event.target.closest("[data-slot-enabled]");
      if (checkbox) {
        const index = Number(checkbox.dataset.slotEnabled);
        const slot = this.slots[index];
        if (!slot) return;
        slot.enabled = checkbox.checked;
        this._renderSlots();
        this._updateProgress();
        this._renderScanStatus();
        this._persistDraft();
        this._submitOrFocusNext(index);
      }
    });
  }
  async setMaster(master) {
    const storedPrior = this.pendingDraft;
    const prior = storedPrior || this._capturePrior();
    this.pendingDraft = null;
    const savedColumns = Number(prior?.columns);
    if (Number.isInteger(savedColumns) && savedColumns >= 1 && savedColumns <= 4) this.columns = savedColumns;
    if (typeof prior?.configExpanded === "boolean") this.configExpanded = prior.configExpanded;
    this.masterReady = true;
    this.master = {
      components: Array.isArray(master?.components) ? master.components : [],
      processes: Array.isArray(master?.processes) ? master.processes : [],
      trays: Array.isArray(master?.trays) ? master.trays : [],
    };
    this.eligibleProducts = this._computeEligibleProducts();
    this.alert = "";
    this.alertTone = "warning";
    this.error = "";
    this.message = "";
    this.processOptions = [];
    this.routeOptions = [];
    this.recipe = null;
    this.selectedProcess = "";
    this.selectedStep = "";
    this.processLoading = false;
    this.routeLoading = false;
    this.trayLoading = false;
    this.submitting = false;
    this._resetBatch({ clearMessages: false });

    if (!this.eligibleProducts.length) {
      this.available = false;
      this.selectedProduct = "";
      this.alert = "没有已启用且满足全部工序组件程序绑定的产品型号，请先维护工艺与组件程序绑定。";
      this.alertTone = "warning";
      this._populateProductSelect();
      this.render();
      return;
    }

    this.available = true;
    this.selectedProduct = this.eligibleProducts.includes(prior.product) ? prior.product : "";
    this._populateProductSelect();
    if (!this.selectedProduct) {
      this.render();
      return;
    }

    await this._loadProcesses({ prior: prior.product === this.selectedProduct ? prior : null });
  }

  _capturePrior() {
    return {
      product: this.selectedProduct,
      process: this.selectedProcess,
      step: this.selectedStep,
      trayMode: this.trayMode,
      capacity: this.capacity,
      activeTrayCode: this.activeTray?.traycode || "",
      slots: this.slots.map((slot) => ({ ...slot })),
      submitted: this.submitted,
      trayInputValue: this.trayInputValue,
      columns: this.columns,
      configExpanded: this.configExpanded,
      trayActiveCount: this.trayActiveCount,
    };
  }

  _draftKey(account = this.accountKey) {
    return `mes_workbench_inbound_draft:${encodeURIComponent(account || "guest")}`;
  }

  _readDraft() {
    try {
      const raw = sessionStorage.getItem(this._draftKey());
      if (!raw) return null;
      const data = JSON.parse(raw);
      if (!data || data.version !== 1) return null;
      const savedColumns = Number(data.columns);
      return {
        product: cleanText(data.product),
        process: cleanText(data.process),
        step: cleanText(data.step),
        trayMode: Boolean(data.trayMode),
        capacity: Math.max(0, Number(data.capacity) || 0),
        activeTrayCode: cleanText(data.activeTrayCode),
        slots: (Array.isArray(data.slots) ? data.slots : []).map((slot, offset) => ({
          index: slot?.index === null || slot?.index === undefined || slot?.index === "" ? offset : Number(slot.index),
          value: cleanText(slot?.value),
          enabled: slot?.enabled !== false,
          occupied: Boolean(slot?.occupied),
        })),
        submitted: Boolean(data.submitted),
        trayInputValue: cleanText(data.trayInputValue),
        columns: Number.isInteger(savedColumns) && savedColumns >= 1 && savedColumns <= 4 ? savedColumns : 2,
        configExpanded: data.configExpanded !== false,
        trayActiveCount: Math.max(0, Number(data.trayActiveCount) || 0),
      };
    } catch {
      return null;
    }
  }

  _persistDraft() {
    if (!this.masterReady) return;
    try {
      sessionStorage.setItem(this._draftKey(), JSON.stringify({ version: 1, ...this._capturePrior() }));
    } catch {
      // 忽略浏览器禁用 sessionStorage 的情况。
    }
  }

  _clearDraft(account = this.accountKey) {
    try {
      sessionStorage.removeItem(this._draftKey(account));
    } catch {
      // 忽略浏览器禁用 sessionStorage 的情况。
    }
  }

  _resetForAccountChange() {
    this.processToken += 1;
    this.recipeToken += 1;
    this.trayToken += 1;
    this.selectedProduct = "";
    this.selectedProcess = "";
    this.selectedStep = "";
    this.processOptions = [];
    this.routeOptions = [];
    this.recipe = null;
    this.allowedTrayModels = [];
    this.trayMode = false;
    this.capacity = 0;
    this.slots = [];
    this.activeTray = null;
    this.trayActiveCount = 0;
    this.trayInputValue = "";
    this.submitted = false;
    this.submitting = false;
    this.trayLoading = false;
    this.processLoading = false;
    this.routeLoading = false;
    this.columns = 2;
    this.configExpanded = true;
    this.error = "";
    this.message = "";
    this.alert = this.masterReady && !this.available
      ? "没有已启用且满足全部工序组件程序绑定的产品型号，请先维护工艺与组件程序绑定。"
      : "";
    this.alertTone = this.masterReady && !this.available ? "warning" : "info";
  }

  _computeEligibleProducts() {
    const enabledProcessComponents = new Set(
      this.master.processes
        .filter((process) => toBool(process.enabled, true))
        .flatMap((process) => Array.isArray(process.available_component_codes) ? process.available_component_codes : [])
        .map(cleanText)
        .filter(Boolean),
    );
    return this.master.components
      .filter((product) => toBool(product.enabled, true))
      .map((product) => cleanText(product.component_code))
      .filter((code) => code && enabledProcessComponents.has(code));
  }

  _populateProductSelect() {
    const select = this.elements.productSelect;
    if (!select) return;
    if (!this.masterReady) {
      select.innerHTML = '<option value="">加载中...</option>';
      select.disabled = true;
      return;
    }
    const options = [];
    if (!this.eligibleProducts.length) {
      options.push('<option value="">没有可用产品型号</option>');
    } else {
      options.push('<option value="">请选择产品型号</option>');
      for (const code of this.eligibleProducts) {
        const product = this.master.components.find((item) => cleanText(item.component_code) === code);
        options.push(`<option value="${escapeHtml(code)}">${escapeHtml(productLabel(product || { component_code: code }))}</option>`);
      }
    }
    select.innerHTML = options.join("");
    select.value = this.selectedProduct;
    select.disabled = !this.available || !this.eligibleProducts.length || this.submitting || this.trayLoading;
  }

  async _handleProductChange() {
    if (this.submitting || this.trayLoading) return;
    this.selectedProduct = cleanText(this.elements.productSelect?.value);
    this.selectedProcess = "";
    this.selectedStep = "";
    this.processOptions = [];
    this.routeOptions = [];
    this.recipe = null;
    this.alert = "";
    this.error = "";
    this.message = "";
    this.processToken += 1;
    this.recipeToken += 1;
    this.trayToken += 1;
    this.processLoading = false;
    this.routeLoading = false;
    this.trayLoading = false;
    this._resetBatch({ clearMessages: false });
    this._persistDraft();
    if (!this.selectedProduct) {
      this.render();
      return;
    }
    await this._loadProcesses();
  }

  async _handleProcessChange() {
    if (this.submitting || this.trayLoading) return;
    this.selectedProcess = cleanText(this.elements.processSelect?.value);
    this.selectedStep = "";
    this.routeOptions = [];
    this.recipe = null;
    this.alert = "";
    this.error = "";
    this.message = "";
    this.recipeToken += 1;
    this.trayToken += 1;
    this.routeLoading = false;
    this.trayLoading = false;
    this._resetBatch({ clearMessages: false });
    this._persistDraft();
    if (!this.selectedProcess) {
      this.render();
      return;
    }
    await this._loadRecipe();
  }

  _handleStepChange() {
    if (this.submitting || this.trayLoading) return;
    this.selectedStep = cleanText(this.elements.stepSelect?.value);
    this.alert = "";
    this.error = "";
    this.message = "";
    this.trayToken += 1;
    this.trayLoading = false;
    this._applyStepSelection({ preserve: false });
  }
  async _loadProcesses({ prior = null } = {}) {
    const token = ++this.processToken;
    this.processLoading = true;
    this.processOptions = [];
    this.selectedProcess = "";
    this.selectedStep = "";
    this.recipe = null;
    this.routeOptions = [];
    this.alert = "";
    this.error = "";
    this.message = "";
    this._resetBatch({ clearMessages: false });
    this.render();

    try {
      const rows = await api.get("/api/ui/workbench/processes", { product: this.selectedProduct });
      if (token !== this.processToken) return;
      this.processLoading = false;
      this.processOptions = Array.isArray(rows) ? rows : [];
      if (prior?.process && this.processOptions.some((item) => cleanText(item.process_code) === cleanText(prior.process))) {
        this.selectedProcess = cleanText(prior.process);
      } else if (this.processOptions.length === 1) {
        this.selectedProcess = cleanText(this.processOptions[0].process_code);
      }
      if (!this.selectedProcess) {
        this.render();
        return;
      }
      await this._loadRecipe({ prior: prior && cleanText(prior.process) === this.selectedProcess ? prior : null });
    } catch (error) {
      if (token !== this.processToken) return;
      this.processLoading = false;
      this.processOptions = [];
      this.selectedProcess = "";
      this.recipe = null;
      this.routeOptions = [];
      this.selectedStep = "";
      this._resetBatch({ clearMessages: false });
      this.alert = `读取产品工艺列表失败：${error.message || error}`;
      this.alertTone = "error";
      this.render();
    }
  }

  async _loadRecipe({ prior = null } = {}) {
    if (!this.selectedProduct || !this.selectedProcess) {
      this.recipe = null;
      this.routeOptions = [];
      this.selectedStep = "";
      this._resetBatch({ clearMessages: false });
      this.render();
      return;
    }
    const token = ++this.recipeToken;
    this.routeLoading = true;
    this.routeOptions = [];
    this.recipe = null;
    this.selectedStep = "";
    this.alert = "";
    this.error = "";
    this.message = "";
    this._resetBatch({ clearMessages: false });
    this.render();

    try {
      const recipe = await api.get("/api/ui/workbench/recipe", {
        product: this.selectedProduct,
        process_code: this.selectedProcess,
      });
      if (token !== this.recipeToken) return;
      this.routeLoading = false;
      this.recipe = recipe;
      this.routeOptions = Array.isArray(recipe?.steps) ? recipe.steps : [];
      if (!this.routeOptions.length) {
        this.selectedStep = "";
        this.alert = "当前工艺没有配置工序";
        this.alertTone = "warning";
        this._resetBatch({ clearMessages: false });
        this.render();
        return;
      }
      if (prior?.step && this.routeOptions.some((step) => cleanText(step.step_no) === cleanText(prior.step))) {
        this.selectedStep = cleanText(prior.step);
      } else {
        this.selectedStep = "";
      }
      if (this.selectedStep) {
        this._applyStepSelection({
          preserve: Boolean(prior && cleanText(prior.step) === this.selectedStep),
          prior,
        });
      } else {
        this.alert = "";
        this._resetBatch({ clearMessages: false });
        this.render();
      }
    } catch (error) {
      if (token !== this.recipeToken) return;
      this.routeLoading = false;
      this.recipe = null;
      this.routeOptions = [];
      this.selectedStep = "";
      this._resetBatch({ clearMessages: false });
      this.alert = `读取产品工艺失败：${error.message || error}`;
      this.alertTone = "error";
      this.render();
    }
  }

  _applyStepSelection({ preserve = false, prior = null } = {}) {
    if (!this.selectedStep) {
      this.alert = "";
      this.allowedTrayModels = [];
      this.trayMode = false;
      this.activeTray = null;
      this.trayActiveCount = 0;
      this.capacity = 0;
      this.slots = [];
      this.submitted = false;
      this.trayInputValue = "";
      this.error = "";
      this.message = "";
      this.render();
      return;
    }
    const route = this.routeOptions.find((item) => cleanText(item.step_no) === this.selectedStep);
    const nextModels = (route?.tray_models || []).map(cleanText).filter(Boolean);
    const nextTrayMode = nextModels.length > 0;
    this.allowedTrayModels = nextModels;
    this.trayMode = nextTrayMode;

    if (preserve && prior && cleanText(prior.step) === this.selectedStep && Boolean(prior.trayMode) === nextTrayMode) {
      if (!nextTrayMode) {
        this.activeTray = null;
        this.trayActiveCount = 0;
        this.capacity = 1;
        this.submitted = Boolean(prior.submitted);
        this.trayInputValue = "";
        this.error = "";
        this.message = "";
        const priorSlot = Array.isArray(prior.slots) && prior.slots.length ? prior.slots[0] : null;
        this.slots = [{
          index: 1,
          value: priorSlot ? priorSlot.value : "",
          enabled: priorSlot ? priorSlot.enabled !== false : true,
          occupied: false,
        }];
        this.render();
        return;
      }

      const activeTrayCode = cleanText(prior.activeTrayCode);
      if (!activeTrayCode) {
        this.activeTray = null;
        this.trayActiveCount = 0;
        this.capacity = 0;
        this.slots = [];
        this.submitted = false;
        this.trayInputValue = prior.trayInputValue || "";
        this.error = "";
        this.message = "";
        this.render();
        return;
      }

      const tray = this._findValidTray(activeTrayCode, nextModels);
      if (tray) {
        this.activeTray = tray;
        this.trayActiveCount = Math.max(0, Number(prior.trayActiveCount) || 0);
        this.capacity = Number(tray.capacity || 0);
        this.slots = this._blankSlots(this.capacity);
        for (const oldSlot of prior.slots || []) {
          const index = Number(oldSlot.index);
          if (index >= 0 && index < this.capacity) {
            this.slots[index] = {
              index,
              value: oldSlot.value || "",
              enabled: oldSlot.enabled !== false,
              occupied: Boolean(oldSlot.occupied),
            };
          }
        }
        this.submitted = Boolean(prior.submitted);
        this.trayInputValue = prior.trayInputValue || "";
        this.error = "";
        this.message = "";
      } else {
        this.activeTray = null;
        this.trayActiveCount = 0;
        this.capacity = 0;
        this.slots = [];
        this.submitted = false;
        this.trayInputValue = "";
        this.error = "当前载具配置已变化，请重新扫描载具。";
        this.message = "";
      }
      this.render();
      return;
    }

    this.alert = "";
    this._resetBatch({ clearMessages: false });
    this.allowedTrayModels = nextModels;
    this.trayMode = nextTrayMode;
    this.activeTray = null;
    this.submitted = false;
    this.trayInputValue = "";
    this.error = "";
    this.message = "";
    this.capacity = nextTrayMode ? 0 : 1;
    this.slots = nextTrayMode ? [] : this._blankSlots(1);
    this.render();
  }

  _hasEligibleTrays(models) {
    const allowed = new Set((models || []).map((model) => cleanText(model).toLowerCase()));
    return (this.master.trays || []).some((tray) => {
      if (!toBool(tray.enabled, true)) return false;
      if (!allowed.has(cleanText(tray.tray_model).toLowerCase())) return false;
      const capacity = Number(tray.capacity || 0);
      return Number.isFinite(capacity) && capacity > 0;
    });
  }

  _findValidTray(traycode, models) {
    const value = cleanText(traycode).toLowerCase();
    if (!value) return null;
    const tray = (this.master.trays || []).find(
      (item) => cleanText(item.traycode).toLowerCase() === value,
    );
    if (!tray || !toBool(tray.enabled, true)) return null;
    const capacity = Number(tray.capacity || 0);
    if (!Number.isFinite(capacity) || capacity <= 0) return null;
    const allowed = new Set((models || []).map((model) => cleanText(model).toLowerCase()));
    return allowed.has(cleanText(tray.tray_model).toLowerCase()) ? tray : null;
  }

  _blankSlots(capacity) {
    return Array.from({ length: Math.max(0, capacity) }, (_, offset) => ({
      index: offset,
      value: "",
      enabled: true,
      occupied: false,
    }));
  }

  _resetBatch({ clearMessages = true } = {}) {
    this.activeTray = null;
    this.trayActiveCount = 0;
    this.capacity = 0;
    this.slots = [];
    this.submitted = false;
    this.trayInputValue = "";
    this.trayLoading = false;
    this.allowedTrayModels = [];
    this.trayMode = false;
    if (clearMessages) {
      this.error = "";
      this.message = "";
    }
  }

  async _scanTray() {
    if (!canOperate() || this.submitting || this.trayLoading || !this.trayMode) return;
    const input = this.elements.trayInput;
    const value = cleanText(input?.value);
    this.trayInputValue = value;
    if (!value) return;
    const allowed = new Set(this.allowedTrayModels.map((model) => cleanText(model).toLowerCase()));
    const tray = (this.master.trays || []).find(
      (item) => cleanText(item.traycode).toLowerCase() === value.toLowerCase(),
    );
    if (!tray) {
      this._trayError(`载具 ${value} 未注册`);
      return;
    }
    if (!toBool(tray.enabled, true)) {
      this._trayError(`载具 ${cleanText(tray.traycode)} 已停用`);
      return;
    }
    if (!allowed.has(cleanText(tray.tray_model).toLowerCase())) {
      this._trayError("该载具型号不在当前工艺允许范围内");
      return;
    }
    const capacity = Number(tray.capacity || 0);
    if (!Number.isFinite(capacity) || capacity <= 0) {
      this._trayError(`载具 ${cleanText(tray.traycode)} 未配置有效载荷`);
      return;
    }

    const token = ++this.trayToken;
    this.trayLoading = true;
    this.error = "";
    this.message = "";
    this.render();
    try {
      const boundRows = await api.get("/api/ui/product/active-products", {
        traycode: cleanText(tray.traycode),
      });
      if (token !== this.trayToken) return;
      const activeRows = Array.isArray(boundRows) ? boundRows : [];
      const previousTrayCode = cleanText(this.activeTray?.traycode);
      const sameTray = previousTrayCode
        && previousTrayCode.toLowerCase() === cleanText(tray.traycode).toLowerCase()
        && this.slots.length === Math.floor(capacity);
      const priorSlots = sameTray ? this.slots.map((slot) => ({ ...slot })) : [];
      this.trayLoading = false;
      this.activeTray = tray;
      this.trayActiveCount = activeRows.length;
      this.capacity = Math.floor(capacity);
      this.submitted = false;
      this.trayInputValue = cleanText(tray.traycode);
      this.slots = this._blankSlots(this.capacity);
      for (const row of activeRows) {
        const slotText = cleanText(row.tray_slot);
        if (!/^\d+$/.test(slotText)) continue;
        const index = Number(slotText);
        if (index < 0 || index >= this.capacity) continue;
        this.slots[index].value = cleanText(row.barcode);
        this.slots[index].enabled = false;
        this.slots[index].occupied = true;
      }
      for (const priorSlot of priorSlots) {
        const index = Number(priorSlot.index);
        if (index < 0 || index >= this.capacity || priorSlot.occupied) continue;
        const slot = this.slots[index];
        if (slot.occupied) continue;
        slot.enabled = priorSlot.enabled !== false;
        slot.value = cleanText(priorSlot.value);
      }
      this.error = "";
      this.message = "";
      this.render();
      const firstFree = this.slots.find((slot) => slot.enabled && !slot.occupied);
      if (firstFree) this._focusSlot(firstFree.index);
      else this._focusTrayInput();
    } catch (error) {
      if (token !== this.trayToken) return;
      this.trayLoading = false;
      this._trayError(`检查载具占用失败：${error.message || error}`);
    }
  }

  _trayError(message) {
    this.trayLoading = false;
    this.trayInputValue = "";
    this.error = message;
    this.message = "";
    this.render();
    this._focusTrayInput();
  }
  _clearBatch(focus = false) {
    if (!canOperate() || this.submitting) return;
    this.trayToken += 1;
    this.trayLoading = false;
    this.activeTray = null;
    this.trayActiveCount = 0;
    this.submitted = false;
    this.trayInputValue = "";
    this.error = "";
    this.message = "";
    this.alert = "";
    this.capacity = this.trayMode ? 0 : (this.selectedStep ? 1 : 0);
    this.slots = this._blankSlots(this.capacity);
    this.render();
    if (!focus) return;
    if (this.trayMode) this._focusTrayInput();
    else if (this.capacity > 0) this._focusSlot(0);
  }

  _commitSlot(index) {
    if (!canOperate() || this.submitting || this.submitted) return;
    const slot = this.slots[index];
    if (!slot || slot.occupied || !slot.enabled) return;
    slot.value = cleanText(slot.value);
    const input = this.elements.slotsHost?.querySelector(`[data-slot-input="${slot.index}"]`);
    if (input) input.value = slot.value;
    this._submitOrFocusNext(index);
  }

  _submitOrFocusNext(currentIndex) {
    if (this.submitting || this.submitted) return;
    const enabledSlots = this.slots.filter((slot) => slot.enabled);
    if (!enabledSlots.length) {
      if (this.trayMode) this._focusTrayInput();
      return;
    }
    const completed = enabledSlots.filter((slot) => cleanText(slot.value));
    if (completed.length === enabledSlots.length) {
      void this._autoSubmit();
      return;
    }
    const next = enabledSlots.find((slot) => slot.index > currentIndex) || enabledSlots[0];
    this._focusSlot(next.index);
  }

  async _autoSubmit() {
    if (!canOperate() || this.submitting || this.submitted) return;
    const enabledSlots = this.slots.filter((slot) => slot.enabled);
    if (!enabledSlots.length) return;
    const barcodes = enabledSlots.map((slot) => cleanText(slot.value));
    if (barcodes.some((barcode) => !barcode)) return;
    if (new Set(barcodes.map((barcode) => barcode.toLowerCase())).size !== barcodes.length) {
      this.error = "启用的工件条码不能重复";
      this.message = "";
      this.render();
      this._focusSlot(enabledSlots[0].index);
      return;
    }
    if (!this.selectedProduct || !this.selectedProcess || !this.selectedStep) {
      this.error = "请选择产品、工艺和工序";
      this.message = "";
      this.render();
      return;
    }
    if (this.trayMode && !this.activeTray) {
      this.error = "请先扫描载具号";
      this.message = "";
      this.render();
      return;
    }

    this.submitting = true;
    this.error = "";
    this.render();
    try {
      const result = await api.post("/api/ui/workbench/inbound", {
        product: this.selectedProduct,
        process_code: this.selectedProcess,
        step_no: this.selectedStep,
        traycode: this.trayMode && this.activeTray ? cleanText(this.activeTray.traycode) : "",
        barcodes,
        tray_slots: enabledSlots.map((slot) => String(slot.index)),
        operator: currentOperator(),
      });
      const count = Number(result?.count ?? barcodes.length);
      const landed = Array.isArray(result?.barcodes) ? result.barcodes : barcodes;
      const resultTray = displayTray(result?.traycode ?? (this.trayMode ? this.activeTray?.traycode : ""));
      this.submitting = false;
      this.message = `载具 ${resultTray} 的 ${count} 个工件已入站：${landed.join("、")}`;
      this.error = "";
      if (this.trayMode) {
        this.submitted = true;
        this.trayInputValue = "";
      } else {
        this.submitted = false;
        this.activeTray = null;
        this.trayInputValue = "";
        this.capacity = 1;
        this.slots = this._blankSlots(1);
      }
      this.app.markActiveStale?.();
      this.render();
      if (this.trayMode) this._focusTrayInput();
      else this._focusSlot(0);
    } catch (error) {
      this.submitting = false;
      this.message = "";
      this.error = `入站失败：${error.message || error}`;
      this.render();
      const firstEnabled = this.slots.find((slot) => slot.enabled && !slot.occupied);
      if (firstEnabled) this._focusSlot(firstEnabled.index);
    }
  }

  _jumpToContextTarget(selector) {
    if (!selector) return;
    const target = this.root.querySelector(selector);
    if (!target) return;
    target.scrollIntoView({ block: "center", inline: "nearest", behavior: "smooth" });
    window.requestAnimationFrame(() => {
      if (target.disabled || typeof target.focus !== "function") return;
      target.focus({ preventScroll: true });
      if (target instanceof HTMLInputElement) target.select?.();
    });
  }

  _focusTrayInput() {
    if (!canOperate()) return;
    window.requestAnimationFrame(() => {
      const input = this.elements.trayInput;
      if (!input || input.disabled) return;
      input.focus({ preventScroll: true });
      input.select();
    });
  }

  _focusSlot(index) {
    if (!canOperate()) return;
    window.requestAnimationFrame(() => {
      const input = this.elements.slotsHost?.querySelector(`[data-slot-input="${index}"]`);
      if (!input || input.disabled) return;
      input.focus({ preventScroll: true });
      input.select();
    });
  }

  activate({ focus = true } = {}) {
    if (!focus || !canOperate()) return;
    if (!this.available) return;
    if (this.trayMode && (!this.activeTray || this.submitted)) {
      this._focusTrayInput();
      return;
    }
    const firstEnabled = this.slots.find((slot) => slot.enabled && !slot.occupied);
    if (firstEnabled) this._focusSlot(firstEnabled.index);
    else if (!this.selectedProduct) this.elements.productSelect?.focus({ preventScroll: true });
  }

  syncPermissions() {
    const nextAccount = currentOperator() || "guest";
    if (nextAccount !== this.accountKey) {
      this._clearDraft();
      this.accountKey = nextAccount;
      this._resetForAccountChange();
    }
    this.render();
  }

  showAlert(message, tone = "error") {
    this.alert = cleanText(message);
    this.alertTone = tone;
    this.render();
  }

  _updateProgress() {
    const enabledSlots = this.slots.filter((slot) => slot.enabled);
    const completed = enabledSlots.filter((slot) => cleanText(slot.value)).length;
    const total = enabledSlots.length;
    const percent = total ? Math.round((completed / total) * 100) : 0;
    if (this.elements.progressText) this.elements.progressText.textContent = `已输入 ${completed}/${total}`;
    if (this.elements.progressBar) {
      this.elements.progressBar.setAttribute("aria-valuemax", String(total));
      this.elements.progressBar.setAttribute("aria-valuenow", String(completed));
      this.elements.progressBar.setAttribute("aria-valuetext", `已输入 ${completed}/${total}`);
    }
    if (this.elements.progressFill) this.elements.progressFill.style.width = `${percent}%`;
    if (this.elements.batchState) {
      let state = "等待条码";
      if (!this.masterReady) state = "加载中...";
      else if (!this.available) state = "等待维护基础配置";
      else if (this.submitting) state = "正在入站...";
      else if (this.submitted) state = "本批已入站";
      else if (!this.selectedStep) state = "等待选择工序";
      else if (this.trayMode && !this.activeTray) state = "等待扫描载具";
      else if (total === 0) state = this.trayMode && this.activeTray ? "载具已满" : "没有启用的槽位";
      else if (completed === total) state = "准备自动入站";
      this.elements.batchState.textContent = state;
    }
  }

  _renderProcessOptions() {
    const select = this.elements.processSelect;
    if (!select) return;
    if (!this.selectedProduct) {
      select.innerHTML = '<option value="">请先选择产品型号</option>';
      select.disabled = true;
    } else if (this.processLoading) {
      select.innerHTML = '<option value="">读取工艺中...</option>';
      select.disabled = true;
    } else if (!this.processOptions.length) {
      select.innerHTML = '<option value="">当前产品没有可用启用工艺</option>';
      select.disabled = true;
    } else {
      select.innerHTML = [
        '<option value="">请选择工艺</option>',
        ...this.processOptions.map((process) => {
          const code = cleanText(process.process_code);
          return `<option value="${escapeHtml(code)}">${escapeHtml(processLabel(process))}</option>`;
        }),
      ].join("");
      select.value = this.selectedProcess;
      select.disabled = this.submitting || this.trayLoading;
    }
  }

  _renderStepOptions() {
    const select = this.elements.stepSelect;
    if (!select) return;
    if (!this.selectedProcess) {
      select.innerHTML = '<option value="">请先选择产品和工艺</option>';
      select.disabled = true;
    } else if (this.routeLoading) {
      select.innerHTML = '<option value="">读取工序中...</option>';
      select.disabled = true;
    } else if (this.recipe && !this.routeOptions.length) {
      select.innerHTML = '<option value="">当前工艺没有配置工序</option>';
      select.disabled = true;
    } else if (!this.routeOptions.length) {
      select.innerHTML = '<option value="">请选择工艺</option>';
      select.disabled = true;
    } else {
      select.innerHTML = [
        '<option value="">请选择工序</option>',
        ...this.routeOptions.map((step) => {
          const code = cleanText(step.step_no);
          return `<option value="${escapeHtml(code)}">${escapeHtml(stepLabel(step))}</option>`;
        }),
      ].join("");
      select.value = this.selectedStep;
      select.disabled = this.submitting || this.trayLoading;
    }
  }

  _buildProgressState() {
    const busy = this.submitting || this.trayLoading;
    const hasProduct = Boolean(this.selectedProduct);
    const hasProcess = Boolean(this.selectedProcess);
    const hasStep = Boolean(this.selectedStep);
    const productRecord = hasProduct
      ? this.master.components.find((item) => cleanText(item.component_code) === this.selectedProduct)
      : null;
    const productValue = hasProduct ? productLabel(productRecord || { component_code: this.selectedProduct }) : "";
    const processRecord = hasProcess
      ? this.processOptions.find((item) => cleanText(item.process_code) === this.selectedProcess)
      : null;
    const processValue = hasProcess ? processLabel(processRecord || { process_code: this.selectedProcess }) : "";
    const stepRecord = hasStep
      ? this.routeOptions.find((item) => cleanText(item.step_no) === this.selectedStep)
      : null;
    const stepValue = hasStep ? stepLabel(stepRecord || { step_no: this.selectedStep }) : "";

    let product;
    if (!this.masterReady) {
      product = { label: "产品型号", value: "", status: "加载中...", state: "pending", clickable: false };
    } else if (!this.available) {
      product = { label: "产品型号", value: "", status: "待维护", state: "pending", clickable: false };
    } else if (hasProduct) {
      product = { label: "产品型号", value: productValue, status: "已完成", state: "done", clickable: !busy };
    } else {
      product = { label: "产品型号", value: "", status: "当前步骤", state: "current", clickable: !busy };
    }

    let process;
    if (!this.available || !hasProduct) {
      process = { label: "工艺", value: "", status: "待前置", state: "pending", clickable: false };
    } else if (hasProcess) {
      process = { label: "工艺", value: processValue, status: "已完成", state: "done", clickable: !busy };
    } else if (this.processLoading) {
      process = { label: "工艺", value: "", status: "读取中...", state: "current", clickable: false };
    } else if (!this.processOptions.length) {
      process = { label: "工艺", value: "", status: "无可用工艺", state: "pending", clickable: false };
    } else {
      process = { label: "工艺", value: "", status: "当前步骤", state: "current", clickable: !busy };
    }

    let step;
    if (!this.available || !hasProcess) {
      step = { label: "工序", value: "", status: "待前置", state: "pending", clickable: false };
    } else if (hasStep) {
      step = { label: "工序", value: stepValue, status: "已完成", state: "done", clickable: !busy };
    } else if (this.routeLoading) {
      step = { label: "工序", value: "", status: "读取中...", state: "current", clickable: false };
    } else if (this.recipe && !this.routeOptions.length) {
      step = { label: "工序", value: "", status: "无可用工序", state: "pending", clickable: false };
    } else if (!this.routeOptions.length) {
      step = { label: "工序", value: "", status: "待前置", state: "pending", clickable: false };
    } else {
      step = { label: "工序", value: "", status: "当前步骤", state: "current", clickable: !busy };
    }

    let tray;
    if (!this.available || !hasStep) {
      tray = { value: "待确定", clickable: false, status: "待选择工序" };
    } else if (!this.trayMode) {
      tray = { value: "无载具", clickable: false, status: "当前工序不使用载具" };
    } else {
      const models = this.allowedTrayModels.length ? this.allowedTrayModels.join(" / ") : "待确定";
      tray = { value: models, clickable: !busy, status: `当前载具型号 ${models}` };
    }

    return { nodes: { product, process, step }, tray };
  }

  _renderProgress() {
    const progress = this._buildProgressState();
    if (this.elements.configCard) this.elements.configCard.classList.toggle("is-collapsed", !this.configExpanded);
    if (this.elements.configToggle) {
      this.elements.configToggle.setAttribute("aria-expanded", String(this.configExpanded));
    }
    if (this.elements.configToggleLabel) {
      this.elements.configToggleLabel.textContent = this.configExpanded ? "收起配置" : "展开配置";
    }
    if (this.elements.configBody) this.elements.configBody.hidden = !this.configExpanded;

    this.elements.contextNodes.forEach((node) => {
      const info = progress.nodes[node.dataset.contextNode];
      if (!info) return;
      node.classList.toggle("is-done", info.state === "done");
      node.classList.toggle("is-current", info.state === "current");
      node.classList.toggle("is-pending", info.state === "pending");
      node.dataset.progressState = info.state;
      node.disabled = !info.clickable;
      const valueEl = node.querySelector("[data-context-value]");
      if (valueEl) {
        valueEl.textContent = info.value || "";
        valueEl.hidden = !info.value;
      }
      const action = info.clickable ? "，点击跳转到对应输入框" : "";
      const labelText = info.value ? `${info.label} ${info.value}` : info.label;
      node.setAttribute("aria-label", `${labelText}：${info.status}${action}`);
      node.title = `${info.value ? `${info.label}：${info.value}` : info.label}（${info.status}）`;
    });

    if (this.elements.trayModel) this.elements.trayModel.textContent = progress.tray.value;
    if (this.elements.traySummary) {
      this.elements.traySummary.disabled = !progress.tray.clickable;
      const action = progress.tray.clickable ? "，点击跳转到载具扫码输入框" : "";
      this.elements.traySummary.setAttribute("aria-label", `当前载具型号：${progress.tray.value}${action}`);
      this.elements.traySummary.title = `当前载具型号：${progress.tray.value}`;
    }
  }

  _renderScanStatus() {
    const hasEligibleTrays = this._hasEligibleTrays(this.allowedTrayModels);
    const freeSlots = this.slots.filter((slot) => slot.enabled && !slot.occupied);
    const hasFreeSlot = freeSlots.length > 0;
    const refillCount = this.activeTray && this.trayMode && this.trayActiveCount > 0 && !this.submitted
      ? freeSlots.length
      : 0;

    if (this.elements.trayStatus) {
      let status = "等待扫描载具";
      let className = "wb-tray-status";
      if (this.trayLoading) {
        status = "正在检查载具占用...";
      } else if (this.submitted && this.activeTray) {
        status = `载具 ${cleanText(this.activeTray.traycode)} 本批已入站，等待扫描下一载具`;
        className += " is-success";
      } else if (this.activeTray) {
        status = `当前载具 ${cleanText(this.activeTray.traycode)}，载荷 ${this.capacity}`;
        if (refillCount > 0) status += `，可补位 ${refillCount}`;
        className += " is-active";
      } else if (!hasEligibleTrays) {
        status = "没有匹配当前工序载具型号的启用载具";
        className += " is-warning";
      }
      this.elements.trayStatus.textContent = status;
      this.elements.trayStatus.className = className;
    }

    if (this.elements.scanHint) {
      let hint = "选择产品、工艺和工序后开始扫描";
      if (!this.available) {
        hint = "请先维护产品和工艺配置";
      } else if (!this.selectedProduct) {
        hint = "请选择产品型号";
      } else if (!this.selectedProcess) {
        hint = "请选择工艺";
      } else if (!this.selectedStep) {
        hint = "请选择工序";
      } else if (!this.trayMode) {
        hint = "该工序未配置载具型号：按无载具工件逐个入站。";
      } else if (this.submitted && this.activeTray) {
        hint = `载具 ${cleanText(this.activeTray.traycode)} 本批已入站，扫描下一载具继续`;
      } else if (this.activeTray && !hasFreeSlot) {
        const hasDisabledFree = this.slots.some((slot) => !slot.occupied && !slot.enabled);
        hint = hasDisabledFree
          ? `载具 ${cleanText(this.activeTray.traycode)} 当前没有启用的空仓位，请勾选仓位后继续`
          : `载具 ${cleanText(this.activeTray.traycode)} 已满，请扫描新载具或使用载具解绑`;
      } else if (this.activeTray && refillCount > 0) {
        hint = `载具 ${cleanText(this.activeTray.traycode)} 已入站，可补位 ${refillCount} 个仓位；请在空仓位补充工件条码`;
      } else if (this.activeTray) {
        hint = `载具 ${cleanText(this.activeTray.traycode)}：在空白槽位扫描工件条码`;
      } else if (!hasEligibleTrays) {
        hint = "没有匹配当前工序载具型号的启用载具";
      } else {
        hint = "扫描载具号后按其载荷生成扫描仓位";
      }
      this.elements.scanHint.textContent = hint;
    }
  }

  _renderSlots() {
    const host = this.elements.slotsHost;
    if (!host) return;
    const effectiveColumns = this.capacity > 0 ? Math.max(1, Math.min(this.columns, this.capacity)) : 1;
    host.style.setProperty("--wb-slot-cols", String(effectiveColumns));
    if (!this.selectedStep) {
      const message = this.masterReady && !this.available
        ? "暂无可入站工件，请先维护组件与工艺配置"
        : "选择工序后显示扫描仓位";
      host.innerHTML = renderEmpty(message, true);
      return;
    }
    if (this.trayMode && !this.activeTray) {
      const message = this._hasEligibleTrays(this.allowedTrayModels)
        ? "扫描载具后按载具载荷生成扫描仓位"
        : "当前工序没有匹配载具型号的启用载具";
      host.innerHTML = renderEmpty(message, true);
      return;
    }
    if (!this.capacity) {
      host.innerHTML = renderEmpty("当前没有可用扫描仓位", true);
      return;
    }
    const editable = canOperate();
    const waitingTray = this.trayMode && !this.activeTray;
    const cards = this.slots.map((slot) => {
      const inputDisabled = !editable || this.submitting || this.submitted || !slot.enabled || slot.occupied || waitingTray;
      const checkboxDisabled = !editable || this.submitting || this.submitted || slot.occupied || waitingTray;
      let status = "等待条码";
      if (slot.occupied) status = "已占用";
      else if (this.submitted && slot.enabled) status = "已入站";
      else if (!slot.enabled) status = "未启用";
      else if (waitingTray) status = "等待载具";
      else if (cleanText(slot.value)) status = "待入站";
      const classes = [
        "wb-slot",
        slot.occupied ? "is-occupied" : "",
        this.submitted && slot.enabled && !slot.occupied ? "is-submitted" : "",
        slot.enabled ? "" : "is-off",
      ].filter(Boolean).join(" ");
      return `<article class="${classes}" data-slot-card="${slot.index}">
        <div class="wb-slot__head">
          <span class="wb-slot__index">仓位 ${slot.index + 1}</span>
          <label class="wb-slot__enable">
            <input type="checkbox" data-slot-enabled="${slot.index}" ${slot.enabled ? "checked" : ""} ${checkboxDisabled ? "disabled" : ""}>
            <span>启用</span>
          </label>
        </div>
        <input class="wb-barcode-input" type="text" data-slot-input="${slot.index}" value="${escapeHtml(slot.value)}" placeholder="扫描工件条码" autocomplete="off" spellcheck="false" aria-label="仓位 ${slot.index + 1} 工件条码" ${inputDisabled ? "disabled" : ""}>
        <div class="wb-slot__status">${status}</div>
      </article>`;
    }).join("");
    host.innerHTML = cards;
  }

  render() {
    setAlert(this.elements.alert, this.alert, this.alertTone);

    this._populateProductSelect();
    this._renderProcessOptions();
    this._renderStepOptions();
    this._renderProgress();

    if (this.elements.trayRow) this.elements.trayRow.hidden = !this.trayMode;
    if (this.elements.trayInput) {
      if (this.elements.trayInput.value !== this.trayInputValue) this.elements.trayInput.value = this.trayInputValue;
      this.elements.trayInput.disabled = !canOperate() || !this.available || this.submitting || this.trayLoading;
    }
    if (this.elements.traySubmit) {
      this.elements.traySubmit.disabled = !canOperate() || !this.available || this.submitting || this.trayLoading;
    }
    this._renderScanStatus();

    if (this.elements.columnsControl) this.elements.columnsControl.hidden = !this.trayMode;
    this.elements.columnButtons.forEach((button) => {
      const active = Number(button.dataset.inboundColumns) === this.columns;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
      button.disabled = !this.trayMode || !this.available || this.submitting || this.trayLoading;
    });

    this._renderSlots();
    this._updateProgress();

    if (this.elements.clearButton) {
      this.elements.clearButton.disabled = !canOperate() || !this.available || this.submitting || this.capacity === 0;
    }
    setAlert(this.elements.errorEl, this.error, "error");
    setAlert(this.elements.successEl, this.message, "success");
    if (this.masterReady && !this.processLoading && !this.routeLoading && !this.trayLoading && !this.submitting) {
      this._persistDraft();
    }
  }
}
