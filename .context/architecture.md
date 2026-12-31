# 当前架构摘要

> 文档总索引见 [docs/README.md](../docs/README.md)，业务术语见 [docs/GLOSSARY.md](../docs/GLOSSARY.md)，正式架构决策统一维护在 [docs/adr/README.md](../docs/adr/README.md)。本文件只保留当前架构概览与 ADR 链接，不复制 ADR 正文。

## 1. 系统定位

设备乙方内部使用的旁路式小型 MES，覆盖程序下发与清单核对、工件入站和工序流转、测试报告上传与查询、测试数据看板、工艺与资源维护以及开放性变量。当前 Schema 为统一 SQLite 库内的 34 张业务/运行表（新增功能模块配置/审计与用户会话表）。

## 2. 运行形态

```text
设备 ──HTTP/JSON──▶ FastAPI :8000 ──▶ SQLite(data/mes.db)
浏览器 ──HTTP/WebSocket──▶ FastAPI :8000（同源托管 ui）
```

- 页面实现位于 `src/py_server/ui/`，由 FastAPI 同源托管；看板实时刷新使用 `/ws/dashboard`，静态资源与 ECharts 本地托管。
- 监听地址与端口由 `scripts/service.json` 统一配置；服务日志按 `MES_TZ` 写入 `logs/yyyy-MM-dd/`，保留 30 天。
- 除程序文件下载外，设备端 JSON 接口统一返回 `{success, code, message, data}`；业务失败使用 HTTP 200 + `success=false`，参数格式错误 HTTP 422，内部异常 HTTP 500 + `code="500"`。

## 3. 分层与依赖方向

```text
api/routers ──▶ services ──▶ application ──▶ domain
                     │
                     └────▶ repositories ──▶ engine.py ──▶ SQLite
```

| 层 | 目录 | 职责 |
| --- | --- | --- |
| 接入层 | `api/` | 路由、Pydantic 请求模型、统一响应和异常映射 |
| 服务层 | `services/` | 业务入口、输入校验、用例与仓储编排 |
| 应用层 | `application/` | 多步骤业务用例和事务边界 |
| 领域层 | `domain/` | 无框架、无数据库依赖的纯规则与程序清单算法 |
| 数据访问层 | `repositories/` | 唯一允许构造和执行 SQL 的目录 |
| 存储定义 | `engine.py` | SQLAlchemy Core 表定义和连接配置 |
| 原生前端 | `ui/` | HTML/CSS/JavaScript 页面与同源 HTTP/WebSocket 客户端 |

## 4. 当前数据与业务边界

