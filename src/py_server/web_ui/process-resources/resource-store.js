/** 工艺与资源主数据 store：一次拉取完整快照，写回后由页面统一刷新。 */
import { api } from "../shared/api.js";

export const MASTER_KEYS = [
  "steps",
  "devices",
  "trays",
  "needle_beds",
  "programs",
  "program_versions",
  "components",
  "processes",
  "process_routes",
  "process_step_resources",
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
};