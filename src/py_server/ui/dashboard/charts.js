/** ECharts 图表构建与实例管理。 */
const instances = new Map();
const resizeObserver = typeof ResizeObserver !== "undefined"
  ? new ResizeObserver((entries) => {
      for (const entry of entries) {
        const chart = instances.get(entry.target);
        if (chart) chart.resize();
      }
    })
  : null;

export const SERIES_COLORS = ["#64748b", "#16a34a", "#2563eb", "#dc2626"];
const STACKED_BAR_COLORS = ["#2563eb", "#16a34a", "#f59e0b", "#8b5cf6", "#06b6d4", "#ef4444", "#64748b", "#94a3b8"];

function getChart(element) {
  if (!element || !window.echarts) return null;
  let chart = instances.get(element);
  if (!chart) {
    chart = window.echarts.init(element, null, { renderer: "canvas" });
    instances.set(element, chart);
    resizeObserver?.observe(element);
  }
  return chart;
}

export function disposeChart(element) {
  if (!element) return;
  const chart = instances.get(element);
  if (chart) {
    resizeObserver?.unobserve(element);
    chart.dispose();
    instances.delete(element);
  }
}

export function resizeAllCharts() {
  for (const chart of instances.values()) chart.resize();
}

function emptyOption(text) {
  return {
    graphic: [{
      type: "text",
      left: "center",
      top: "middle",
      style: { text, fill: "#94a3b8", fontSize: 13 },
    }],
    xAxis: { show: false },
    yAxis: { show: false },
    series: [],
  };
}

function setOption(element, option) {
  const chart = getChart(element);
  if (chart) chart.setOption(option, { notMerge: true });
  return chart;
}

export function renderDeviceMetricsChart(element, metrics = {}) {
  const slices = [
    { name: "一次通过", value: Number(metrics.first_pass || 0), color: SERIES_COLORS[1] },
    { name: "复测通过", value: Number(metrics.retest_pass || 0), color: SERIES_COLORS[2] },
    { name: "失败", value: Number(metrics.fail || 0), color: SERIES_COLORS[3] },
  ].filter((item) => item.value > 0);
  if (!slices.length) return setOption(element, emptyOption("今日暂无测试数据"));
  return setOption(element, {
    animationDuration: 300,
    tooltip: {
      trigger: "item",
      formatter: (item) => `${item.name}<br/>数量：${item.value}<br/>占比：${item.percent}%`,
    },
    legend: {
      bottom: 0,
      left: "center",
      itemWidth: 9,
      itemHeight: 9,
      itemGap: 12,
      textStyle: { color: "#475569", fontSize: 10 },
    },
    series: [{
      type: "pie",
      radius: "58%",
      center: ["50%", "43%"],
      avoidLabelOverlap: true,
      itemStyle: { borderColor: "#fff", borderWidth: 2 },
      label: { show: false },
      labelLine: { show: false },
      emphasis: { scale: true, scaleSize: 5 },
      data: slices.map((item) => ({
        name: item.name,
        value: item.value,
        itemStyle: { color: item.color },
      })),
    }],
  });
}

export function renderStepChart(element, steps = []) {
  if (!steps.length) return setOption(element, emptyOption("暂无工序统计数据"));
  const labels = steps.map((step) => `${step.step_no || "-"} ${step.step_name || ""}`.trim());
  const series = [
    ["total", "测试总数", SERIES_COLORS[0]],
    ["first_pass", "一次通过", SERIES_COLORS[1]],
    ["retest_pass", "复测通过", SERIES_COLORS[2]],
    ["fail", "失败", SERIES_COLORS[3]],
  ];
  return setOption(element, {
    animationDuration: 300,
    color: series.map((item) => item[2]),
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    legend: { top: 2, right: 8, itemWidth: 10, itemHeight: 10, textStyle: { color: "#475569", fontSize: 11 } },
    grid: { left: 42, right: 16, top: 38, bottom: 36 },
    xAxis: {
      type: "category",
      data: labels,
      axisLine: { lineStyle: { color: "#cbd5e1" } },
      axisLabel: { color: "#475569", fontSize: 11, interval: 0, rotate: labels.length > 6 ? 20 : 0 },
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#64748b", fontSize: 11 },
      splitLine: { lineStyle: { color: "#eef2f7" } },
    },
    series: series.map(([key, name]) => ({
      name,
      type: "bar",
      barMaxWidth: 22,
      data: steps.map((step) => Number(step[key] || 0)),
    })),
  });
}

