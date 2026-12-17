/** 监控设备管理：按工艺自动补齐设备，并控制看板卡片的显示与隐藏。 */
import { api } from "../shared/api.js";
import { escapeHtml } from "../shared/format.js";
import { openModal } from "../shared/modal.js";

function splitCsv(value) {
  return String(value || "").split(",").map((item) => item.trim()).filter(Boolean);
}

function processLabel(process) {
  const code = String(process?.process_code || "");
  const name = String(process?.process_name || "");
  return name && name !== code ? `${code} · ${name}` : code;
}

function buildMasterIndex(master) {
  const processByCode = new Map(
    (master.processes || []).map((process) => [String(process.process_code || ""), process]),
  );
  const stepNames = new Map(
    (master.steps || []).map((step) => [String(step.step_no || ""), String(step.step_name || step.step_no || "")]),
  );
  const routeOrder = new Map(
    (master.process_routes || []).map((route) => [
      `${route.process_code || ""}::${route.step_no || ""}`,
      Number(route.sequence_no || 0),
    ]),
  );
  const devicesByModel = new Map();
  for (const device of master.devices || []) {
    if (device.enabled === false) continue;
    const model = String(device.device_model || "").trim();
    const deviceId = String(device.device_id || "");
    if (!model || !deviceId) continue;
    const rows = devicesByModel.get(model) || [];
    rows.push(device);
    devicesByModel.set(model, rows);
  }

  const bindings = new Map();
  for (const resource of master.process_step_resources || []) {
    const processCode = String(resource.process_code || "");
    const stepNo = String(resource.step_no || "");
    const process = processByCode.get(processCode);
    if (!process || !stepNo || ["END", "LOCK"].includes(stepNo)) continue;
    for (const model of splitCsv(resource.device_models)) {
      for (const device of devicesByModel.get(model) || []) {
        const deviceId = String(device.device_id || "");
        if (!deviceId) continue;
        let entry = bindings.get(deviceId);
        if (!entry) {
          entry = { device, links: new Map(), processes: new Map() };
          bindings.set(deviceId, entry);
        }
        entry.links.set(`${processCode}::${stepNo}`, {
          process_code: processCode,
          process_name: String(process.process_name || processCode),
          step_no: stepNo,
          step_name: stepNames.get(stepNo) || stepNo,
          sequence_no: routeOrder.get(`${processCode}::${stepNo}`) ?? 10 ** 9,
        });
        entry.processes.set(processCode, {
          process_code: processCode,
          process_name: String(process.process_name || processCode),
        });
      }
    }
  }
  for (const entry of bindings.values()) {
    entry.links = [...entry.links.values()].sort((left, right) =>
      String(left.process_code).localeCompare(String(right.process_code))
      || Number(left.sequence_no) - Number(right.sequence_no)
      || String(left.step_no).localeCompare(String(right.step_no)),
    );
    entry.processes = [...entry.processes.values()].sort((left, right) =>
      String(left.process_code).localeCompare(String(right.process_code)),
    );
  }
  const processOptions = (master.processes || [])
    .filter((process) => process.enabled !== false)
    .map((process) => ({
      code: String(process.process_code || ""),
      label: processLabel(process),
    }))
    .filter((process) => process.code)
    .sort((left, right) => left.code.localeCompare(right.code));
  return { bindings, processOptions };
}

