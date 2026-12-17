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
  const categories = ["测试总数", "一次通过", "复测通过", "失败"];
  const values = [
    Number(metrics.total || 0),
    Number(metrics.first_pass || 0),
    Number(metrics.retest_pass || 0),
    Number(metrics.fail || 0),
  ];
  const total = values[0];
  const data = values.map((value, index) => ({
    value,
    itemStyle: { color: SERIES_COLORS[index], borderRadius: [0, 4, 4, 0] },
  }));
  return setOption(element, {
    animationDuration: 260,
    grid: { left: 64, right: 58, top: 4, bottom: 4 },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (items) => {
        const item = items?.[0];
        if (!item) return "";
        const value = Number(item.value || 0);
        const share = total > 0 ? (value / total * 100).toFixed(1) : "--";
        return `${item.name}<br/>数量：${value}<br/>占比：${share}%`;
      },
    },
    xAxis: { type: "value", show: false },
    yAxis: {
      type: "category",
      inverse: true,
      data: categories,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: "#475569", fontSize: 11 },
    },
    series: [{
      type: "bar",
      data,
      barWidth: 14,
      label: {
        show: true,
        position: "right",
        color: "#475569",
        fontSize: 10,
        formatter: (item) => {
          const share = total > 0 ? ` (${(Number(item.value) / total * 100).toFixed(0)}%)` : "";
          return `${item.value}${share}`;
        },
      },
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
  const total = values.reduce((sum, value) => sum + Number(value || 0), 0);
  if (!labels.length || total <= 0) return setOption(element, emptyOption(emptyText));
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
      data: labels.map((label, index) => ({ name: label, value: Number(values[index] || 0) })),
    }],
  });
}

export function renderHorizontalBar(element, labels, values, color, emptyText) {
  if (!labels.length) return setOption(element, emptyOption(emptyText));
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
      data: labels,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: "#475569", fontSize: 11, width: 96, overflow: "truncate" },
    },
    series: [{
      type: "bar",
      data: values,
      barMaxWidth: 20,
      itemStyle: { color, borderRadius: [0, 5, 5, 0] },
      label: { show: true, position: "right", color: "#475569", fontSize: 11 },
    }],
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

  const devices = [...(stats.devices || [])]
    .sort((a, b) => Number(b?.range?.production || 0) - Number(a?.range?.production || 0))
    .slice(0, 10);
  renderHorizontalBar(
    elements.deviceBar,
    devices.map((row) => String(row.device_name || row.device_code || "")),
    devices.map((row) => Number(row?.range?.production || 0)),
    "#2563eb",
    "暂无设备产量数据",
  );

  const failures = [...(stats.failures || [])].slice(0, 8);
  renderHorizontalBar(
    elements.failureBar,
    failures.map((row) => String(row.reason || "")),
    failures.map((row) => Number(row.count || 0)),
    "#f59e0b",
    "暂无不良原因数据",
  );

  renderTrendChart(elements.trend, stats.daily || []);
}

window.addEventListener("resize", resizeAllCharts);
