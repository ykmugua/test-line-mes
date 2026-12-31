/** 统计页：筛选、总览、三个父详情页与子页签、ECharts 和表格 CSV 下载。 */
import { api } from "../shared/api.js";
import { debounce, escapeHtml, formatIsoDate, formatInt, formatPercent } from "../shared/format.js";
import {
  disposeChartsIn,
  renderHorizontalBar,
  renderLineChart,
  renderMultiLineChart,
  renderPieChart,
  renderStackedBarChart,
  renderStatisticsCharts,
} from "./charts.js";
import { renderDataTable } from "../shared/data-table.js";

const DETAIL_CONFIGS = {
  production: {
    title: "总生产数详情",
    tabs: ["overview", "products", "units", "records"],
  },
  pass: {
    title: "合格数量详情",
    tabs: ["overview", "products", "units", "records"],
  },
  fail: {
    title: "不良数量详情",
    tabs: ["overview", "reasons", "multidim", "records"],
  },
};

const MULTIDIM_DIMENSIONS = [
  { key: "component", label: "组件/产品型号" },
  { key: "device", label: "设备" },
  { key: "station", label: "工位" },
  { key: "fixture", label: "治具" },
  { key: "fixture_unit", label: "治具测试单元" },
  { key: "program", label: "程序" },
];

const DETAIL_TABLE_MAX_VISIBLE_ROWS = 10;

function addDays(date, days) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
}

function minuteValue(value) {
  const text = String(value || "");
  return text.length >= 16 ? text.slice(0, 16) : text;
}

function displayMinuteValue(value) {
  return minuteValue(value).replace("T", " ");
}

function metricCards(cards) {
  return cards.map(({ label, value, hint = "", modifier = "", detail = "" }) => {
    const clickable = detail ? " is-clickable" : "";
    const attrs = detail ? ` data-open-detail="${detail}" role="button" tabindex="0"` : "";
    return `
      <div class="kpi-card${clickable} ${modifier}"${attrs}>
        <span class="kpi-card__label">${escapeHtml(label)}</span>
        <strong class="kpi-card__value">${escapeHtml(value)}</strong>
        <span class="kpi-card__hint">${escapeHtml(hint)}</span>
      </div>`;
  }).join("");
}

function chartPanel(title, subtitle, chartId, extraClass = "chart-sm") {
  return `
    <section class="surface chart-panel">
      <div class="section-heading"><div><h3>${escapeHtml(title)}</h3><p>${escapeHtml(subtitle)}</p></div></div>
      <div id="${chartId}" class="chart ${extraClass}"></div>
    </section>`;
}

function detailTablePanel(title, subtitle) {
  return `
    <section class="surface detail-table-panel">
      <div class="section-heading"><div><h3>${escapeHtml(title)}</h3><p>${escapeHtml(subtitle)}</p></div></div>
      <div id="detail-table"></div>
    </section>`;
}

function detailTabLabel(parent, tab, stationMode) {
  if (tab === "overview") return "总览";
  if (tab === "products") return "按产品型号";
  if (tab === "units") return stationMode ? "按工位" : "按设备";
  if (tab === "reasons") return "按不良原因";
  if (tab === "multidim") return "多维分析";
  if (tab === "records") {
    if (parent === "production") return "生产明细";
    if (parent === "pass") return "合格明细";
    return "不良记录";
  }
  return tab;
}

function percent(metrics) {
  return formatPercent(metrics?.yield_rate);
}

function yieldRateText(metrics) {
  return Number(metrics?.production || 0) ? percent(metrics) : "--";
}

function failRateText(metrics) {
  if (!Number(metrics?.production || 0)) return "--";
  return formatPercent(100 - Number(metrics?.yield_rate || 0), 1);
}

function sharePercent(value, total) {
  return Number(total || 0) > 0 ? Number(value || 0) / Number(total) * 100 : 0;
}

function failRate(value) {
  return Number(value?.production || 0)
    ? 100 - Number(value?.yield_rate || 0)
    : 0;
}

export class StatisticsView {
  constructor(root, { onError } = {}) {
    this.root = root;
    this.onError = onError;
    this.loaded = false;
    this.optionsLoaded = false;
    this.loading = false;
    this.requestId = 0;
    this.route = { parent: null, tab: null };
    this.currentView = "overview";
    this.failureMultidim = {
      dimensions: null,
      selectedValues: {},
      filterKey: "",
      data: null,
      loading: false,
      error: "",
      requestId: 0,
      requestKey: "",
    };
    this.stats = {};
    this.filters = null;
    this.unit = "device";
    this.options = null;
    this.debouncedRefresh = debounce(() => this.refresh(), 650);
    this.elements = {
      presetButtons: [...root.querySelectorAll("[data-preset]")],
      startDate: root.querySelector("#stats-start-date"),
      endDate: root.querySelector("#stats-end-date"),
      process: root.querySelector("#stats-process"),
      component: root.querySelector("#stats-component"),
      step: root.querySelector("#stats-step"),
      unitButtons: [...root.querySelectorAll("[data-stats-unit]")],
      deviceLabel: root.querySelector("#stats-device-select-label"),
      device: root.querySelector("#stats-device"),
      refresh: root.querySelector("#stats-refresh"),
      meta: root.querySelector("#stats-meta"),
      trendHint: root.querySelector("#stats-trend-hint"),
      kpis: root.querySelector("#stats-kpis"),
      overview: root.querySelector("#stats-overview"),
      detail: root.querySelector("#stats-detail"),
      deviceRankingTitle: root.querySelector("#stats-device-ranking-title"),
      deviceRankingSubtitle: root.querySelector("#stats-device-ranking-subtitle"),
      charts: {
        deviceBar: root.querySelector("#chart-device-bar"),
        failureBar: root.querySelector("#chart-failure-bar"),
        trend: root.querySelector("#chart-trend"),
      },
    };
    this._syncUnitUI();
    this._bind();
  }

  _bind() {
    this.elements.presetButtons.forEach((button) => {
      button.addEventListener("click", () => this._setPreset(button.dataset.preset, true));
    });
    this.elements.refresh?.addEventListener("click", () => this.refresh());
    this.elements.unitButtons.forEach((button) => {
      button.addEventListener("click", () => this._setUnit(button.dataset.statsUnit));
    });
    for (const input of [this.elements.startDate, this.elements.endDate]) {
      input?.addEventListener("change", () => this._markCustom());
    }
    this.root.addEventListener("click", (event) => {
      const multidimAllTrigger = event.target.closest("[data-multidim-all]");
      if (multidimAllTrigger && this.root.contains(multidimAllTrigger)) {
        event.preventDefault();
        this._selectAllFailureMultidimValues(multidimAllTrigger.dataset.multidimAll || "");
        return;
      }
      const openTrigger = event.target.closest("[data-open-detail]");
      if (openTrigger && this.root.contains(openTrigger)) {
        event.preventDefault();
        this._openDetailTrigger(openTrigger);
        return;
      }
      const tabTrigger = event.target.closest("[data-detail-tab]");
      if (tabTrigger && this.route.parent && this.root.contains(tabTrigger)) {
        event.preventDefault();
        this._showDetail(this.route.parent, tabTrigger.dataset.detailTab || "overview");
      }
    });
    this.root.addEventListener("change", (event) => {
      const dimensionInput = event.target.closest("[data-multidim-dimension]");
      if (dimensionInput && this.root.contains(dimensionInput)) {
        this._toggleFailureMultidimDimension(
          dimensionInput.dataset.multidimDimension || "",
          Boolean(dimensionInput.checked),
        );
        return;
      }
      const valueInput = event.target.closest("[data-multidim-value]");
      if (valueInput && this.root.contains(valueInput)) {
        this._toggleFailureMultidimValue(
          valueInput.dataset.dimension || "",
          valueInput.dataset.valueKey ?? "",
          Boolean(valueInput.checked),
        );
      }
    });
    this.root.addEventListener("keydown", (event) => {
      if (!["Enter", " "].includes(event.key)) return;
      const trigger = event.target.closest('[role="button"][data-open-detail]');
      if (!trigger) return;
      event.preventDefault();
      this._openDetailTrigger(trigger);
    });
  }