export function renderPieChart(element, labels, values, emptyText = "暂无数据") {
  const items = positiveChartItems(labels, values);
  const total = items.reduce((sum, item) => sum + item.value, 0);
  if (!items.length || total <= 0) return setOption(element, emptyOption(emptyText));
  return setOption(element, {
    color: ["#2563eb", "#16a34a", "#f59e0b", "#8b5cf6", "#06b6d4", "#ef4444", "#64748b"],
    tooltip: { trigger: "item", formatter: "{b}<br/>产量：{c}<br/>占比：{d}%" },
    legend: { type: "scroll", bottom: 0, textStyle: { color: "#475569", fontSize: 11 } },
    series: [{
      type: "pie",
      radius: ["42%", "68%"],
      center: ["50%", "44%"],
      avoidLabelOverlap: true,
      itemStyle: { borderColor: "#fff", borderWidth: 2, borderRadius: 4 },
      label: { color: "#475569", fontSize: 11, formatter: "{b}\n{d}%" },
      data: items.map((item) => ({ name: item.label, value: item.value })),
    }],
  });
}

function positiveChartItems(labels, values) {
  return labels
    .map((label, index) => ({ label, value: Number(values[index] || 0) }))
    .filter((item) => item.value > 0);
}

export function renderHorizontalBar(element, labels, values, color, emptyText) {
  const items = positiveChartItems(labels, values);
  if (!items.length) return setOption(element, emptyOption(emptyText));
  return setOption(element, {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: "{b}<br/>数量：{c}" },
    grid: { left: 110, right: 24, top: 12, bottom: 16 },
    xAxis: {
      type: "value",
      axisLabel: { color: "#64748b", fontSize: 11 },
      splitLine: { lineStyle: { color: "#eef2f7" } },
    },
    yAxis: {
      type: "category",
      inverse: true,
      data: items.map((item) => item.label),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: "#475569", fontSize: 11, width: 96, overflow: "truncate" },
    },
    series: [{
      type: "bar",
      data: items.map((item) => item.value),
      barMaxWidth: 20,
      itemStyle: { color, borderRadius: [0, 5, 5, 0] },
      label: { show: true, position: "right", color: "#475569", fontSize: 11 },
    }],
  });
}

function stackedBarTooltip(params, percent) {
  const items = Array.isArray(params) ? params : [params];
  const category = items[0]?.axisValueLabel || items[0]?.name || "";
  const rows = items
    .filter((item) => Number(item.value || 0) > 0)
    .map((item) => {
      const value = Number(item.value || 0);
      const text = percent ? `${value.toFixed(1)}%` : `次数 ${value}`;
      return `${item.marker || ""}${item.seriesName}<br/>${category}：${text}`;
    });
  return rows.join("<br/><br/>");
}

export function renderStackedBarChart(
  element,
  labels = [],
  series = [],
  { emptyText = "暂无数据", percent = false } = {},
) {
  const categories = (Array.isArray(labels) ? labels : []).map((label) => String(label || ""));
  const normalizedSeries = (Array.isArray(series) ? series : []).map((item) => ({
    name: String(item?.name || ""),
    values: (Array.isArray(item?.values) ? item.values : []).map((value) => {
      const number = Number(value || 0);
      return Number.isFinite(number) ? number : 0;
    }),
  }));
  const hasValue = normalizedSeries.some((item) => item.values.some((value) => value > 0));
  if (!categories.length || !normalizedSeries.length || !hasValue) {
    return setOption(element, emptyOption(emptyText));
  }
  const rotate = categories.length > 4 ? 22 : 0;
  return setOption(element, {
    animationDuration: 300,
    color: STACKED_BAR_COLORS,
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params) => stackedBarTooltip(params, percent),
    },
    legend: {
      type: "scroll",
      top: 2,
      right: 8,
      itemWidth: 10,
      itemHeight: 10,
      textStyle: { color: "#475569", fontSize: 11 },
    },
    grid: { left: 46, right: 20, top: 42, bottom: rotate ? 62 : 28 },
    xAxis: {
      type: "category",
      data: categories,
      axisLine: { lineStyle: { color: "#cbd5e1" } },
      axisTick: { show: false },
      axisLabel: {
        color: "#475569",
        fontSize: 11,
        interval: 0,
        rotate,
        width: 96,
        overflow: "truncate",
      },
    },
    yAxis: {
      type: "value",
      min: 0,
      ...(percent ? { max: 100 } : {}),
      axisLabel: {
        color: "#64748b",
        fontSize: 11,
        ...(percent ? { formatter: "{value}%" } : {}),
      },
      splitLine: { lineStyle: { color: "#eef2f7" } },
    },
    series: normalizedSeries.map((item, index) => ({
      name: item.name,
      type: "bar",
      stack: "total",
      barMaxWidth: 30,
      emphasis: { focus: "series" },
      itemStyle: { color: STACKED_BAR_COLORS[index % STACKED_BAR_COLORS.length] },
      data: categories.map((_, labelIndex) => item.values[labelIndex] || 0),
    })),
  });
}

