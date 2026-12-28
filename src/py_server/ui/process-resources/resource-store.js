/** 工艺与资源主数据 store：一次拉取完整快照，写回后由页面统一刷新。 */
import { api } from "../shared/api.js";

export const MASTER_KEYS = [
  "steps",
  "devices",
  "trays",
  "fixtures",
  "programs",
  "program_versions",
  "program_plans",
  "components",
  "processes",
  "process_routes",
  "process_step_device_models",
  "process_step_station_fixtures",
  "process_step_program_bindings",
  "process_step_tray_models",
];

function emptyData() {
  return Object.fromEntries(MASTER_KEYS.map((key) => [key, []]));
}

export const store = {
  data: emptyData(),
  loaded: false,
  loading: false,

  async load() {
    const payload = await api.get("/api/ui/master");
    for (const key of MASTER_KEYS) {
      this.data[key] = Array.isArray(payload?.[key]) ? payload[key] : [];
    }
    this.loaded = true;
  },

  async post(key, rows) {
    return api.post(`/api/ui/master/${key}`, { rows });
  },

  async setEnabled(key, recordId, enabled) {
    if (key === "program_versions") {
      return api.patch(`/api/ui/program-versions/${encodeURIComponent(recordId)}`, { enabled });
    }
    return api.patch(`/api/ui/master/${key}/enabled`, {
      record_id: String(recordId),
      enabled: Boolean(enabled),
    });
  },

  async setStationEnabled(deviceId, stationNo, enabled) {
    return api.patch(
      `/api/ui/stations/${encodeURIComponent(deviceId)}/${encodeURIComponent(stationNo)}/enabled`,
      { enabled: Boolean(enabled) },
    );
  },

  async setFixtureTestunitEnabled(fixtureCode, fixtureUnitNo, enabled) {
    return api.patch(
      `/api/ui/fixtures/${encodeURIComponent(fixtureCode)}/testunits/${encodeURIComponent(fixtureUnitNo)}/enabled`,
      { enabled: Boolean(enabled) },
    );
  },

  async setFixtureTestunitUsageLimit(fixtureCode, fixtureUnitNo, maxUsageCount) {
    return api.patch(
      `/api/ui/fixtures/${encodeURIComponent(fixtureCode)}/testunits/${encodeURIComponent(fixtureUnitNo)}/usage-limit`,
      { max_usage_count: maxUsageCount === null ? null : Number(maxUsageCount) },
    );
  },

  async resetFixtureTestunitUsage(fixtureCode, fixtureUnitNo) {
    return api.post(
      `/api/ui/fixtures/${encodeURIComponent(fixtureCode)}/testunits/${encodeURIComponent(fixtureUnitNo)}/usage/reset`,
    );
  },

  async getProgramManifest(versionId) {
    return api.get(
      `/api/ui/program-versions/${encodeURIComponent(versionId)}/manifest`,
    );
  },

  async addProgramPlan(versionId, programPlanName) {
    return api.post(
      `/api/ui/program-versions/${encodeURIComponent(versionId)}/plans`,
      { program_plan_name: programPlanName },
    );
  },

  async updateProgramPlan(versionId, planId, programPlanName) {
    return api.patch(
      `/api/ui/program-versions/${encodeURIComponent(versionId)}/plans/${encodeURIComponent(planId)}`,
      { program_plan_name: programPlanName },
    );
  },

  async deleteProgramPlan(versionId, planId) {
    return api.delete(
      `/api/ui/program-versions/${encodeURIComponent(versionId)}/plans/${encodeURIComponent(planId)}`,
    );
  },
};