  _openDetailTrigger(trigger) {
    const target = trigger.dataset.openDetail;
    if (target === "overview") {
      this._showOverview();
      return;
    }
    this._showDetail(target, trigger.dataset.detailTab || "overview");
  }

  _failureMultidimFilterKey() {
    const filters = this.filters || this._filters();
    return JSON.stringify({
      start: filters.start || "",
      end: filters.end || "",
      process_code: filters.process_code || "",
      component_code: filters.component_code || "",
      step_no: filters.step_no || "",
      device_code: filters.device_code || "",
      unit: filters.unit || this.unit,
      station_no: filters.station_no ?? null,
    });
  }

  _prepareFailureMultidimState() {
    const state = this.failureMultidim;
    if (state.dimensions === null) {
      state.dimensions = [this._stationMode(this.stats) ? "station" : "device"];
    }
    const filterKey = this._failureMultidimFilterKey();
    if (state.filterKey !== filterKey) {
      state.filterKey = filterKey;
      state.selectedValues = {};
      state.data = null;
      state.loading = false;
      state.error = "";
      state.requestKey = "";
      state.requestId += 1;
    }
  }

  _failureMultidimMetadata() {
    const responseDimensions = new Map(
      (this.failureMultidim.data?.dimensions || []).map((item) => [item.key, item]),
    );
    return MULTIDIM_DIMENSIONS.map((item) => ({
      ...item,
      values: responseDimensions.get(item.key)?.values || [],
    }));
  }

  _failureMultidimResolvedPayload() {
    const state = this.failureMultidim;
    const dimensions = [...(state.dimensions || [])];
    if (!dimensions.length) return { error: "请至少选择一个分析维度" };
    const metadata = this._failureMultidimMetadata();
    const values = {};
    for (const dimension of dimensions) {
      const selected = state.selectedValues[dimension];
      if (!(selected instanceof Set)) continue;
      if (!selected.size) {
        const label = metadata.find((item) => item.key === dimension)?.label || dimension;
        return { error: `请为“${label}”至少选择一个值` };
      }
      const optionKeys = (metadata.find((item) => item.key === dimension)?.values || [])
        .map((item) => item.key);
      const selectedKeys = optionKeys.length
        ? optionKeys.filter((key) => selected.has(key))
        : [...selected];
      if (!selectedKeys.length) {
        const label = metadata.find((item) => item.key === dimension)?.label || dimension;
        return { error: `请为“${label}”重新选择有效值` };
      }
      values[dimension] = selectedKeys;
    }
    const filters = this.filters || this._filters();
    return {
      payload: {
        start: filters.start || "",
        end: filters.end || "",
        process_code: filters.process_code || null,
        component_code: filters.component_code || null,
        step_no: filters.step_no || null,
        device_code: filters.device_code || null,
        unit: filters.unit || this.unit,
        station_no: filters.station_no ?? null,
        dimensions,
        values,
      },
    };
  }

  _reconcileFailureMultidimSelections(data) {
    const state = this.failureMultidim;
    const optionKeysByDimension = new Map(
      (data?.dimensions || []).map((item) => [item.key, (item.values || []).map((value) => value.key)]),
    );
    for (const dimension of state.dimensions || []) {
      const selected = state.selectedValues[dimension];
      if (!(selected instanceof Set)) continue;
      const optionKeys = optionKeysByDimension.get(dimension) || [];
      const validKeys = new Set(optionKeys.filter((key) => selected.has(key)));
      if (!validKeys.size || validKeys.size === optionKeys.length) {
        state.selectedValues[dimension] = null;
      } else {
        state.selectedValues[dimension] = validKeys;
      }
    }
  }

  _rerenderFailureMultidim() {
    if (!this.loaded || this.route.parent !== "fail" || this.route.tab !== "multidim") return;
    disposeChartsIn(this.elements.detail);
    this._renderDetail("fail", "multidim", this.stats, { loadMultidim: false });
    window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  }

  async _ensureFailureMultidimLoaded() {
    if (this.route.parent !== "fail" || this.route.tab !== "multidim") return;
    const state = this.failureMultidim;
    const resolved = this._failureMultidimResolvedPayload();
    if (resolved.error) {
      state.requestId += 1;
      state.loading = false;
      state.error = resolved.error;
      state.requestKey = "";
      state.data = null;
      this._rerenderFailureMultidim();
      return;
    }
    const requestKey = JSON.stringify(resolved.payload);
    if (state.requestKey === requestKey && !state.error && (state.loading || state.data)) return;
    state.requestKey = requestKey;
    state.loading = true;
    state.error = "";
    const requestId = ++state.requestId;
    this._rerenderFailureMultidim();
    try {
      const data = await api.post("/api/ui/dashboard/statistics/multidim", resolved.payload);
      if (requestId !== state.requestId) return;
      state.loading = false;
      state.data = data || {};
      state.error = "";
      this._reconcileFailureMultidimSelections(state.data);
      this._rerenderFailureMultidim();
    } catch (error) {
      if (requestId !== state.requestId) return;
      state.loading = false;
      state.data = null;
      state.error = `读取多维分析失败：${error.message || error}`;
      this._rerenderFailureMultidim();
    }
  }

  _resetFailureMultidimRequest({ clearData = true } = {}) {
    const state = this.failureMultidim;
    state.requestId += 1;
    state.requestKey = "";
    state.loading = false;
    state.error = "";
    if (clearData) state.data = null;
  }

  _toggleFailureMultidimDimension(dimension, checked) {
    if (!MULTIDIM_DIMENSIONS.some((item) => item.key === dimension)) return;
    const state = this.failureMultidim;
    const current = state.dimensions || [];
    if (checked) {
      if (current.includes(dimension)) return;
      state.dimensions = [...current, dimension];
      if (!Object.prototype.hasOwnProperty.call(state.selectedValues, dimension)) {
        state.selectedValues[dimension] = null;
      }
    } else {
      if (!current.includes(dimension)) return;
      state.dimensions = current.filter((item) => item !== dimension);
      delete state.selectedValues[dimension];
    }
    this._resetFailureMultidimRequest();
    this._showDetail("fail", "multidim");
  }