function renderTrendChart(element, rows) {
  if (!rows.length) return setOption(element, emptyOption("暂无生产趋势数据"));
  const labels = rows.map((row) => row.label || "");
  const series = [
    ["production", "总生产数", "#2563eb"],
    ["pass_count", "合格数", "#16a34a"],
    ["fail_count", "不良数", "#dc2626"],
  ];
  return setOption(element, {
    color: series.map((item) => item[2]),
    tooltip: { trigger: "axis" },
    legend: { top: 2, right: 8, itemWidth: 10, itemHeight: 10, textStyle: { color: "#475569", fontSize: 11 } },
    grid: { left: 42, right: 20, top: 38, bottom: 28 },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: labels,
      axisLine: { lineStyle: { color: "#cbd5e1" } },
      axisLabel: { color: "#64748b", fontSize: 11 },
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#64748b", fontSize: 11 },
      splitLine: { lineStyle: { color: "#eef2f7" } },
    },
    series: series.map(([key, name]) => ({
      name,
      type: "line",
      smooth: 0.25,
      symbol: "circle",
      symbolSize: 6,
      data: rows.map((row) => Number(row[key] || 0)),
    })),
  });
}

export function renderLineChart(element, rows, series, emptyText = "暂无趋势数据") {
  if (!rows.length) return setOption(element, emptyOption(emptyText));
  const labels = rows.map((row) => row.label || "");
  return setOption(element, {
    color: series.map((item) => item[2]),
    tooltip: { trigger: "axis" },
    legend: { top: 2, right: 8, itemWidth: 10, itemHeight: 10, textStyle: { color: "#475569", fontSize: 11 } },
    grid: { left: 42, right: 20, top: 38, bottom: 28 },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: labels,
      axisLine: { lineStyle: { color: "#cbd5e1" } },
      axisLabel: { color: "#64748b", fontSize: 11 },
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#64748b", fontSize: 11 },
      splitLine: { lineStyle: { color: "#eef2f7" } },
    },
    series: series.map(([key, name, color]) => ({
      name,
      type: "line",
      smooth: 0.25,
      symbol: "circle",
      symbolSize: 6,
      lineStyle: { color, width: 2 },
      itemStyle: { color },
      data: rows.map((row) => Number(row[key] || 0)),
    })),
  });
}

export function renderMultiLineChart(element, labels, series, emptyText = "暂无趋势数据") {
  if (!labels.length || !series.length) return setOption(element, emptyOption(emptyText));
  const palette = ["#2563eb", "#16a34a", "#f59e0b", "#8b5cf6", "#06b6d4", "#ef4444", "#64748b", "#0ea5e9"];
  return setOption(element, {
    color: palette,
    tooltip: { trigger: "axis" },
    legend: { type: "scroll", top: 2, right: 8, textStyle: { color: "#475569", fontSize: 11 } },
    grid: { left: 42, right: 20, top: 42, bottom: 28 },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: labels,
      axisLine: { lineStyle: { color: "#cbd5e1" } },
      axisLabel: { color: "#64748b", fontSize: 11 },
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#64748b", fontSize: 11 },
      splitLine: { lineStyle: { color: "#eef2f7" } },
    },
    series: series.map((item, index) => ({
      name: item.name,
      type: "line",
      smooth: 0.2,
      symbol: "circle",
      symbolSize: 5,
      lineStyle: { width: 2, color: item.color || palette[index % palette.length] },
      data: item.values,
    })),
  });
}

export function disposeChartsIn(root) {
  if (!root) return;
  for (const [element, chart] of [...instances.entries()]) {
    if (element === root || root.contains(element)) {
      resizeObserver?.unobserve(element);
      chart.dispose();
      instances.delete(element);
    }
  }
}

export function renderStatisticsCharts(elements, stats = {}) {
  const products = [...(stats.products || [])].sort(
    (a, b) => Number(b?.range?.production || 0) - Number(a?.range?.production || 0),
  );
  renderPieChart(
    elements.productPie,
    products.map((row) => String(row.component_code || "")),
    products.map((row) => Number(row?.range?.production || 0)),
    "暂无产品产量数据",
  );

  const stationMode = (stats.filters?.unit || "device") === "station";
  const devices = [...(stationMode ? (stats.stations || []) : (stats.devices || []))]
    .sort((a, b) => Number(b?.range?.production || 0) - Number(a?.range?.production || 0))
    .slice(0, 10);
  renderHorizontalBar(
    elements.deviceBar,
    devices.map((row) => String(
      stationMode
        ? (row.station_label || `${row.device_name || row.device_code || ""} · 工位 ${Number(row.station_no || 0) + 1}`)
        : (row.device_name || row.device_code || ""),
    )),
    devices.map((row) => Number(row?.range?.production || 0)),
    "#2563eb",
    stationMode ? "暂无工位产量数据" : "暂无设备产量数据",
  );

  const failures = [...(stats.failures || [])].slice(0, 8);
  renderHorizontalBar(
    elements.failureBar,
    failures.map((row) => String(row.reason || "")),
    failures.map((row) => Number(row.count || 0)),
    "#f59e0b",
    "暂无不良原因数据",
  );

  const trendRows = stats.trend_granularity === "hour"
    ? (stats.hourly || [])
    : (stats.daily || []);
  renderTrendChart(elements.trend, trendRows);
}

window.addEventListener("resize", resizeAllCharts);
