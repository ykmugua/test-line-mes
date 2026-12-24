/** 监控设备管理：按工艺查看绑定设备并保存看板隐藏/显示状态。 */
import { api } from "../shared/api.js";
import { escapeHtml } from "../shared/format.js";
import { openModal } from "../shared/modal.js";

function processLabel(process) {
  const code = String(process?.process_code || "");
  const name = String(process?.process_name || "");
  return name && name !== code ? `${code} · ${name}` : code;
}

function processOptionsFromMaster(master) {
  return (master.processes || [])
    .filter((process) => process.enabled !== false)
    .map((process) => ({
      code: String(process.process_code || ""),
      label: processLabel(process),
    }))
    .filter((process) => process.code)
    .sort((left, right) => left.code.localeCompare(right.code));
}

function sortMonitorRows(rows) {
  return [...(rows || [])].sort((left, right) => {
    const deviceOrder = String(left?.device_id || "").localeCompare(
      String(right?.device_id || ""),
      "zh-CN",
      { numeric: true, sensitivity: "base" },
    );
    if (deviceOrder !== 0) return deviceOrder;
    return Number(left?.station_no ?? 0) - Number(right?.station_no ?? 0);
  });
}

function activeProcessRows(rows, processCode) {
  return sortMonitorRows(
    (rows || []).filter((row) => row.process_code === processCode && row.active),
  );
}

function stepLabel(row) {
  const steps = Array.isArray(row.steps) ? row.steps : [];
  if (steps.length) {
    return steps
      .map((step) => {
        const code = String(step.step_no || "");
        const name = String(step.step_name || "");
        return name && name !== code ? `${code} ${name}` : code;
      })
      .filter(Boolean)
      .join("、");
  }
  const code = String(row.step_no || "");
  const name = String(row.step_name || "");
  return code ? (name && name !== code ? `${code} ${name}` : code) : "—";
}