  _toggleFailureMultidimValue(dimension, valueKey, checked) {
    const state = this.failureMultidim;
    if (!(state.dimensions || []).includes(dimension)) return;
    const metadata = this._failureMultidimMetadata().find((item) => item.key === dimension);
    const optionKeys = (metadata?.values || []).map((item) => item.key);
    if (!optionKeys.includes(valueKey)) return;
    let selected = state.selectedValues[dimension];
    if (!(selected instanceof Set)) selected = new Set(optionKeys);
    if (checked) selected.add(valueKey);
    else selected.delete(valueKey);
    state.selectedValues[dimension] = selected.size === optionKeys.length ? null : selected;
    this._resetFailureMultidimRequest();
    this._showDetail("fail", "multidim");
  }

  _selectAllFailureMultidimValues(dimension) {
    const state = this.failureMultidim;
    if (!(state.dimensions || []).includes(dimension)) return;
    state.selectedValues[dimension] = null;
    this._resetFailureMultidimRequest();
    this._showDetail("fail", "multidim");
  }

  _markCustom() {
    this.elements.presetButtons.forEach((button) => {
      button.classList.toggle("active", button.dataset.preset === "自定义");
    });
  }

  _setPreset(name, refresh = false) {
    const today = new Date();
    let start = today;
    let end = today;
    if (name === "昨日") {
      start = end = addDays(today, -1);
    } else if (name === "近7天") {
      start = addDays(today, -6);
    } else if (name === "近30天") {
      start = addDays(today, -29);
    } else if (name === "自定义") {
      this._markCustom();
      return;
    }
    this.elements.startDate.value = `${formatIsoDate(start)}T00:00`;
    this.elements.endDate.value = `${formatIsoDate(end)}T23:59`;
    this.elements.presetButtons.forEach((button) => {
      button.classList.toggle("active", button.dataset.preset === name);
    });
    if (refresh) this.refresh();
  }

  async ensureLoaded() {
    if (this.loaded) return;
    if (!this.elements.startDate.value || !this.elements.endDate.value) this._setPreset("近7天", false);
    if (!this.optionsLoaded) await this._loadOptions();
    await this.refresh();
  }

  async _loadOptions() {
    try {
      const options = await api.get("/api/ui/dashboard/statistics/options");
      this._populate(this.elements.process, options.process_codes || []);
      this._populate(this.elements.component, options.component_codes || []);
      this._populate(
        this.elements.step,
        (options.steps || []).map((item) => ({
          value: item.step_no,
          label: `${item.step_no} · ${item.step_name || ""}`.replace(/ ·$/, ""),
        })),
      );
      this.options = options;
      this._populateDeviceOptions();
      this.optionsLoaded = true;
    } catch (error) {
      this.onError?.(`读取统计筛选项失败：${error.message || error}`);
    }
  }

  _populate(select, items) {
    if (!select) return;
    select.innerHTML = '<option value="">全部</option>' + items.map((item) => {
      if (typeof item === "string") return `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`;
      return `<option value="${escapeHtml(item.value)}">${escapeHtml(item.label)}</option>`;
    }).join("");
  }

  _populateDeviceOptions() {
    const options = this.options || {};
    if (this.unit === "station") {
      this._populate(
        this.elements.device,
        (options.stations || []).map((item) => ({
          value: `${item.device_code}|${item.station_no}`,
          label: item.station_label || `${item.device_name || item.device_code} · 工位 ${Number(item.station_no || 0) + 1}`,
        })),
      );
      return;
    }
    this._populate(
      this.elements.device,
      (options.devices || []).map((item) => ({
        value: item.device_code,
        label: `${item.device_name || item.device_code} (${item.device_code})`,
      })),
    );
  }

  _syncUnitUI({ resetSelection = false } = {}) {
    const isStation = this.unit === "station";
    this.elements.unitButtons.forEach((button) => {
      const active = button.dataset.statsUnit === this.unit;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });
    if (this.elements.deviceLabel) this.elements.deviceLabel.textContent = isStation ? "工位" : "设备";
    this._populateDeviceOptions();
    if (resetSelection && this.elements.device) this.elements.device.value = "";
  }

  _setUnit(unit) {
    if (!["device", "station"].includes(unit) || unit === this.unit) return;
    this.unit = unit;
    this._syncUnitUI({ resetSelection: true });
    if (this.loaded) this.refresh();
  }

  _filters() {
    const unit = this.unit;
    const selected = this.elements.device?.value || "";
    let deviceCode = selected || null;
    let stationNo = null;
    if (unit === "station" && selected) {
      const [code, rawStation] = selected.split("|");
      deviceCode = code || null;
      stationNo = rawStation !== undefined && rawStation !== "" ? Number(rawStation) : null;
    }
    return {
      start: minuteValue(this.elements.startDate.value),
      end: minuteValue(this.elements.endDate.value),
      process_code: this.elements.process.value || null,
      component_code: this.elements.component.value || null,
      step_no: this.elements.step.value || null,
      device_code: deviceCode,
      unit,
      station_no: stationNo,
    };
  }

  async refresh() {
    const filters = this._filters();
    if (!filters.start || !filters.end) {
      this.onError?.("请选择统计开始时间和结束时间");
      return;
    }
    if (filters.end < filters.start) {
      this.onError?.("结束时间不能早于开始时间");
      return;
    }
    const requestId = ++this.requestId;
    this.loading = true;
    this.elements.refresh?.setAttribute("disabled", "disabled");
    this.elements.meta.textContent = "正在加载统计数据...";
    try {
      const stats = await api.get("/api/ui/dashboard/statistics", {
        start: filters.start,
        end: filters.end,
        process_code: filters.process_code,
        component_code: filters.component_code,
        step_no: filters.step_no,
        device_code: filters.device_code,
        unit: filters.unit,
        station_no: filters.station_no,
      });
      if (requestId !== this.requestId) return;
      this.loaded = true;
      this.stats = stats || {};
      this.filters = filters;
      this.elements.meta.textContent = `${displayMinuteValue(filters.start)} 至 ${displayMinuteValue(filters.end)} · 数据刷新于 ${new Date().toLocaleTimeString("zh-CN", { hour12: false })}`;
      if (this.route.parent) {
        const tabs = DETAIL_CONFIGS[this.route.parent]?.tabs || [];
        const tab = tabs.includes(this.route.tab) ? this.route.tab : "overview";
        this._showDetail(this.route.parent, tab);
      } else {
        this._showOverview();
      }
    } catch (error) {
      if (requestId === this.requestId) {
        this.elements.meta.textContent = "统计数据加载失败";
        this.onError?.(`读取统计数据失败：${error.message || error}`);
      }
    } finally {
      if (requestId === this.requestId) {
        this.loading = false;
        this.elements.refresh?.removeAttribute("disabled");
      }
    }
  }

  _showOverview() {
    this.route = { parent: null, tab: null };
    this.currentView = "overview";
    if (this.elements.detail) {
      disposeChartsIn(this.elements.detail);
      this.elements.detail.innerHTML = "";
      this.elements.detail.hidden = true;
    }
    if (this.elements.overview) this.elements.overview.hidden = false;
    this._renderOverview(this.stats);
    window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  }

  _showDetail(parent, tab = "overview") {
    const config = DETAIL_CONFIGS[parent];
    if (!config || !this.loaded) return;
    const nextTab = config.tabs.includes(tab) ? tab : "overview";
    this.route = { parent, tab: nextTab };
    this.currentView = parent;
    this.elements.overview.hidden = true;
    this.elements.detail.hidden = false;
    disposeChartsIn(this.elements.detail);
    this._renderDetail(parent, nextTab, this.stats);
    window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  }

