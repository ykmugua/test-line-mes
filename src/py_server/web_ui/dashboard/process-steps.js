/** 工序页：按工序汇总今日设备指标。 */
import { escapeHtml, formatInt, formatPercent } from "../shared/format.js";
import { disposeChart, renderStepChart } from "./charts.js";

export class ProcessStepsView {
  constructor(container) {
    this.container = container;
    this.chartEl = null;
    this.steps = [];
  }

  setSteps(steps) {
    this.steps = Array.isArray(steps) ? steps : [];
    this._render();
  }

  _render() {
    if (this.chartEl) {
      disposeChart(this.chartEl);
      this.chartEl = null;
    }
    if (!this.steps.length) {
      this.container.innerHTML = '<div class="empty-state">暂无工序统计，请先在看板设备配置中分配工序。</div>';
      return;
    }
    const totals = this.steps.reduce((acc, step) => {
      acc.devices += Number(step.device_count || 0);
      acc.total += Number(step.total || 0);
      acc.pass += Number(step.pass_count || 0);
      acc.fail += Number(step.fail || 0);
      return acc;
    }, { devices: 0, total: 0, pass: 0, fail: 0 });
    const overallYield = totals.total ? totals.pass / totals.total * 100 : 0;

    this.container.innerHTML = `
      <div class="step-summary-grid">
        <div class="step-summary"><span>工序数</span><strong>${formatInt(this.steps.length)}</strong></div>
        <div class="step-summary"><span>监控设备</span><strong>${formatInt(totals.devices)}</strong></div>
        <div class="step-summary"><span>今日测试</span><strong>${formatInt(totals.total)}</strong></div>
        <div class="step-summary"><span>今日良率</span><strong>${formatPercent(overallYield)}</strong></div>
      </div>
      <section class="surface step-chart-panel">
        <div class="section-heading"><div><h2>工序产量对比</h2><p>按监控设备所属工序汇总</p></div></div>
        <div class="step-chart" data-role="step-chart"></div>
      </section>
      <section class="surface step-table-panel">
        <div class="section-heading"><div><h2>工序明细</h2><p>今日一次通过、复测通过与失败数量</p></div></div>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>工序</th><th>监控设备</th><th>测试总数</th><th>一次通过</th><th>复测通过</th><th>失败</th><th>合格率</th></tr></thead>
            <tbody>
              ${this.steps.map((step) => `
                <tr>
                  <td><span class="step-chip">${escapeHtml(step.step_no || "-")}</span> ${escapeHtml(step.step_name || "")}</td>
                  <td>${formatInt(step.device_count)}</td>
                  <td>${formatInt(step.total)}</td>
                  <td class="text-success">${formatInt(step.first_pass)}</td>
                  <td class="text-primary">${formatInt(step.retest_pass)}</td>
                  <td class="text-danger">${formatInt(step.fail)}</td>
                  <td>${formatPercent(step.yield_rate)}</td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>
      </section>`;

    this.chartEl = this.container.querySelector('[data-role="step-chart"]');
    renderStepChart(this.chartEl, this.steps);
  }

  dispose() {
    if (this.chartEl) disposeChart(this.chartEl);
    this.chartEl = null;
    this.container.replaceChildren();
  }
}