export async function openDeviceManager({
  selectedProcessCode = "",
  onChanged,
  onToast,
} = {}) {
  let master;
  try {
    master = await api.get("/api/ui/master");
  } catch (error) {
    onToast?.(`读取工艺列表失败：${error.message || error}`, "error");
    return;
  }

  const processOptions = processOptionsFromMaster(master);
  let selectedProcess = processOptions.some((process) => process.code === selectedProcessCode)
    ? String(selectedProcessCode)
    : (processOptions[0]?.code || "");
  let rows = [];
  let syncing = false;
  const modal = openModal({ title: "监控设备管理", className: "modal--wide" });

  function render() {
    const selectedLabel = processOptions.find((process) => process.code === selectedProcess)?.label || "";
    const hint = syncing
      ? "正在按当前工艺绑定刷新设备工位…"
      : selectedProcess
        ? `当前显示 ${selectedLabel} 下各工序配置的设备工位。`
        : "请选择一个启用工艺。";

    modal.body.innerHTML = `
      <section class="manager-section">
        <div class="section-heading">
          <div><h3>工艺设备</h3><p>请选择需要管理看板显示状态的工艺</p></div>
        </div>
        <div class="manager-process-filter">
          <label class="field-label">工艺
            <select data-role="process-select" ${syncing || !processOptions.length ? "disabled" : ""}>
              ${processOptions.length
                ? processOptions.map((process) => `<option value="${escapeHtml(process.code)}" ${process.code === selectedProcess ? "selected" : ""}>${escapeHtml(process.label)}</option>`).join("")
                : '<option value="">暂无启用工艺</option>'}
            </select>
          </label>
        </div>
        <p class="manager-hint">${escapeHtml(hint)}</p>
      </section>
      <section class="manager-section">
        <div class="section-heading">
          <div><h3>监控设备列表</h3><p>隐藏只影响当前工艺的看板卡片，不改变设备数据</p></div>
        </div>
        ${rows.length ? `
          <div class="table-scroll manager-table-wrap">
            <table class="data-table manager-table">
              <thead><tr><th>设备编号</th><th>工位</th><th>所属工序</th><th>治具型号</th><th>看板显示</th></tr></thead>
              <tbody>
                ${rows.map((row) => {
                  const deviceId = String(row.device_id || "");
                  const stationNo = Number(row.station_no ?? 0);
                  const visible = row.visible !== false;
                  const fixtures = (Array.isArray(row.fixture_models) ? row.fixture_models : [])
                    .filter(Boolean)
                    .join("、") || row.fixture_model || "—";
                  return `
                    <tr data-device-id="${escapeHtml(deviceId)}" data-station-no="${stationNo}">
                      <td><strong>${escapeHtml(deviceId)}</strong></td>
                      <td>${stationNo + 1}</td>
                      <td><span class="manager-process-list">${escapeHtml(stepLabel(row))}</span></td>
                      <td><span class="manager-process-list">${escapeHtml(fixtures)}</span></td>
                      <td>
                        <button class="manager-visible-toggle ${visible ? "is-visible" : "is-hidden"}" type="button" data-role="visible-toggle" data-device-id="${escapeHtml(deviceId)}" data-station-no="${stationNo}" aria-pressed="${visible}" title="${visible ? "点击隐藏该设备工位看板" : "点击显示该设备工位看板"}">
                          <span class="manager-visible-toggle__dot" aria-hidden="true"></span>${visible ? "显示" : "隐藏"}
                        </button>
                      </td>
                    </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>` : `<div class="empty-state compact">${selectedProcess ? "当前工艺下暂无可监控设备，请检查工序资源中的设备工位配置。" : "请先选择工艺。"}</div>`}
      </section>`;

    modal.body.querySelector('[data-role="process-select"]')?.addEventListener("change", (event) => {
      const nextProcess = String(event.target.value || "");
      if (!nextProcess || nextProcess === selectedProcess || syncing) return;
      selectedProcess = nextProcess;
      rows = [];
      loadProcess(nextProcess);
    });
    modal.body.querySelectorAll('[data-role="visible-toggle"]').forEach((button) => {
      button.addEventListener("click", async () => {
        const deviceId = String(button.dataset.deviceId || "");
        const stationNo = Number(button.dataset.stationNo || 0);
        const row = rows.find((item) => String(item.device_id || "") === deviceId && Number(item.station_no ?? 0) === stationNo);
        if (!row || button.disabled || !selectedProcess) return;
        const nextVisible = row.visible === false;
        button.disabled = true;
        try {
          const result = await api.patch(
            `/api/ui/dashboard/devices/${encodeURIComponent(deviceId)}/stations/${stationNo}/visible?process_code=${encodeURIComponent(selectedProcess)}`,
            { visible: nextVisible },
          );
          const nextRows = Array.isArray(result?.devices) ? result.devices : rows;
          rows = activeProcessRows(nextRows, selectedProcess);
          onToast?.(`${deviceId} 工位 ${stationNo + 1} 看板已${nextVisible ? "显示" : "隐藏"}`, "success");
          await onChanged?.();
          render();
        } catch (error) {
          onToast?.(`保存看板显示状态失败：${error.message || error}`, "error");
          button.disabled = false;
        }
      });
    });
  }

  async function loadProcess(processCode) {
    if (!processCode) {
      rows = [];
      render();
      return;
    }
    syncing = true;
    render();
    try {
      const result = await api.post("/api/ui/dashboard/devices/process", {
        process_code: processCode,
      });
      const nextRows = Array.isArray(result?.devices) ? result.devices : [];
      rows = activeProcessRows(nextRows, processCode);
      syncing = false;
      render();
      await onChanged?.();
      if (Number(result?.added || 0) > 0) {
        onToast?.(`已自动补齐 ${result.added} 个设备工位`, "success");
      }
    } catch (error) {
      syncing = false;
      onToast?.(`切换工艺失败：${error.message || error}`, "error");
      render();
    }
  }

  render();
  if (selectedProcess) loadProcess(selectedProcess);
}