- 所有正式数据集中在 `data/mes.db`；当前态与不可变历史分离，释放、解绑、下线只清理 `flow_active_components`，保留流转日志、锁定日志和测试报告。
- 当前在制以 `flow_active_components` 为准，历史以 `flow_product_route_logs` / `flow_product_lock_logs` 为准，测试报告以 `test_records` / `test_record_details` 为准。
- `test_records` 程序字段为六字段模型：`program_id`（FK programs.id）、`program_code`、`program_version_id`（FK program_versions.id）、`program_version`、`program_plan_id`（FK program_plans.id）、`program_plan_name`。V1.4 上传协议使用 `programcode` / `programversion` / `programplanname`。旧列 `program_name` 兼容保留但废弃；旧库由 `ensure_test_record_program_fields()` 幂等 ALTER TABLE 补列，不回填旧数据。 `test_records.workpiece_id` 允许为 `NULL`，`flow` 关闭时报告不关联流转工件。
- 工艺资源当前采用四层结构：`processes -> process_routes(remark) -> process_step_device_models -> process_step_station_fixtures / process_step_program_bindings`，每道工序另用 `process_step_tray_models` 保存允许载具型号。`processes.component_no` 仅兼容保留并已废弃；`process_step_resources` 已物理删除，不参与当前业务读写或可用性判断。
- 组件可用某启用工艺的条件是：组件/工艺启用、工艺有路线，且每个有效工序下至少有一条有效的组件程序绑定。工作台工艺列表、手动入站与设备进站使用该反推结果；`flow` 开启时报告上传沿用流程上下文并校验路线和当前工位治具配置，`flow` 关闭时不读取 flow 表、不要求流程路线配置。
- 程序主数据按 `programs -> program_versions -> program_plans` 组织。版本上传只接受 `.7z`，服务端计算并保存 `manifest_hash` / `manifest_json`，设备 `GET /api/program` 返回 `manifest`（旧版本为 `null`）；`/api/ui/master` 只返回 `file_count`，完整清单走独立接口。程序计划可原地改名并保留代理键，已绑定引用实时显示新名称；详见 [ADR-0034](../docs/adr/0034-program-plan-inline-rename.md)。
- 当前代码已移除设备-产品程序绑定表；`POST /api/program/status` 与联锁中的程序可信兼容判定固定返回可信，不写绑定日志。工件仍因测试 FAIL 锁定，人工解锁需原因并写入锁定日志；前道 PASS 和产品匹配规则继续生效。 `GET /api/program` 默认兼容旧 `device_id + product` 逻辑；开启 `program.download.resolve_by_binding` 后按显式标识、组件程序绑定、条码当前流程或唯一绑定解析。程序管理、下载能力与报告程序校验由功能模块控制。
- `devices.station_count` 声明工位数，工序设备型号下按 0 基 `station_no` 配置治具型号；`dashboard_devices` 按“工艺 + 设备 + 工位”保存显示/顺序，并以代理键关联、保存 code 快照。看板当前 active 由启用的设备实例和四层关系即时匹配：停用设备退出实时卡片序列，工位禁用仍保留卡片并显示“禁用”，`visible` 只控制显示/隐藏。
- 工位状态（在线/离线/禁用）由心跳、启停和离线阈值计算；条码槽位状态（空闲/测试中/通过/失败/取消）由按治具测试单元的 `test-start` / `test-end` 控制。设备/工位/治具/测试单元禁用与使用次数上限只在对应进站校验模块开启时由 `/api/workpiece/check-in` 拦截；报告上传不修改看板状态，`fixture_usage.track` 生效且成功写入新报告时按 `fixture_id + fixture_unit_no` 累计一次使用次数，计量独立于 `flow`。 功能模块配置使用代码注册表 + `feature_module_settings` 覆盖 + `feature_module_audit_logs` 审计；首批范围与作用域策略见 [ADR-0037](../docs/adr/0037-configurable-feature-modules-and-scope-policy.md)。 `test_report` 能力覆盖测试报告上传、报告/履历查询、看板统计与报告 CSV；同条码历史补传（解析后早于已有最新 `test_execute_time`）仍写报告、计量和统计，但跳过流程联动，不覆盖当前工件流转状态。 进站校验不再使用总开关，按产品路线、设备工位、治具、载具、联锁、使用上限及三个进站程序模块顺序 fail-fast 执行；清单、顺序和旧配置迁移见 [ADR-0039](../docs/adr/0039-checkin-validation-modules.md)。
- 工位号、治具测试单元号和载具仓位在数据库、内部状态与协议中均为 0 基，界面文本显示为 1 基；测试结果列统一为 `INTEGER` `1/0`。
- 报告 CSV 使用 `data/db_to_csv_template/` 模板渲染，输出报告头 + 明细表；模板字段必须来自当前 `test_records` / `test_record_details`，`station_no` 与 `fixture_unit_no` 按 1 基显示。

## 5. 页面入口

| 页面 | 入口 |
| --- | --- |
| 测试数据看板 | `/ui/dashboard/` |
| 工位操作台 | `/ui/workbench/` |
| 产品查询 | `/ui/product-query/` |
| 工艺与资源 | `/ui/process-resources/` |
| 开放性变量 | `/ui/variables/` |
| 功能模块 | `/ui/feature-modules/` |
| Swagger | `/docs` |
| 健康检查 | `/api/health` |

## 6. 目录索引

```text
src/py_server/
├── api/                  FastAPI、路由、Schema、WebSocket 与离线 Swagger
├── application/          多步骤业务用例与事务编排
├── domain/               程序清单、联锁、工件状态、功能模块规则与兼容可信规则
├── repositories/         仓储与 SQL、启动迁移
├── services/             对外业务入口和输入校验
├── ui/                   HTML/CSS/JavaScript 原生页面（含 feature-modules）
├── config.py             路径、时区、端口与对外地址配置
├── constants.py          跨层业务常量
├── engine.py             数据库表定义与 Engine
├── db.py                 时间工具与数据库初始化入口
├── logging_setup.py      日期目录日志与心跳过滤
├── report_csv_export.py  模板化 CSV 渲染
└── seed.py               演示数据
```