  _renderOverview(stats) {
    const metrics = stats.range_metrics || {};
    const stationMode = this._stationMode(stats);
    this.elements.kpis.innerHTML = `
      <div class="kpi-card is-clickable" data-open-detail="production" data-detail-tab="overview" role="button" tabindex="0">
        <span class="kpi-card__label">总生产数</span>
        <strong class="kpi-card__value">${formatInt(metrics.production)}</strong>
        <span class="kpi-card__hint">区间内最终测试报告 · 查看详情</span>
      </div>
      <div class="kpi-card is-clickable" data-open-detail="pass" data-detail-tab="overview" role="button" tabindex="0">
        <span class="kpi-card__label">合格数量</span>
        <strong class="kpi-card__value text-success">${formatInt(metrics.pass_count)}</strong>
        <span class="kpi-card__rate">
          <span class="kpi-card__rate-label">合格率</span>
          <strong class="text-success">${escapeHtml(yieldRateText(metrics))}</strong>
        </span>
        <span class="kpi-card__hint">通过最终报告 · 查看详情</span>
      </div>
      <div class="kpi-card is-clickable" data-open-detail="fail" data-detail-tab="overview" role="button" tabindex="0">
        <span class="kpi-card__label">不良数量</span>
        <strong class="kpi-card__value text-danger">${formatInt(metrics.fail_count)}</strong>
        <span class="kpi-card__rate">
          <span class="kpi-card__rate-label">不合格率</span>
          <strong class="text-danger">${escapeHtml(failRateText(metrics))}</strong>
        </span>
        <span class="kpi-card__hint">失败最终报告 · 查看详情</span>
      </div>`;
    if (this.elements.deviceRankingTitle) {
      this.elements.deviceRankingTitle.textContent = stationMode ? "工位产量排行" : "设备产量排行";
    }
    if (this.elements.deviceRankingSubtitle) {
      this.elements.deviceRankingSubtitle.textContent = stationMode
        ? "按工位最终报告产量统计"
        : "按设备最终报告产量统计";
    }
    if (this.elements.trendHint) {
      this.elements.trendHint.textContent = stats.trend_granularity === "hour"
        ? "每小时总生产、合格与不良数量"
        : "每日总生产、合格与不良数量";
    }
    this._renderOverviewCharts(stats);
  }

  _renderOverviewCharts(stats) {
    renderStatisticsCharts({
      deviceBar: this.elements.charts.deviceBar,
      failureBar: this.elements.charts.failureBar,
      trend: this.elements.charts.trend,
    }, stats);
  }

  _detailHeader(parent, tab, stats) {
    const config = DETAIL_CONFIGS[parent];
    const stationMode = this._stationMode(stats);
    const tabLabel = detailTabLabel(parent, tab, stationMode);
    const tabs = config.tabs.map((key) => {
      const active = key === tab;
      return `
        <button class="detail-tab${active ? " active" : ""}" type="button" role="tab" data-detail-tab="${key}" aria-selected="${active ? "true" : "false"}" aria-controls="detail-tab-panel">${escapeHtml(detailTabLabel(parent, key, stationMode))}</button>`;
    }).join("");
    return `
      <div class="detail-head">
        <div>
          <button class="btn small" type="button" data-open-detail="overview">← 返回生产总览</button>
          <h2>${escapeHtml(config.title)}</h2>
          <p>MES 生产总览 / ${escapeHtml(config.title)} / ${escapeHtml(tabLabel)} · ${escapeHtml(this.elements.meta.textContent)}</p>
        </div>
      </div>
      <nav class="detail-tabs" role="tablist" aria-label="${escapeHtml(config.title)}页签">${tabs}</nav>`;
  }

  _renderDetail(parent, tab, stats, { loadMultidim = true } = {}) {
    if (parent === "fail" && tab === "multidim") this._prepareFailureMultidimState();
    const renderers = {
      "production:overview": () => this._renderProductionOverview(stats),
      "production:products": () => this._renderProductionProducts(stats),
      "production:units": () => this._renderProductionUnits(stats),
      "production:records": () => this._renderProductionRecords(stats),
      "pass:overview": () => this._renderPassOverview(stats),
      "pass:products": () => this._renderPassProducts(stats),
      "pass:units": () => this._renderPassUnits(stats),
      "pass:records": () => this._renderPassRecords(stats),
      "fail:overview": () => this._renderFailOverview(stats),
      "fail:reasons": () => this._renderFailReasons(stats),
      "fail:multidim": () => this._renderFailMultidim(stats),
      "fail:records": () => this._renderFailRecords(stats),
    };
    const renderer = renderers[`${parent}:${tab}`] || renderers[`${parent}:overview`];
    const content = renderer ? renderer() : "";
    this.elements.detail.innerHTML = `${this._detailHeader(parent, tab, stats)}
      <div id="detail-tab-panel" class="detail-tab-panel" role="tabpanel">${content}</div>`;
    this._renderDetailCharts(parent, tab, stats);
    this._renderDetailTable(parent, tab, stats);
    if (loadMultidim && parent === "fail" && tab === "multidim") {
      this._ensureFailureMultidimLoaded();
    }
  }

  _stationMode(stats = this.stats) {
    return ((stats?.filters || {}).unit || this.unit) === "station";
  }

  _deviceRows(stats) {
    const rows = this._stationMode(stats) ? (stats.stations || []) : (stats.devices || []);
    return [...rows].sort(
      (a, b) => Number(b?.range?.production || 0) - Number(a?.range?.production || 0),
    );
  }

  _deviceLabel(row, stationMode) {
    if (stationMode) {
      return row.station_label || `${row.device_name || row.device_code || ""} · 工位 ${Number(row.station_no || 0) + 1}`;
    }
    return row.device_name || row.device_code || "";
  }

  _failureDeviceRows(stats) {
    return this._stationMode(stats) ? (stats.failure_by_station || []) : (stats.failure_by_device || []);
  }

  _failureRecordLabel(row) {
    const device = row.device_name || row.device_code || "";
    return `${device} · 工位 ${Number(row.station_no || 0) + 1}`;
  }

  _failureStepsTotal(stats) {
    return (stats.failures || []).reduce(
      (sum, row) => sum + Number(row.count || 0),
      0,
    );
  }

  _deviceTrendTitles(isHourly, stationMode) {
    if (stationMode) {
      return {
        title: isHourly ? "各工位每小时产量趋势" : "各工位每日产量趋势",
        subtitle: isHourly ? "按工位对比每小时产量" : "按工位对比每日产量",
        empty: isHourly ? "暂无工位每小时产量数据" : "暂无工位每日产量数据",
      };
    }
    return {
      title: isHourly ? "各设备每小时产量趋势" : "各设备每日产量趋势",
      subtitle: isHourly ? "按设备对比每小时产量" : "按设备对比每日产量",
      empty: isHourly ? "暂无设备每小时产量数据" : "暂无设备每日产量数据",
    };
  }

  _productRows(stats) {
    return [...(stats.products || [])].sort(
      (a, b) => Number(b?.range?.production || 0) - Number(a?.range?.production || 0),
    );
  }

