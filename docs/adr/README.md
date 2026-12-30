# 架构决策记录索引

本目录是项目正式架构决策的唯一来源。`.context/architecture.md` 只描述当前架构摘要并链接到本索引，不再重复维护 ADR 正文。

- 文件命名：`NNNN-kebab-case-title.md`
- 状态：`Accepted`（已接受）、`Superseded`（已被替代）、`Deprecated`（已废弃）
- 历史编号 `0001` 未保留在当前仓库；为避免破坏既有引用，不重新编号。
- 新 ADR 从 `0040` 继续递增。

| 编号 | 决策 | 状态 |
| --- | --- | --- |
| [0002](./0002-unified-test-record-tables.md) | 统一测试记录与明细表 | 已接受 |
| [0003](./0003-single-unified-database.md) | 单一统一 SQLite 数据库 | 已接受 |
| [0004](./0004-business-key-surrogate-snapshot.md) | 业务编号、内部代理键与名称快照 | 已接受 |
| [0005](./0005-upload-idempotency-key.md) | 测试报告上传幂等键 | 已被 0036 替代 |
| [0006](./0006-soft-delete-config-resources.md) | 配置资源软删除边界 | 已接受 |
| [0007](./0007-program-manifest-hash.md) | 程序内容指纹与下载完整性校验分离 | 已被 0032 替代 |
| [0008](./0008-program-and-version-separation.md) | 程序主数据与程序版本分离创建 | 已接受 |
| [0009](./0009-dashboard-monitor-membership.md) | 监控设备归属工艺资源与看板显示分离 | 已被 0018 替代 |
| [0010](./0010-same-origin-web-ui.md) | FastAPI 同源托管原生 Web UI | 已接受 |
| [0011](./0011-layered-dependency-boundaries.md) | 分层职责与依赖方向 | 已接受 |
| [0012](./0012-active-state-vs-history.md) | 当前态与不可变历史分离 | 已接受 |
| [0013](./0013-process-step-resource-model.md) | 工序资源按型号绑定并支撑多工艺选择 | 已被 0033 替代 |
| [0014](./0014-workpiece-release-and-slot-refill.md) | 工件释放、仓位回填与载具解绑边界 | 已接受 |
| [0015](./0015-uniform-time-format.md) | 对外时间统一表达格式 | 已接受 |
| [0016](./0016-template-driven-report-csv.md) | 模板驱动的测试报告 CSV 导出 | 已接受 |
| [0017](./0017-ui-api-path-separation.md) | UI 与 API 目录和访问路径分离 | 已接受 |
| [0018](./0018-process-scoped-dashboard-devices.md) | 工艺级监控设备显示与面板选择 | 已接受（顶部 KPI 口径部分更新见 0027） |
| [0019](./0019-dashboard-device-proxy-key-snapshots.md) | 看板监控配置的代理键外键与 code 快照 | 已接受 |
| [0020](./0020-device-station-and-station-fixture-model.md) | 设备多工位、工位治具配置与工位级看板 | 已接受（命名更新见 0022，编号口径见 0028，幂等键由 0036 更新） |
| [0021](./0021-station-status-heartbeat-and-test-lifecycle.md) | 工位状态、心跳与测试生命周期解耦 | 已接受（部分更新见 0022、0025、0026、0028） |
| [0022](./0022-fixture-naming-testunit-state-and-checkin-gate.md) | 治具命名统一、治具测试单元状态与进站拦截边界 | 已接受（使用次数由 0023 增补，编号口径见 0028） |
| [0023](./0023-fixture-testunit-usage-limit.md) | 治具测试单元使用次数与次数上限 | 已接受 |
| [0024](./0024-resource-list-effective-status-and-usage-summary.md) | 设备与治具列表的有效状态、启用数量和最高使用率 | 已接受 |
| [0025](./0025-dashboard-slot-elapsed-time.md) | 看板条码槽位的按状态累计测试时间 | 已接受 |
| [0026](./0026-server-authoritative-test-end.md) | 测试结束接口采用服务端结束时间并移除额外请求字段 | 已接受 |
| [0027](./0027-dashboard-card-process-today-scope.md) | 设备卡片统计与失败详情按选中工艺今日口径 | 已接受 |
| [0028](./0028-zero-based-resource-ordinals.md) | 资源位置编号内部与协议采用 0 基，界面文本序号保持 1 基 | 已接受 |
| [0029](./0029-device-api-uniform-response-envelope.md) | 设备端 API 统一业务响应信封 | 已接受 |
| [0030](./0030-test-result-integer-encoding.md) | 测试结果字段统一采用 0/1 INTEGER 编码 | 已接受 |
| [0031](./0031-program-plan-master-and-settings.md) | 程序计划主数据与程序页维护 | 已接受（工艺资源引用由 0033 更新，改名由 0034 更新） |
| [0032](./0032-server-calculated-program-manifest.md) | 服务端计算程序清单与统一 Python 算法 | 已接受 |
| [0033](./0033-process-step-device-model-component-program-binding.md) | 工艺 → 工序 → 设备型号 → 组件程序绑定 | 已接受 |
| [0034](./0034-program-plan-inline-rename.md) | 程序计划支持原地改名 | 已接受 |
| [0035](./0035-drop-legacy-process-step-resources.md) | 物理删除旧工序资源宽表 | 已接受 |
| [0036](./0036-test-record-idempotency-key.md) | 测试报告幂等键改为 barcode/devicecode/testexecutetime | 已接受 |
| [0037](./0037-configurable-feature-modules-and-scope-policy.md) | 可配置功能模块与作用域策略 | 已接受 |
| [0038](./0038-workbench-batch-operations-and-query-fast-paths.md) | 工位批量操作端点与流转查询快路径 | 已接受 |
| [0039](./0039-checkin-validation-modules.md) | 进站校验拆分与进站程序字段 | 已接受 |

## 维护约定

- `docs/adr/` 是正式架构决策的唯一来源，也是项目长期架构记忆。
- 新的长期架构决策必须新增 `NNNN-kebab-case-title.md`，同时更新本索引，编号只增不复用。
- 新的决策如果替代旧决策，不删除旧文件；将旧 ADR 状态改为 `Superseded` 并相互链接。
- ADR 只记录背景、决策、理由和后果，不记录普通界面迭代、临时实现细节或日常任务进度。
- `.context/architecture.md` 只保留当前架构摘要和 ADR 链接；`docs/guides/` 只解释当前代码与流程，不重复保存决策全文。
