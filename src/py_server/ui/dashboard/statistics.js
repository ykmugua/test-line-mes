/** 统计页：筛选、总览、六个详情钻取、ECharts 与表格 CSV 下载。 */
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

const DETAIL_TITLES = {
  production: "总生产数详情",
  pass: "合格数量详情",
  fail: "不良数量详情",
  products: "产品型号占比详情",
  devices: "设备产量排行详情",
  failures: "不良原因统计详情",
};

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

export class StatisticsView {
  constructor(root, { onError } = {}) {
    this.root = root;
    this.onError = onError;
    this.loaded = false;
    this.optionsLoaded = false;
    this.loading = false;
    this.requestId = 0;
    this.currentView = "overview";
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
        productPie: root.querySelector("#chart-product-pie"),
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
      const trigger = event.target.closest("[data-open-detail]");
      if (!trigger || !this.root.contains(trigger)) return;
      event.preventDefault();
      const view = trigger.dataset.openDetail;
      if (view === "overview") this._showOverview();
      else this._showDetail(view);
    });
    this.root.addEventListener("keydown", (event) => {
      if (!["Enter", " "].includes(event.key)) return;
      const trigger = event.target.closest(".kpi-card.is-clickable[data-open-detail]");
      if (!trigger) return;
      event.preventDefault();
      this._showDetail(trigger.dataset.openDetail);
    });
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
      if (this.currentView === "overview") this._showOverview();
      else this._showDetail(this.currentView);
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

  _showDetail(view) {
    if (!DETAIL_TITLES[view] || !this.loaded) return;
    this.currentView = view;
    this.elements.overview.hidden = true;
    this.elements.detail.hidden = false;
    disposeChartsIn(this.elements.detail);
    this._renderDetail(view, this.stats);
    window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  }

  _renderOverview(stats) {
    const metrics = stats.range_metrics || {};
    const stationMode = this._stationMode(stats);
    this.elements.kpis.innerHTML = `
      <div class="kpi-card is-clickable" data-open-detail="production" role="button" tabindex="0">
        <span class="kpi-card__label">总生产数</span>
        <strong class="kpi-card__value">${formatInt(metrics.production)}</strong>
        <span class="kpi-card__hint">区间内最终测试报告 · 查看详情</span>
      </div>
      <div class="kpi-card is-clickable" data-open-detail="pass" role="button" tabindex="0">
        <span class="kpi-card__label">合格数量</span>
        <strong class="kpi-card__value text-success">${formatInt(metrics.pass_count)}</strong>
        <span class="kpi-card__rate">
          <span class="kpi-card__rate-label">合格率</span>
          <strong class="text-success">${escapeHtml(yieldRateText(metrics))}</strong>
        </span>
        <span class="kpi-card__hint">通过最终报告 · 查看详情</span>
      </div>
      <div class="kpi-card is-clickable" data-open-detail="fail" role="button" tabindex="0">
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
        : "按最终报告产量统计";
    }
    if (this.elements.trendHint) {
      this.elements.trendHint.textContent = stats.trend_granularity === "hour"
        ? "每小时总生产、合格与不良数量"
        : "每日总生产、合格与不良数量";
    }
    renderStatisticsCharts(this.elements.charts, stats);
  }

  _detailTitle(view, stats) {
    if (view === "devices" && this._stationMode(stats)) return "工位产量排行详情";
    return DETAIL_TITLES[view];
  }

  _detailHeader(view, stats) {
    const title = this._detailTitle(view, stats);
    return `
      <div class="detail-head">
        <div>
          <button class="btn small" type="button" data-open-detail="overview">← 返回生产总览</button>
          <h2>${escapeHtml(title)}</h2>
          <p>MES 生产总览 / ${escapeHtml(title)} · ${escapeHtml(this.elements.meta.textContent)}</p>
        </div>
      </div>`;
  }

  _renderDetail(view, stats) {
    const renderers = {
      production: () => this._renderProductionDetail(stats),
      pass: () => this._renderPassDetail(stats),
      fail: () => this._renderFailDetail(stats),
      products: () => this._renderProductsDetail(stats),
      devices: () => this._renderDevicesDetail(stats),
      failures: () => this._renderFailuresDetail(stats),
    };
    this.elements.detail.innerHTML = this._detailHeader(view, stats) + renderers[view]();
    this._renderDetailCharts(view, stats);
    this._renderDetailTable(view, stats);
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

  _failureRowLabel(row, stationMode) {
    if (stationMode) {
      return row.station_label || `${row.device_code || ""} · 工位 ${Number(row.station_no || 0) + 1}`;
    }
    return row.device_code || "";
  }

  _failureRecordLabel(row) {
    const device = row.device_name || row.device_code || "";
    return `${device} · 工位 ${Number(row.station_no || 0) + 1}`;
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

  _renderProductionDetail(stats) {
    const metrics = stats.range_metrics || {};
    const isHourly = stats.trend_granularity === "hour";
    const stationMode = this._stationMode(stats);
    const devices = this._deviceRows(stats);
    const products = this._productRows(stats);
    const daily = stats.daily || [];
    const dailyCount = Math.max(daily.length, 1);
    const unitText = stationMode ? "工位" : "设备";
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
      )}
      <div class="detail-chart-grid detail-chart-grid--3">
        ${chartPanel(stationMode ? "各工位生产数量" : "各设备生产数量", "产量从高到低", "detail-chart-production-device")}
        ${chartPanel(stationMode ? "各工位占生产总数比率" : "各设备占生产总数比率", "占生产总数比例", "detail-chart-production-pie")}
        ${chartPanel("各产品型号生产数量", "产量从高到低", "detail-chart-production-product")}
      </div>
      <section class="surface detail-table-panel"><div class="section-heading"><div><h3>生产数量明细</h3><p>${unitText} × 产品型号</p></div></div><div id="detail-table"></div></section>`;
  }

  _renderPassDetail(stats) {
    const metrics = stats.range_metrics || {};
    const isHourly = stats.trend_granularity === "hour";
    const stationMode = this._stationMode(stats);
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
      )}
      <div class="detail-chart-grid detail-chart-grid--3">
        ${chartPanel(stationMode ? "各工位合格数量排行" : "各设备合格数量排行", "按合格数量从高到低", "detail-chart-pass-device")}
        ${chartPanel(stationMode ? "各工位合格数量占合格总数比率" : "各设备合格数量占合格总数比率", "占合格总数比例", "detail-chart-pass-pie")}
        ${chartPanel("各产品型号合格数量排行", "按合格数量从高到低", "detail-chart-pass-product")}
      </div>
      <section class="surface detail-table-panel"><div class="section-heading"><div><h3>合格数量明细</h3><p>${stationMode ? "按工位统计" : "按设备统计"}</p></div></div><div id="detail-table"></div></section>`;
  }

  _renderFailDetail(stats) {
    const metrics = stats.range_metrics || {};
    const isHourly = stats.trend_granularity === "hour";
    const stationMode = this._stationMode(stats);
    const failures = stats.failures || [];
    const failRate = Number(metrics.production || 0) ? Number(metrics.fail_count || 0) / Number(metrics.production) * 100 : 0;
    const failureRows = this._failureDeviceRows(stats);
    const cards = metricCards([
      { label: "不良总数", value: formatInt(metrics.fail_count), hint: "失败最终报告" },
      { label: "不良率", value: formatPercent(failRate, 2), hint: "不良数 / 总生产数" },
      { label: stationMode ? "涉及工位" : "涉及设备", value: formatInt(failureRows.length), hint: stationMode ? "有不良记录的工位" : "有不良记录的设备" },
      { label: "主要不良原因", value: String(failures[0]?.reason || "--"), hint: "最高频失败步骤" },
    ]);
    return `
      <div class="stats-kpi-grid">${cards}</div>
      ${chartPanel(
        isHourly ? "每小时不良数量趋势" : "每日不良数量趋势",
        isHourly ? "按小时汇总失败最终报告" : "按日期汇总失败最终报告",
        "detail-chart-fail-daily",
        "chart-lg",
      )}
      <div class="detail-chart-grid detail-chart-grid--3">
        ${chartPanel(stationMode ? "各工位不良数量排行" : "各设备不良数量排行", "按失败数量从高到低", "detail-chart-fail-device")}
        ${chartPanel(stationMode ? "各工位不良数量占不良总数比率" : "各设备不良数量占不良总数比率", "占不良总数比例", "detail-chart-fail-pie")}
        ${chartPanel("各产品型号不良数量排行", "按失败数量从高到低", "detail-chart-fail-product")}
      </div>
      <section class="surface detail-table-panel"><div class="section-heading"><div><h3>不良数量明细</h3><p>失败记录与失败步骤</p></div></div><div id="detail-table"></div></section>`;
  }

  _renderProductsDetail(stats) {
    const metrics = stats.range_metrics || {};
    const products = this._productRows(stats);
    const top = products[0];
    const topProduction = Number(top?.range?.production || 0);
    const avg = products.length ? Number(metrics.production || 0) / products.length : 0;
    const cards = metricCards([
      { label: "产品型号数", value: formatInt(products.length), hint: "区间内有报告" },
      { label: "产量最高型号", value: String(top?.component_code || "--"), hint: `产量 ${formatInt(topProduction)}` },
      { label: "总生产数量", value: formatInt(metrics.production), hint: "最终报告去重" },
      { label: "平均每型号产量", value: formatInt(avg), hint: "总生产数 / 型号数" },
    ]);
    return `
      <div class="stats-kpi-grid">${cards}</div>
      <div class="detail-chart-grid">
        ${chartPanel("产品型号占比", "按最终报告产量", "detail-chart-products-pie")}
        ${chartPanel("产品型号产量", "按产量从高到低", "detail-chart-products-bar")}
      </div>
      <section class="surface detail-table-panel"><div class="section-heading"><div><h3>产品型号统计</h3><p>产量、合格与不良</p></div></div><div id="detail-table"></div></section>`;
  }

  _renderDevicesDetail(stats) {
    const metrics = stats.range_metrics || {};
    const isHourly = stats.trend_granularity === "hour";
    const stationMode = this._stationMode(stats);
    const devices = this._deviceRows(stats);
    const top = devices[0];
    const avg = devices.length ? Number(metrics.production || 0) / devices.length : 0;
    const trendTitles = this._deviceTrendTitles(isHourly, stationMode);
    const unitText = stationMode ? "工位" : "设备";
    const topLabel = top ? this._deviceLabel(top, stationMode) : "--";
    const cards = metricCards([
      { label: stationMode ? "工位总数" : "设备总数", value: formatInt(devices.length), hint: "区间内有报告" },
      { label: "总生产数量", value: formatInt(metrics.production), hint: "最终报告去重" },
      { label: stationMode ? "最高产量工位" : "最高产量设备", value: String(topLabel), hint: `产量 ${formatInt(top?.range?.production || 0)}` },
      { label: stationMode ? "平均工位产量" : "平均设备产量", value: formatInt(avg), hint: stationMode ? "总生产数 / 工位数" : "总生产数 / 设备数" },
    ]);
    return `
      <div class="stats-kpi-grid">${cards}</div>
      ${chartPanel(stationMode ? "各工位产量排行" : "各设备产量排行", "按产量从高到低", "detail-chart-devices-bar", "chart-lg")}
      ${chartPanel(
        trendTitles.title,
        trendTitles.subtitle,
        "detail-chart-devices-trend",
        "chart-lg",
      )}
      <section class="surface detail-table-panel"><div class="section-heading"><div><h3>${unitText}产量统计</h3><p>产量、合格与不良</p></div></div><div id="detail-table"></div></section>`;
  }

  _renderFailuresDetail(stats) {
    const metrics = stats.range_metrics || {};
    const stationMode = this._stationMode(stats);
    const failures = stats.failures || [];
    const failRate = Number(metrics.production || 0) ? Number(metrics.fail_count || 0) / Number(metrics.production) * 100 : 0;
    const cards = metricCards([
      { label: "不良总数量", value: formatInt(metrics.fail_count), hint: "失败最终报告" },
      { label: "不良原因种类", value: formatInt(failures.length), hint: "失败步骤种类" },
      { label: "最高频原因", value: String(failures[0]?.reason || "--"), hint: `次数 ${formatInt(failures[0]?.count || 0)}` },
      { label: "不良率", value: formatPercent(failRate, 2), hint: "不良数 / 总生产数" },
    ]);
    return `
      <div class="stats-kpi-grid">${cards}</div>
      <div class="detail-chart-grid">
        ${chartPanel("不良原因数量排行", "失败步骤 TOP 8", "detail-chart-failures-bar")}
        ${chartPanel("不良原因占比", "失败步骤分布", "detail-chart-failures-pie")}
      </div>
      ${chartPanel(stationMode ? "不同工位的不良数量" : "不同设备的不良数量", stationMode ? "按工位失败数量" : "按设备失败数量", "detail-chart-failures-device", "chart-lg")}
      <div class="detail-chart-grid">
        ${chartPanel(
          stationMode ? "不同工位的各不良原因占比" : "不同设备的各不良原因占比",
          stationMode ? "各工位不良原因构成" : "各设备不良原因构成",
          "detail-chart-failures-reason-share",
        )}
        ${chartPanel(
          stationMode ? "各不良原因在各工位上的分布" : "各不良原因在各设备上的分布",
          "按失败次数",
          "detail-chart-failures-reason-distribution",
        )}
      </div>
      <section class="surface detail-table-panel"><div class="section-heading"><div><h3>不良原因记录</h3><p>失败记录与失败步骤</p></div></div><div id="detail-table"></div></section>`;
  }

  _renderDetailCharts(view, stats) {
    const detail = this.elements.detail;
    const isHourly = stats.trend_granularity === "hour";
    const stationMode = this._stationMode(stats);
    const unitText = stationMode ? "工位" : "设备";
    const trendRows = isHourly ? (stats.hourly || []) : (stats.daily || []);
    const devices = this._deviceRows(stats);
    const products = this._productRows(stats);
    const deviceEmpty = stationMode ? "暂无工位产量数据" : "暂无设备产量数据";
    if (view === "production") {
      renderLineChart(detail.querySelector("#detail-chart-production-daily"), trendRows, [["production", "生产数量", "#2563eb"]], "暂无生产趋势数据");
      renderHorizontalBar(detail.querySelector("#detail-chart-production-device"), devices.map((row) => this._deviceLabel(row, stationMode)), devices.map((row) => Number(row?.range?.production || 0)), "#2563eb", deviceEmpty);
      const totalProduction = Number(stats.range_metrics?.production || 0);
      renderPieChart(
        detail.querySelector("#detail-chart-production-pie"),
        totalProduction > 0 ? devices.map((row) => this._deviceLabel(row, stationMode)) : [],
        totalProduction > 0 ? devices.map((row) => Number(row?.range?.production || 0)) : [],
        deviceEmpty,
      );
      renderHorizontalBar(detail.querySelector("#detail-chart-production-product"), products.map((row) => row.component_code || ""), products.map((row) => Number(row?.range?.production || 0)), "#60a5fa", "暂无产品产量数据");
    } else if (view === "pass") {
      renderLineChart(detail.querySelector("#detail-chart-pass-daily"), trendRows, [["pass_count", "合格数量", "#16a34a"]], "暂无合格趋势数据");
      const sortedDevices = [...devices].sort((a, b) => Number(b?.range?.pass_count || 0) - Number(a?.range?.pass_count || 0));
      const sortedProducts = [...products].sort((a, b) => Number(b?.range?.pass_count || 0) - Number(a?.range?.pass_count || 0));
      const passEmpty = stationMode ? "暂无工位合格数据" : "暂无设备合格数据";
      renderHorizontalBar(detail.querySelector("#detail-chart-pass-device"), sortedDevices.map((row) => this._deviceLabel(row, stationMode)), sortedDevices.map((row) => Number(row?.range?.pass_count || 0)), "#16a34a", passEmpty);
      const totalPass = Number(stats.range_metrics?.pass_count || 0);
      renderPieChart(
        detail.querySelector("#detail-chart-pass-pie"),
        totalPass > 0 ? sortedDevices.map((row) => this._deviceLabel(row, stationMode)) : [],
        totalPass > 0 ? sortedDevices.map((row) => Number(row?.range?.pass_count || 0)) : [],
        passEmpty,
      );
      renderHorizontalBar(detail.querySelector("#detail-chart-pass-product"), sortedProducts.map((row) => row.component_code || ""), sortedProducts.map((row) => Number(row?.range?.pass_count || 0)), "#4ade80", "暂无产品合格数据");
    } else if (view === "fail") {
      renderLineChart(detail.querySelector("#detail-chart-fail-daily"), trendRows, [["fail_count", "不良数量", "#dc2626"]], "暂无不良趋势数据");
      const failureDevices = this._failureDeviceRows(stats);
      const failEmpty = stationMode ? "暂无工位不良数据" : "暂无设备不良数据";
      renderHorizontalBar(detail.querySelector("#detail-chart-fail-device"), failureDevices.map((row) => this._failureRowLabel(row, stationMode)), failureDevices.map((row) => Number(row.fail_count || 0)), "#dc2626", failEmpty);
      const totalFail = Number(stats.range_metrics?.fail_count || 0);
      renderPieChart(
        detail.querySelector("#detail-chart-fail-pie"),
        totalFail > 0 ? failureDevices.map((row) => this._failureRowLabel(row, stationMode)) : [],
        totalFail > 0 ? failureDevices.map((row) => Number(row.fail_count || 0)) : [],
        failEmpty,
      );
      const failedProducts = [...products].sort((a, b) => Number(b?.range?.fail_count || 0) - Number(a?.range?.fail_count || 0));
      renderHorizontalBar(detail.querySelector("#detail-chart-fail-product"), failedProducts.map((row) => row.component_code || ""), failedProducts.map((row) => Number(row?.range?.fail_count || 0)), "#f87171", "暂无产品不良数据");
    } else if (view === "products") {
      renderPieChart(detail.querySelector("#detail-chart-products-pie"), products.map((row) => row.component_code || ""), products.map((row) => Number(row?.range?.production || 0)), "暂无产品产量数据");
      renderHorizontalBar(detail.querySelector("#detail-chart-products-bar"), products.map((row) => row.component_code || ""), products.map((row) => Number(row?.range?.production || 0)), "#2563eb", "暂无产品产量数据");
    } else if (view === "devices") {
      renderHorizontalBar(detail.querySelector("#detail-chart-devices-bar"), devices.map((row) => this._deviceLabel(row, stationMode)), devices.map((row) => Number(row?.range?.production || 0)), "#2563eb", deviceEmpty);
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
            if (label && !seen.has(label)) { seen.add(label); labels.push(label); }
          }
        }
      }
      const series = devices.map((device) => {
        const rows = isHourly ? (device.hourly || []) : (device.daily || []);
        const byLabel = new Map(rows.map((item) => [String(item.label || ""), Number(item.production || 0)]));
        return { name: this._deviceLabel(device, stationMode), values: labels.map((label) => byLabel.get(label) || 0) };
      });
      renderMultiLineChart(
        detail.querySelector("#detail-chart-devices-trend"),
        labels,
        series,
        this._deviceTrendTitles(isHourly, stationMode).empty,
      );
    } else if (view === "failures") {
      const failures = stats.failures || [];
      renderHorizontalBar(detail.querySelector("#detail-chart-failures-bar"), failures.slice(0, 8).map((row) => row.reason || ""), failures.slice(0, 8).map((row) => Number(row.count || 0)), "#f59e0b", "暂无不良原因数据");
      renderPieChart(detail.querySelector("#detail-chart-failures-pie"), failures.map((row) => row.reason || ""), failures.map((row) => Number(row.count || 0)), "暂无不良原因数据");
      const failureDevices = this._failureDeviceRows(stats);
      renderHorizontalBar(detail.querySelector("#detail-chart-failures-device"), failureDevices.map((row) => this._failureRowLabel(row, stationMode)), failureDevices.map((row) => Number(row.fail_count || 0)), "#fb923c", unitText === "工位" ? "暂无工位不良数据" : "暂无设备不良数据");

      const topReasons = failures.slice(0, 8).map((row) => String(row.reason || ""));
      const topReasonSet = new Set(topReasons);
      const hasOtherReason = failures.length > 8;
      const reasonCategories = hasOtherReason && !topReasonSet.has("其他")
        ? [...topReasons, "其他"]
        : topReasons;
      const unitKey = (row) => stationMode
        ? `${row.device_code || ""}|${Number(row.station_no || 0)}`
        : String(row.device_code || "");
      const unitRows = failureDevices.filter((row) => Number(row.fail_count || 0) > 0 && unitKey(row));
      const countsByUnit = new Map(unitRows.map((row) => [unitKey(row), new Map()]));
      const reasonTotals = new Map(reasonCategories.map((reason) => [reason, 0]));
      const reasonRows = stationMode
        ? (stats.failure_reason_by_station || [])
        : (stats.failure_reason_by_device || []);
      for (const row of reasonRows) {
        const key = unitKey(row);
        const unitCounts = countsByUnit.get(key);
        if (!unitCounts) continue;
        const rawReason = String(row.reason || "");
        const reason = topReasonSet.has(rawReason) ? rawReason : (hasOtherReason ? "其他" : "");
        if (!reason) continue;
        const count = Number(row.count || 0);
        if (count <= 0) continue;
        unitCounts.set(reason, (unitCounts.get(reason) || 0) + count);
        reasonTotals.set(reason, (reasonTotals.get(reason) || 0) + count);
      }
      const activeUnitRows = unitRows.filter((row) => {
        const counts = countsByUnit.get(unitKey(row));
        return [...counts.values()].reduce((sum, value) => sum + value, 0) > 0;
      });
      const shareLabels = activeUnitRows.map((row) => this._failureRowLabel(row, stationMode));
      const shareSeries = reasonCategories.map((reason) => ({
        name: reason,
        values: activeUnitRows.map((row) => {
          const counts = countsByUnit.get(unitKey(row));
          const total = [...counts.values()].reduce((sum, value) => sum + value, 0);
          return total > 0 ? Math.round(((counts.get(reason) || 0) / total) * 1000) / 10 : 0;
        }),
      }));
      renderStackedBarChart(
        detail.querySelector("#detail-chart-failures-reason-share"),
        shareLabels,
        shareSeries,
        { emptyText: "暂无不良原因数据", percent: true },
      );
      const distributionReasons = reasonCategories.filter((reason) => Number(reasonTotals.get(reason) || 0) > 0);
      const distributionSeries = activeUnitRows.map((row) => {
        const counts = countsByUnit.get(unitKey(row));
        return {
          name: this._failureRowLabel(row, stationMode),
          values: distributionReasons.map((reason) => counts.get(reason) || 0),
        };
      });
      renderStackedBarChart(
        detail.querySelector("#detail-chart-failures-reason-distribution"),
        distributionReasons,
        distributionSeries,
        { emptyText: "暂无不良原因数据" },
      );
    }
  }

  _renderDetailTable(view, stats) {
    const container = this.elements.detail.querySelector("#detail-table");
    const stationMode = this._stationMode(stats);
    const unitText = stationMode ? "工位" : "设备";
    const devices = this._deviceRows(stats);
    const products = this._productRows(stats);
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
    const deviceColumns = [
      { key: "device", label: unitText },
      { key: "production", label: "生产数", format: (value) => formatInt(value) },
      { key: "pass_count", label: "合格数", format: (value) => formatInt(value) },
      { key: "fail_count", label: "不良数", format: (value) => formatInt(value) },
      { key: "yield_rate", label: "合格率", format: (value) => formatPercent(value, 2) },
    ];
    const productColumns = [
      { key: "component_code", label: "产品型号" },
      { key: "production", label: "生产数", format: (value) => formatInt(value) },
      { key: "pass_count", label: "合格数", format: (value) => formatInt(value) },
      { key: "fail_count", label: "不良数", format: (value) => formatInt(value) },
      { key: "yield_rate", label: "合格率", format: (value) => formatPercent(value, 2) },
    ];
    if (view === "production") {
      renderDataTable(container, {
        maxVisibleRows: DETAIL_TABLE_MAX_VISIBLE_ROWS,
        columns: [
          stationMode ? { key: "station_label", label: "工位" } : { key: "device_name", label: "设备" },
          { key: "component_code", label: "产品型号" },
          { key: "production", label: "生产数", format: (value) => formatInt(value) },
          { key: "pass_count", label: "合格数", format: (value) => formatInt(value) },
          { key: "fail_count", label: "不良数", format: (value) => formatInt(value) },
          { key: "yield_rate", label: "合格率", format: (value) => formatPercent(value, 2) },
        ],
        rows: stationMode ? (stats.station_production_rows || []) : (stats.production_rows || []),
        filename: "总生产数明细",
      });
    } else if (view === "pass") {
      renderDataTable(container, {
        maxVisibleRows: DETAIL_TABLE_MAX_VISIBLE_ROWS,
        columns: deviceColumns,
        rows: devices.map((row) => ({ device: this._deviceLabel(row, stationMode), ...(row.range || {}) })),
        filename: "合格数量明细",
      });
    } else if (view === "fail") {
      renderDataTable(container, { maxVisibleRows: DETAIL_TABLE_MAX_VISIBLE_ROWS, columns: failureColumns, rows: failureRows, filename: "不良数量明细" });
    } else if (view === "products") {
      renderDataTable(container, {
        maxVisibleRows: DETAIL_TABLE_MAX_VISIBLE_ROWS,
        columns: productColumns,
        rows: products.map((row) => ({ component_code: row.component_code || "", ...(row.range || {}) })),
        filename: "产品型号统计",
      });
    } else if (view === "devices") {
      renderDataTable(container, {
        maxVisibleRows: DETAIL_TABLE_MAX_VISIBLE_ROWS,
        columns: deviceColumns,
        rows: devices.map((row) => ({ device: this._deviceLabel(row, stationMode), ...(row.range || {}) })),
        filename: stationMode ? "工位产量统计" : "设备产量统计",
      });
    } else if (view === "failures") {
      renderDataTable(container, { maxVisibleRows: DETAIL_TABLE_MAX_VISIBLE_ROWS, columns: failureColumns, rows: failureRows, filename: "不良原因记录" });
    }
  }

  invalidate(topics = []) {
    if (!this.loaded) return;
    if (topics.includes("statistics") || topics.includes("metrics")) this.debouncedRefresh();
  }

  dispose() {
    disposeChartsIn(this.root);
  }
}