  _renderProductionOverview(stats) {
    const metrics = stats.range_metrics || {};
    const isHourly = stats.trend_granularity === "hour";
    const stationMode = this._stationMode(stats);
    const devices = this._deviceRows(stats);
    const products = this._productRows(stats);
    const dailyCount = Math.max((stats.daily || []).length, 1);
    const cards = metricCards([
      { label: "总生产数量", value: formatInt(metrics.production), hint: "最终报告去重" },
      { label: "涉及产品型号", value: formatInt(products.length), hint: "区间内有报告" },
      { label: stationMode ? "涉及工位" : "涉及设备", value: formatInt(devices.length), hint: "区间内有报告" },
      { label: "日均生产数量", value: formatInt(Number(metrics.production || 0) / dailyCount), hint: "按有数据天数均摊" },
    ]);
    return `
      <div class="stats-kpi-grid">${cards}</div>
      ${chartPanel(
        isHourly ? "每小时生产数量趋势" : "每日生产数量趋势",
        isHourly ? "按小时汇总最终报告" : "按日期汇总最终报告",
        "detail-chart-production-daily",
        "chart-lg",
      )}`;
  }

  _renderProductionProducts(stats) {
    return `
      <div class="detail-chart-grid">
        ${chartPanel("各产品型号生产数量", "按最终报告产量从高到低", "detail-chart-production-product")}
        ${chartPanel("产品型号产量占比", "产品型号拆分 · 按最终报告产量", "detail-chart-production-product-pie")}
      </div>
      ${detailTablePanel("产品型号生产统计", "产量、占比、合格与不良")}`;
  }

  _renderProductionUnits(stats) {
    const stationMode = this._stationMode(stats);
    const isHourly = stats.trend_granularity === "hour";
    const unitText = stationMode ? "工位" : "设备";
    const trendTitles = this._deviceTrendTitles(isHourly, stationMode);
    return `
      <div class="detail-chart-grid">
        ${chartPanel(`各${unitText}生产数量排行`, "产量从高到低", "detail-chart-production-device")}
        ${chartPanel(`各${unitText}占生产总数比率`, "占生产总数比例", "detail-chart-production-pie")}
      </div>
      ${chartPanel(trendTitles.title, trendTitles.subtitle, "detail-chart-devices-trend", "chart-lg")}
      ${detailTablePanel(`${unitText}生产统计`, "产量、占比、合格与不良")}`;
  }

  _renderProductionRecords(stats) {
    const unitText = this._stationMode(stats) ? "工位" : "设备";
    return detailTablePanel("生产明细", `${unitText} × 产品型号 · 聚合明细`);
  }

  _renderPassOverview(stats) {
    const metrics = stats.range_metrics || {};
    const isHourly = stats.trend_granularity === "hour";
    const cards = metricCards([
      { label: "合格总数", value: formatInt(metrics.pass_count), hint: "最终报告通过" },
      { label: "合格率", value: percent(metrics), hint: "合格数 / 总生产数" },
      { label: "生产总数", value: formatInt(metrics.production), hint: "最终报告去重" },
      { label: "不良数量", value: formatInt(metrics.fail_count), hint: "失败最终报告" },
    ]);
    return `
      <div class="stats-kpi-grid">${cards}</div>
      ${chartPanel(
        isHourly ? "每小时合格数量趋势" : "每日合格数量趋势",
        isHourly ? "按小时汇总合格最终报告" : "按日期汇总合格最终报告",
        "detail-chart-pass-daily",
        "chart-lg",
      )}`;
  }

  _renderPassProducts(stats) {
    return `
      <div class="detail-chart-grid">
        ${chartPanel("各产品型号合格数量排行", "按合格数量从高到低", "detail-chart-pass-product")}
        ${chartPanel("各产品型号合格数量占合格总数比率", "占合格总数比例", "detail-chart-pass-product-pie")}
      </div>
      ${detailTablePanel("产品型号合格统计", "合格数、占比与型号合格率")}`;
  }

  _renderPassUnits(stats) {
    const unitText = this._stationMode(stats) ? "工位" : "设备";
    return `
      <div class="detail-chart-grid">
        ${chartPanel(`各${unitText}合格数量排行`, "按合格数量从高到低", "detail-chart-pass-device")}
        ${chartPanel(`各${unitText}合格数量占合格总数比率`, "占合格总数比例", "detail-chart-pass-pie")}
      </div>
      ${detailTablePanel(`${unitText}合格统计`, "合格数、占比与合格率")}`;
  }

  _renderPassRecords(stats) {
    const unitText = this._stationMode(stats) ? "工位" : "设备";
    return detailTablePanel("合格明细", `${unitText} × 产品型号 · 聚合明细`);
  }

  _renderFailOverview(stats) {
    const metrics = stats.range_metrics || {};
    const isHourly = stats.trend_granularity === "hour";
    const stationMode = this._stationMode(stats);
    const failures = stats.failures || [];
    const failureRows = this._failureDeviceRows(stats);
    const failureRate = Number(metrics.production || 0)
      ? Number(metrics.fail_count || 0) / Number(metrics.production) * 100
      : 0;
    const cards = metricCards([
      { label: "不良总数", value: formatInt(metrics.fail_count), hint: "失败最终报告" },
      { label: "失败步骤次数", value: formatInt(this._failureStepsTotal(stats)), hint: "按失败步骤计数" },
      { label: "不良率", value: formatPercent(failureRate, 2), hint: "不良数 / 总生产数" },
      { label: stationMode ? "涉及工位" : "涉及设备", value: formatInt(failureRows.length), hint: stationMode ? "有不良记录的工位" : "有不良记录的设备" },
      { label: "主要不良原因", value: String(failures[0]?.reason || "--"), hint: `按失败步骤计数 · ${formatInt(failures[0]?.count || 0)} 次` },
    ]);
    return `
      <div class="stats-kpi-grid stats-kpi-grid--5">${cards}</div>
      <p class="detail-note">按失败步骤计数，单条不良报告可能有多个失败步骤；因此失败步骤次数可能大于不良总数。</p>
      ${chartPanel(
        isHourly ? "每小时不良数量趋势" : "每日不良数量趋势",
        isHourly ? "按小时汇总失败最终报告" : "按日期汇总失败最终报告",
        "detail-chart-fail-daily",
        "chart-lg",
      )}`;
  }

  _renderFailReasons(stats) {
    return `
      <div class="detail-chart-grid">
        ${chartPanel("不良原因数量排行", "按失败步骤计数 · TOP 8", "detail-chart-failures-bar")}
        ${chartPanel("不良原因占比", "按失败步骤计数 · 失败步骤分布", "detail-chart-failures-pie")}
      </div>
      ${detailTablePanel("不良原因统计", "按失败步骤计数 · 原因次数可大于不良总数")}`;
  }