## 7. 正式决策链接

- [文档总索引](../docs/README.md)
- [业务术语表](../docs/GLOSSARY.md)
- [ADR 索引](../docs/adr/README.md)
- 测试记录、上传与数据编码：[ADR-0002](../docs/adr/0002-unified-test-record-tables.md)、[ADR-0005](../docs/adr/0005-upload-idempotency-key.md)、[ADR-0030](../docs/adr/0030-test-result-integer-encoding.md)
- 数据库、分层与软删除：[ADR-0003](../docs/adr/0003-single-unified-database.md)、[ADR-0004](../docs/adr/0004-business-key-surrogate-snapshot.md)、[ADR-0006](../docs/adr/0006-soft-delete-config-resources.md)、[ADR-0011](../docs/adr/0011-layered-dependency-boundaries.md)、[ADR-0012](../docs/adr/0012-active-state-vs-history.md)
- 程序与工艺资源：[ADR-0008](../docs/adr/0008-program-and-version-separation.md)、[ADR-0031](../docs/adr/0031-program-plan-master-and-settings.md)、[ADR-0032](../docs/adr/0032-server-calculated-program-manifest.md)、[ADR-0033](../docs/adr/0033-process-step-device-model-component-program-binding.md)、[ADR-0035](../docs/adr/0035-drop-legacy-process-step-resources.md)
- 看板、工位、治具与测试生命周期：[ADR-0018](../docs/adr/0018-process-scoped-dashboard-devices.md)、[ADR-0019](../docs/adr/0019-dashboard-device-proxy-key-snapshots.md)、[ADR-0020](../docs/adr/0020-device-station-and-station-fixture-model.md)、[ADR-0021](../docs/adr/0021-station-status-heartbeat-and-test-lifecycle.md)、[ADR-0022](../docs/adr/0022-fixture-naming-testunit-state-and-checkin-gate.md)、[ADR-0023](../docs/adr/0023-fixture-testunit-usage-limit.md)、[ADR-0024](../docs/adr/0024-resource-list-effective-status-and-usage-summary.md)、[ADR-0025](../docs/adr/0025-dashboard-slot-elapsed-time.md)、[ADR-0026](../docs/adr/0026-server-authoritative-test-end.md)、[ADR-0027](../docs/adr/0027-dashboard-card-process-today-scope.md)、[ADR-0028](../docs/adr/0028-zero-based-resource-ordinals.md)
- 前端、接口封装与 CSV：[ADR-0010](../docs/adr/0010-same-origin-web-ui.md)、[ADR-0016](../docs/adr/0016-template-driven-report-csv.md)、[ADR-0017](../docs/adr/0017-ui-api-path-separation.md)、[ADR-0029](../docs/adr/0029-device-api-uniform-response-envelope.md)
- 功能模块与配置策略：[ADR-0037](../docs/adr/0037-configurable-feature-modules-and-scope-policy.md)、[ADR-0039](../docs/adr/0039-checkin-validation-modules.md)

新架构决策必须新增到 `docs/adr/` 并更新 ADR 索引；本文件只同步当前架构摘要和链接。`gotchas.md` 记录实现踩坑，`api_notes.md` 记录接口行为，`task_progress.md` 记录任务进度。

## 测试报告幂等键（当前口径）
- 上传防重键 `test_records.test_no = barcode|devicecode|testexecutetime`，不含耗时/工位/程序字段；旧数据不回填。详见 [ADR-0036](../docs/adr/0036-test-record-idempotency-key.md)（替代 ADR-0005）。

## 8. 统计页当前结构（2026-12-31）
- 统计详情分为总生产数、合格数量、不良数量三个父详情页；不良数量详情内置 `总览 / 按不良原因 / 多维分析 / 不良记录` 子页签。总览只保留 3 张结果 KPI 与生产构成、不良构成两个分组，生产构成按当前设备/工位维度展示排行柱图。
- 不良多维分析由 `POST /api/ui/dashboard/statistics/multidim` 提供六维任意组合分组，前端负责同维 OR/跨维 AND 条件编辑、维度值多选、图表 TOP 10 + 其他归并与全量表格/CSV；统计口径统一以最终报告去重和失败步骤计数为准。
- 相关接口行为见 `.context/api_notes.md`，页面结构详见 `docs/guides/CODEBASE_GUIDE.md` 5.8。