export async function openDeviceManager({ onChanged, onToast } = {}) {
  let config;
  let master;
  try {
    [config, master] = await Promise.all([
      api.get("/api/ui/dashboard/devices"),
      api.get("/api/ui/master"),
    ]);
  } catch (error) {
    onToast?.(`读取看板配置失败：${error.message || error}`, "error");
    return;
  }

  let rows = (Array.isArray(config) ? config : []).map((row) => ({ ...row }));
  const nameDrafts = new Map();
  let selectedProcess = "";
  let syncing = false;
  let savingNames = false;

  const modal = openModal({ title: "监控设备管理", className: "modal--wide" });

  function hasNameChanges() {
    return rows.some((row) => {
      const id = String(row.device_id || "");
      return nameDrafts.has(id) && String(nameDrafts.get(id) || "").trim() !== String(row.name || "");
    });
  }

  function render() {
    const { bindings, processOptions } = buildMasterIndex(master);
    const activeRows = rows.filter((row) => {
      const binding = bindings.get(String(row.device_id || ""));
      if (!binding) return false;
      if (!selectedProcess) return true;
      return binding.processes.some((process) => process.process_code === selectedProcess);
    });
    const selectedLabel = processOptions.find((process) => process.code === selectedProcess)?.label || "";
    const hint = syncing
      ? "正在按当前工艺绑定刷新监控设备…"
      : selectedProcess
        ? `当前显示 ${selectedLabel} 绑定的设备；切换工艺会刷新列表并自动补齐设备。`
        : "当前显示全部工艺绑定的已配置设备；选择工艺后会自动补齐该工艺的设备资源。";

    modal.body.innerHTML = `
      <section class="manager-section">
        <div class="section-heading">
          <div><h3>工艺筛选与自动添加</h3><p>工艺设备来自当前工序资源配置，选择后自动加入监控列表</p></div>
        </div>
        <div class="manager-process-filter">
          <label class="field-label">工艺
            <select data-role="process-select" ${syncing ? "disabled" : ""}>
              <option value="" ${selectedProcess ? "" : "selected"}>全部工艺</option>
              ${processOptions.map((process) => `<option value="${escapeHtml(process.code)}" ${process.code === selectedProcess ? "selected" : ""}>${escapeHtml(process.label)}</option>`).join("")}
            </select>
          </label>
        </div>
        <p class="manager-hint">${escapeHtml(hint)}</p>
      </section>
      <section class="manager-section">
        <div class="section-heading">
          <div><h3>监控设备列表</h3><p>已绑定到工艺的设备自动保留；显示/隐藏只影响测试数据看板卡片</p></div>
          <button class="btn primary" type="button" data-role="save-names" ${hasNameChanges() && !syncing ? "" : "disabled"}>保存名称</button>
        </div>
        ${activeRows.length ? `
          <div class="table-scroll manager-table-wrap">
            <table class="data-table manager-table">
              <thead><tr><th>设备编号</th><th>显示名称</th><th>所属工艺</th><th>看板显示</th></tr></thead>
              <tbody>
                ${activeRows.map((row) => {
                  const deviceId = String(row.device_id || "");
                  const binding = bindings.get(deviceId);
                  const visible = row.visible !== false;
                  const name = nameDrafts.has(deviceId) ? nameDrafts.get(deviceId) : (row.name || deviceId);
                  const processNames = binding.processes
                    .map((process) => process.process_name || process.process_code)
                    .filter(Boolean)
                    .join("、");
                  const processCodes = binding.processes.map((process) => process.process_code).join("、");
                  return `
                    <tr data-device-id="${escapeHtml(deviceId)}">
                      <td><strong>${escapeHtml(deviceId)}</strong></td>
                      <td><input type="text" data-role="name-input" data-device-id="${escapeHtml(deviceId)}" value="${escapeHtml(name)}" aria-label="${escapeHtml(deviceId)} 显示名称"></td>
                      <td><span class="manager-process-list" title="${escapeHtml(processCodes)}">${escapeHtml(processNames || "—")}</span></td>
                      <td>
                        <button class="manager-visible-toggle ${visible ? "is-visible" : "is-hidden"}" type="button" data-role="visible-toggle" data-device-id="${escapeHtml(deviceId)}" aria-pressed="${visible}" title="${visible ? "点击隐藏该设备看板" : "点击显示该设备看板"}">
                          <span class="manager-visible-toggle__dot" aria-hidden="true"></span>${visible ? "显示" : "隐藏"}
                        </button>
                      </td>
                    </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>` : `<div class="empty-state compact">${selectedProcess ? "当前工艺下暂无可监控设备，请检查工序资源配置中的设备型号。" : "暂无监控设备，请选择工艺自动添加。"}</div>`}
      </section>`;

    modal.body.querySelector('[data-role="process-select"]')?.addEventListener("change", async (event) => {
      const nextProcess = event.target.value;
      if (syncing) return;
      if (!nextProcess) {
        selectedProcess = "";
        render();
        return;
      }
      syncing = true;
      event.target.disabled = true;
      render();
      try {
        const [result, nextMaster] = await Promise.all([
          api.post("/api/ui/dashboard/devices/process", { process_code: nextProcess }),
          api.get("/api/ui/master"),
        ]);
        master = nextMaster;
        rows = Array.isArray(result?.devices) ? result.devices.map((row) => ({ ...row })) : rows;
        selectedProcess = nextProcess;
        syncing = false;
        await onChanged?.();
        if (result?.added > 0) onToast?.(`已自动添加 ${result.added} 台监控设备`, "success");
        render();
      } catch (error) {
        syncing = false;
        onToast?.(`切换工艺失败：${error.message || error}`, "error");
        render();
      }
    });

    modal.body.querySelectorAll('[data-role="name-input"]').forEach((input) => {
      input.addEventListener("input", () => {
        nameDrafts.set(String(input.dataset.deviceId || ""), input.value);
        const save = modal.body.querySelector('[data-role="save-names"]');
        if (save) save.disabled = !hasNameChanges();
      });
    });

    modal.body.querySelector('[data-role="save-names"]')?.addEventListener("click", async () => {
      if (savingNames || !hasNameChanges()) return;
      savingNames = true;
      const button = modal.body.querySelector('[data-role="save-names"]');
      if (button) button.disabled = true;
      try {
        const payload = rows.map((row) => {
          const deviceId = String(row.device_id || "");
          const draft = nameDrafts.has(deviceId) ? String(nameDrafts.get(deviceId) || "").trim() : "";
          return {
            device_id: deviceId,
            name: draft || String(row.name || deviceId),
            visible: row.visible !== false,
            enable: row.enable !== false,
          };
        });
        await api.put("/api/ui/dashboard/devices", { devices: payload });
        rows = rows.map((row) => {
          const deviceId = String(row.device_id || "");
          if (!nameDrafts.has(deviceId)) return row;
          return { ...row, name: String(nameDrafts.get(deviceId) || "").trim() || deviceId };
        });
        nameDrafts.clear();
        onToast?.("监控设备名称已保存", "success");
        await onChanged?.();
        render();
      } catch (error) {
        onToast?.(`保存监控设备名称失败：${error.message || error}`, "error");
        if (button) button.disabled = false;
      } finally {
        savingNames = false;
      }
    });

    modal.body.querySelectorAll('[data-role="visible-toggle"]').forEach((button) => {
      button.addEventListener("click", async () => {
        const deviceId = String(button.dataset.deviceId || "");
        const row = rows.find((item) => String(item.device_id || "") === deviceId);
        if (!row || button.disabled) return;
        const nextVisible = row.visible === false;
        button.disabled = true;
        try {
          const result = await api.patch(
            `/api/ui/dashboard/devices/${encodeURIComponent(deviceId)}/visible`,
            { visible: nextVisible },
          );
          rows = Array.isArray(result?.devices)
            ? result.devices.map((item) => ({ ...item }))
            : rows.map((item) => String(item.device_id || "") === deviceId ? { ...item, visible: nextVisible } : item);
          onToast?.(`${row.name || deviceId} 看板已${nextVisible ? "显示" : "隐藏"}`, "success");
          await onChanged?.();
          render();
        } catch (error) {
          onToast?.(`保存看板显示状态失败：${error.message || error}`, "error");
          button.disabled = false;
        }
      });
    });
  }

  render();
}