  _renderFailMultidim(stats) {
    const state = this.failureMultidim;
    const selectedDimensions = state.dimensions || [];
    const metadata = this._failureMultidimMetadata();
    const dimensionControls = metadata.map((item) => {
      const checked = selectedDimensions.includes(item.key);
      return `
        <label class="multidim-check">
          <input type="checkbox" data-multidim-dimension="${escapeHtml(item.key)}" ${checked ? "checked" : ""}>
          <span>${escapeHtml(item.label)}</span>
        </label>`;
    }).join("");
    const valueGroups = selectedDimensions.map((dimension) => {
      const item = metadata.find((entry) => entry.key === dimension);
      if (!item) return "";
      const selected = state.selectedValues[dimension];
      const options = (item.values || []).map((value) => {
        const checked = !(selected instanceof Set) || selected.has(value.key);
        return `
          <label class="multidim-value-option">
            <input type="checkbox" data-multidim-value data-dimension="${escapeHtml(dimension)}" data-value-key="${escapeHtml(value.key)}" ${checked ? "checked" : ""}>
            <span>${escapeHtml(value.label)}</span>
          </label>`;
      }).join("");
      const emptyText = state.loading || !state.data ? "正在加载可选值..." : "暂无可选值";
      return `
        <fieldset class="multidim-value-group">
          <legend>
            <span>${escapeHtml(item.label)}值</span>
            <button class="multidim-link-btn" type="button" data-multidim-all="${escapeHtml(dimension)}">全选</button>
          </legend>
          <div class="multidim-value-options">${options || `<span class="multidim-empty-values">${emptyText}</span>`}</div>
        </fieldset>`;
    }).join("");

    let resultHtml = "";
    if (state.error) {
      resultHtml = `<section class="surface multidim-state multidim-state--error">${escapeHtml(state.error)}</section>`;
    } else if (state.loading || !state.data) {
      resultHtml = `<section class="surface multidim-state">正在加载多维分析...</section>`;
    } else {
      const data = state.data;
      const groups = data.groups || [];
      resultHtml = `
        <div class="multidim-summary">
          <span>实际组合 <strong>${formatInt(groups.length)}</strong> 个</span>
          <span>失败最终报告 <strong>${formatInt(data.total_failure_reports)}</strong> 个</span>
          <span>失败步骤 <strong>${formatInt(data.total_failure_steps)}</strong> 次</span>
        </div>
        <div class="detail-chart-grid">
          ${chartPanel("各组合不良数量排行", "按失败最终报告数从高到低 · 图表最多 10 组 + 其他", "detail-chart-multidim-bar")}
          ${chartPanel("各组合不良数量占不良总数比率", "按失败最终报告数统计", "detail-chart-multidim-pie")}
        </div>
        <div class="detail-chart-grid">
          ${chartPanel("各组合的各不良原因占比", "100% 堆叠 · 按失败步骤计数", "detail-chart-multidim-reason-share")}
          ${chartPanel("各不良原因在各组合上的分布", "按失败步骤次数", "detail-chart-multidim-reason-distribution")}
        </div>
        ${detailTablePanel("组合明细", `实际组合 ${formatInt(groups.length)} 个 · 表格保留全部组合`)}`;
    }

    return `
      <section id="detail-multidim-controls" class="surface multidim-controls-panel">
        <div class="section-heading">
          <div>
            <h3>分析维度</h3>
            <p>选择维度用于分组，按勾选顺序拼接组合标签。</p>
          </div>
        </div>
        <div class="multidim-dimension-options" role="group" aria-label="分析维度">${dimensionControls}</div>
        <p class="multidim-hint">选择维度是分组；选择值是限制该维度参与组合的值，不会改变顶部全局筛选。每个维度默认全选全部值；同一维度多值为 OR，跨维度为 AND。</p>
        <div class="multidim-value-controls">
          ${valueGroups || '<p class="multidim-empty-values">请至少选择一个分析维度。</p>'}
        </div>
      </section>
      ${resultHtml}`;
  }

  _renderFailRecords(stats) {
    const unitText = this._stationMode(stats) ? "工位" : "设备";
    return detailTablePanel("不良记录", `${unitText}失败记录与失败步骤`);
  }

  _renderDetailCharts(parent, tab, stats) {
    const detail = this.elements.detail;
    const isHourly = stats.trend_granularity === "hour";
    const stationMode = this._stationMode(stats);
    const trendRows = isHourly ? (stats.hourly || []) : (stats.daily || []);
    const devices = this._deviceRows(stats);
    const products = this._productRows(stats);
    const deviceEmpty = stationMode ? "暂无工位产量数据" : "暂无设备产量数据";

    if (parent === "production" && tab === "overview") {
      renderLineChart(
        detail.querySelector("#detail-chart-production-daily"),
        trendRows,
        [["production", "生产数量", "#2563eb"]],
        "暂无生产趋势数据",
      );
    } else if (parent === "production" && tab === "products") {
      renderHorizontalBar(
        detail.querySelector("#detail-chart-production-product"),
        products.map((row) => row.component_code || ""),
        products.map((row) => Number(row?.range?.production || 0)),
        "#60a5fa",
        "暂无产品产量数据",
      );
      renderPieChart(
        detail.querySelector("#detail-chart-production-product-pie"),
        products.map((row) => row.component_code || ""),
        products.map((row) => Number(row?.range?.production || 0)),
        "暂无产品产量数据",
      );
    } else if (parent === "production" && tab === "units") {
      renderHorizontalBar(
        detail.querySelector("#detail-chart-production-device"),
        devices.map((row) => this._deviceLabel(row, stationMode)),
        devices.map((row) => Number(row?.range?.production || 0)),
        "#2563eb",
        deviceEmpty,
      );
      renderPieChart(
        detail.querySelector("#detail-chart-production-pie"),
        devices.map((row) => this._deviceLabel(row, stationMode)),
        devices.map((row) => Number(row?.range?.production || 0)),
        deviceEmpty,
      );
      this._renderUnitProductionTrend("#detail-chart-devices-trend", stats, devices, stationMode);
    } else if (parent === "pass" && tab === "overview") {
      renderLineChart(
        detail.querySelector("#detail-chart-pass-daily"),
        trendRows,
        [["pass_count", "合格数量", "#16a34a"]],
        "暂无合格趋势数据",
      );
    } else if (parent === "pass" && tab === "products") {
      const sortedProducts = [...products].sort(
        (a, b) => Number(b?.range?.pass_count || 0) - Number(a?.range?.pass_count || 0),
      );
      renderHorizontalBar(
        detail.querySelector("#detail-chart-pass-product"),
        sortedProducts.map((row) => row.component_code || ""),
        sortedProducts.map((row) => Number(row?.range?.pass_count || 0)),
        "#4ade80",
        "暂无产品合格数据",
      );
      renderPieChart(
        detail.querySelector("#detail-chart-pass-product-pie"),
        sortedProducts.map((row) => row.component_code || ""),
        sortedProducts.map((row) => Number(row?.range?.pass_count || 0)),
        "暂无产品合格数据",
      );
    } else if (parent === "pass" && tab === "units") {
      const sortedDevices = [...devices].sort(
        (a, b) => Number(b?.range?.pass_count || 0) - Number(a?.range?.pass_count || 0),
      );
      const passEmpty = stationMode ? "暂无工位合格数据" : "暂无设备合格数据";
      renderHorizontalBar(
        detail.querySelector("#detail-chart-pass-device"),
        sortedDevices.map((row) => this._deviceLabel(row, stationMode)),
        sortedDevices.map((row) => Number(row?.range?.pass_count || 0)),
        "#16a34a",
        passEmpty,
      );
      renderPieChart(
        detail.querySelector("#detail-chart-pass-pie"),
        sortedDevices.map((row) => this._deviceLabel(row, stationMode)),
        sortedDevices.map((row) => Number(row?.range?.pass_count || 0)),
        passEmpty,
      );
    } else if (parent === "fail" && tab === "overview") {
      renderLineChart(
        detail.querySelector("#detail-chart-fail-daily"),
        trendRows,
        [["fail_count", "不良数量", "#dc2626"]],
        "暂无不良趋势数据",
      );
    } else if (parent === "fail" && tab === "reasons") {
      const failures = stats.failures || [];
      renderHorizontalBar(
        detail.querySelector("#detail-chart-failures-bar"),
        failures.slice(0, 8).map((row) => row.reason || ""),
        failures.slice(0, 8).map((row) => Number(row.count || 0)),
        "#f59e0b",
        "暂无不良原因数据",
      );
      renderPieChart(
        detail.querySelector("#detail-chart-failures-pie"),
        failures.map((row) => row.reason || ""),
        failures.map((row) => Number(row.count || 0)),
        "暂无不良原因数据",
      );
    } else if (parent === "fail" && tab === "multidim") {
      this._renderFailureMultidimCharts();
    }
  }

  _renderUnitProductionTrend(selector, stats, devices, stationMode) {
    const isHourly = stats.trend_granularity === "hour";
    const labels = [];
    if (isHourly) {
      for (const item of stats.hourly || []) {
        const label = String(item.label || "");
        if (label) labels.push(label);
      }
    } else {
      const seen = new Set();
      for (const device of devices) {
        for (const item of device.daily || []) {
          const label = String(item.label || "");
          if (label && !seen.has(label)) {
            seen.add(label);
            labels.push(label);
          }
        }
      }
    }
    const series = devices.map((device) => {
      const rows = isHourly ? (device.hourly || []) : (device.daily || []);
      const byLabel = new Map(rows.map((item) => [String(item.label || ""), Number(item.production || 0)]));
      return {
        name: this._deviceLabel(device, stationMode),
        values: labels.map((label) => byLabel.get(label) || 0),
      };
    });
    renderMultiLineChart(
      this.elements.detail.querySelector(selector),
      labels,
      series,
      this._deviceTrendTitles(isHourly, stationMode).empty,
    );
  }

  _failureMultidimChartGroups(data) {
    const groups = [...(data?.groups || [])];
    if (groups.length <= 10) return groups;
    const topGroups = groups.slice(0, 10);
    const restGroups = groups.slice(10);
    let failureReports = 0;
    let failureSteps = 0;
    const reasonCounts = {};
    for (const group of restGroups) {
      failureReports += Number(group.failure_reports || 0);
      failureSteps += Number(group.failure_steps || 0);
      for (const [reason, count] of Object.entries(group.reasons || {})) {
        reasonCounts[reason] = (reasonCounts[reason] || 0) + Number(count || 0);
      }
    }
    const otherGroup = {
      key: "__other__",
      label: "其他",
      failure_reports: failureReports,
      failure_steps: failureSteps,
      reasons: Object.fromEntries(
        Object.entries(reasonCounts).sort((left, right) => (
          Number(right[1]) - Number(left[1]) || left[0].localeCompare(right[0], "zh-CN")
        )),
      ),
    };
    return [...topGroups, otherGroup];
  }

  _failureMultidimReasonModel(data) {
    const reasons = (data?.reasons || []).map((row) => String(row.reason || "")).filter(Boolean);
    const topReasons = reasons.slice(0, 8);
    const topReasonSet = new Set(topReasons);
    const hasOtherReason = reasons.length > 8;
    const categories = hasOtherReason && !topReasonSet.has("其他")
      ? [...topReasons, "其他"]
      : topReasons;
    return { categories, topReasonSet, hasOtherReason };
  }

  _failureMultidimReasonCount(group, reason, topReasonSet, hasOtherReason) {
    const counts = group?.reasons || {};
    if (reason === "其他" && hasOtherReason) {
      return Object.entries(counts).reduce((sum, [name, count]) => {
        if (!topReasonSet.has(name) || name === "其他") return sum + Number(count || 0);
        return sum;
      }, 0);
    }
    return Number(counts[reason] || 0);
  }

  _renderFailureMultidimCharts() {
    const detail = this.elements.detail;
    const data = this.failureMultidim.data;
    if (!data) return;
    const chartGroups = this._failureMultidimChartGroups(data);
    const labels = chartGroups.map((group) => group.label || "");
    const failureReports = chartGroups.map((group) => Number(group.failure_reports || 0));
    renderHorizontalBar(
      detail.querySelector("#detail-chart-multidim-bar"),
      labels,
      failureReports,
      "#dc2626",
      "暂无多维分析数据",
    );
    renderPieChart(
      detail.querySelector("#detail-chart-multidim-pie"),
      labels,
      failureReports,
      "暂无多维分析数据",
    );

    const { categories, topReasonSet, hasOtherReason } = this._failureMultidimReasonModel(data);
    const shareSeries = categories.map((reason) => ({
      name: reason,
      values: chartGroups.map((group) => {
        const total = Object.values(group.reasons || {}).reduce(
          (sum, count) => sum + Number(count || 0),
          0,
        );
        const count = this._failureMultidimReasonCount(group, reason, topReasonSet, hasOtherReason);
        return total > 0 ? Math.round(count / total * 1000) / 10 : 0;
      }),
    }));
    renderStackedBarChart(
      detail.querySelector("#detail-chart-multidim-reason-share"),
      labels,
      shareSeries,
      { emptyText: "暂无多维分析数据", percent: true },
    );

    const distributionSeries = chartGroups.map((group) => ({
      name: group.label || "",
      values: categories.map(
        (reason) => this._failureMultidimReasonCount(group, reason, topReasonSet, hasOtherReason),
      ),
    }));
    renderStackedBarChart(
      detail.querySelector("#detail-chart-multidim-reason-distribution"),
      categories,
      distributionSeries,
      { emptyText: "暂无多维分析数据" },
    );
  }

  _renderTable(container, options) {
    renderDataTable(container, {
      maxVisibleRows: DETAIL_TABLE_MAX_VISIBLE_ROWS,
      ...options,
    });
  }

  _renderDetailTable(parent, tab, stats) {
    const container = this.elements.detail.querySelector("#detail-table");
    if (!container) return;
    const stationMode = this._stationMode(stats);
    const unitText = stationMode ? "工位" : "设备";
    const metrics = stats.range_metrics || {};
    const devices = this._deviceRows(stats);
    const products = this._productRows(stats);
    const totalProduction = Number(metrics.production || 0);
    const totalPass = Number(metrics.pass_count || 0);
    const share = (value, total) => sharePercent(value, total);
    const countFormat = (value) => formatInt(value);
    const rateFormat = (value) => formatPercent(value, 2);

    if (parent === "production" && tab === "products") {
      this._renderTable(container, {
        columns: [
          { key: "component_code", label: "产品型号" },
          { key: "production", label: "生产数", format: countFormat },
          { key: "production_share", label: "占比", format: (value) => formatPercent(value, 1) },
          { key: "pass_count", label: "合格数", format: countFormat },
          { key: "yield_rate", label: "合格率", format: rateFormat },
          { key: "fail_count", label: "不良数", format: countFormat },
          { key: "fail_rate", label: "不良率", format: rateFormat },
        ],
        rows: products.map((row) => ({
          component_code: row.component_code || "",
          ...(row.range || {}),
          production_share: share(row?.range?.production, totalProduction),
          fail_rate: failRate(row.range),
        })),
        filename: "产品型号生产统计",
      });
    } else if (parent === "production" && tab === "units") {
      this._renderTable(container, {
        columns: [
          { key: "unit_label", label: unitText },
          { key: "production", label: "生产数", format: countFormat },
          { key: "production_share", label: "占比", format: (value) => formatPercent(value, 1) },
          { key: "pass_count", label: "合格数", format: countFormat },
          { key: "yield_rate", label: "合格率", format: rateFormat },
          { key: "fail_count", label: "不良数", format: countFormat },
          { key: "fail_rate", label: "不良率", format: rateFormat },
        ],
        rows: devices.map((row) => ({
          unit_label: this._deviceLabel(row, stationMode),
          ...(row.range || {}),
          production_share: share(row?.range?.production, totalProduction),
          fail_rate: failRate(row.range),
        })),
        filename: stationMode ? "工位生产统计" : "设备生产统计",
      });
    } else if (parent === "production" && tab === "records") {
      this._renderAggregateRows(container, stats, stationMode, "production", "总生产数明细");
    } else if (parent === "pass" && tab === "products") {
      this._renderTable(container, {
        columns: [
          { key: "component_code", label: "产品型号" },
          { key: "pass_count", label: "合格数", format: countFormat },
          { key: "pass_share", label: "占合格总数比例", format: (value) => formatPercent(value, 1) },
          { key: "yield_rate", label: "合格率", format: rateFormat },
          { key: "production", label: "生产数", format: countFormat },
          { key: "fail_count", label: "不良数", format: countFormat },
        ],
        rows: products.map((row) => ({
          component_code: row.component_code || "",
          ...(row.range || {}),
          pass_share: share(row?.range?.pass_count, totalPass),
        })),
        filename: "产品型号合格统计",
      });
    } else if (parent === "pass" && tab === "units") {
      this._renderTable(container, {
        columns: [
          { key: "unit_label", label: unitText },
          { key: "pass_count", label: "合格数", format: countFormat },
          { key: "pass_share", label: "占合格总数比例", format: (value) => formatPercent(value, 1) },
          { key: "yield_rate", label: "合格率", format: rateFormat },
          { key: "production", label: "生产数", format: countFormat },
          { key: "fail_count", label: "不良数", format: countFormat },
        ],
        rows: devices.map((row) => ({
          unit_label: this._deviceLabel(row, stationMode),
          ...(row.range || {}),
          pass_share: share(row?.range?.pass_count, totalPass),
        })),
        filename: stationMode ? "工位合格统计" : "设备合格统计",
      });
    } else if (parent === "pass" && tab === "records") {
      this._renderAggregateRows(container, stats, stationMode, "pass", "合格明细");
    } else if (parent === "fail" && tab === "reasons") {
      const failures = stats.failures || [];
      const stepsTotal = this._failureStepsTotal(stats);
      this._renderTable(container, {
        columns: [
          { key: "reason", label: "不良原因" },
          { key: "count", label: "失败步骤次数", format: countFormat },
          { key: "share", label: "占失败步骤比例", format: (value) => formatPercent(value, 1) },
        ],
        rows: failures.map((row) => ({
          reason: row.reason || "",
          count: Number(row.count || 0),
          share: share(row.count, stepsTotal),
        })),
        filename: "不良原因统计",
      });
    } else if (parent === "fail" && tab === "multidim") {
      const data = this.failureMultidim.data;
      if (!data) return;
      const rows = (data.groups || []).map((group) => ({
        label: group.label || "",
        failure_reports: Number(group.failure_reports || 0),
        failure_steps: Number(group.failure_steps || 0),
        reason_summary: Object.entries(group.reasons || {})
          .map(([reason, count]) => `${reason} ${formatInt(count)} 次`)
          .join("；") || "--",
      }));
      this._renderTable(container, {
        columns: [
          { key: "label", label: "组合标签" },
          { key: "failure_reports", label: "失败报告数", format: countFormat },
          { key: "failure_steps", label: "失败步骤次数", format: countFormat },
          { key: "reason_summary", label: "各不良原因次数" },
        ],
        rows,
        filename: "不良多维分析",
        emptyText: "暂无多维分析数据",
      });
    } else if (parent === "fail" && tab === "records") {
      const failureRows = stationMode
        ? (stats.failure_records || []).map((row) => ({ ...row, station: this._failureRecordLabel(row) }))
        : (stats.failure_records || []);
      const failureColumns = stationMode
        ? [
            { key: "time", label: "时间" },
            { key: "station", label: "工位" },
            { key: "component_code", label: "产品型号" },
            { key: "barcode", label: "工件条码" },
            { key: "test_item", label: "失败步骤" },
          ]
        : [
            { key: "time", label: "时间" },
            { key: "device_code", label: "设备" },
            { key: "component_code", label: "产品型号" },
            { key: "barcode", label: "工件条码" },
            { key: "test_item", label: "失败步骤" },
          ];
      this._renderTable(container, {
        columns: failureColumns,
        rows: failureRows,
        filename: "不良记录",
      });
    }
  }

  _renderAggregateRows(container, stats, stationMode, mode, filename) {
    const sourceRows = stationMode
      ? (stats.station_production_rows || [])
      : (stats.production_rows || []);
    const rows = sourceRows.map((row) => ({
      ...row,
      unit_label: stationMode
        ? (row.station_label || `${row.device_name || row.device_code || ""} · 工位 ${Number(row.station_no || 0) + 1}`)
        : (row.device_name || row.device_code || ""),
      component_code: row.component_code || "",
    }));
    if (mode === "production") {
      this._renderTable(container, {
        columns: [
          { key: "unit_label", label: stationMode ? "工位" : "设备" },
          { key: "component_code", label: "产品型号" },
          { key: "production", label: "生产数", format: (value) => formatInt(value) },
          { key: "pass_count", label: "合格数", format: (value) => formatInt(value) },
          { key: "fail_count", label: "不良数", format: (value) => formatInt(value) },
          { key: "yield_rate", label: "合格率", format: (value) => formatPercent(value, 2) },
        ],
        rows,
        filename,
      });
      return;
    }
    this._renderTable(container, {
      columns: [
        { key: "unit_label", label: stationMode ? "工位" : "设备" },
        { key: "component_code", label: "产品型号" },
        { key: "pass_count", label: "合格数", format: (value) => formatInt(value) },
        { key: "yield_rate", label: "合格率", format: (value) => formatPercent(value, 2) },
        { key: "production", label: "生产数", format: (value) => formatInt(value) },
        { key: "fail_count", label: "不良数", format: (value) => formatInt(value) },
      ],
      rows,
      filename,
    });
  }

  invalidate(topics = []) {
    if (!this.loaded) return;
    if (topics.includes("statistics") || topics.includes("metrics")) this.debouncedRefresh();
  }

  dispose() {
    disposeChartsIn(this.root);
  }
}
