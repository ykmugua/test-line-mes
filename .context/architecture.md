# 当前架构摘要

> 文档总索引见 [docs/README.md](../docs/README.md)，业务术语见 [docs/GLOSSARY.md](../docs/GLOSSARY.md)，正式架构决策统一维护在 [docs/adr/README.md](../docs/adr/README.md)。本文件只保留当前架构概览，不再复制历史决策正文。

## 1. 系统定位

项目是设备乙方内部使用的旁路式小型 MES，覆盖程序下发与可信校验、工件入站和工序流转、测试报告上传与查询、测试数据看板、工艺与资源维护以及开放性变量。

## 2. 运行形态

```text
设备 ──HTTP/JSON──▶ FastAPI :8000 ──▶ SQLite(data/mes.db)
浏览器 ──HTTP/WebSocket──▶ FastAPI :8000（同源托管 ui）
```

- 页面实现位于 `src/py_server/ui/`，由 FastAPI 同源托管。
- 服务监听地址与端口由 `scripts/service.json` 统一配置，UI 和 API 共用同一个 FastAPI 监听。
- 看板实时刷新使用 `/ws/dashboard`。
- 图表和静态资源全部本地托管，离线可用。
- 服务日志由 `scripts/logging.json` 写入 `logs/yyyy-MM-dd/api.log`（访问日志，过滤成功的设备心跳）与 `logs/yyyy-MM-dd/api.err.log`（启动/异常/应用日志），按业务时区日期切分并保留 30 天；`start.ps1` 只把进程级 stdout/stderr 捕获到同目录 `api.console*.log`。
- 设备接口、页面接口和共用接口统一由 FastAPI 提供。
- 除程序文件下载外，所有设备端 JSON 接口统一返回 `{success, code, message, data}` 业务信封；业务失败 HTTP 200 + `success=false`，参数格式错误 HTTP 422，内部异常 HTTP 500 + `code="500"`；`/api/ui/*` 页面接口不适用该约定。详见 [ADR-0029](../docs/adr/0029-device-api-uniform-response-envelope.md)。

## 3. 分层与依赖方向

```text
api/routers ──▶ services ──▶ application ──▶ domain
                     │
                     └────▶ repositories ──▶ engine.py ──▶ SQLite
```

| 层 | 目录 | 职责 |
| --- | --- | --- |
| 接入层 | `api/` | 路由、Pydantic 请求模型、响应和异常映射 |
| 服务层 | `services/` | 业务入口、输入校验、用例与仓储编排 |
| 应用层 | `application/` | 多步骤业务用例和事务边界 |
| 领域层 | `domain/` | 无框架、无数据库依赖的稳定业务规则 |
| 数据访问层 | `repositories/` | 唯一允许构造和执行 SQL 的目录 |
| 存储定义 | `engine.py` | SQLAlchemy Core 表定义和连接配置 |
| 原生前端 | `ui/` | HTML/CSS/JavaScript 页面与同源 HTTP/WebSocket 客户端 |

## 4. 数据与状态

- 所有正式数据集中在统一库 `data/mes.db`。
- 当前在制状态与不可变历史分离：释放、解绑、下线只清理当前占用，保留流转日志、锁定日志和测试报告。
- 主数据与配置资源使用业务编号、内部代理键和事实快照共同保证追溯；可软删除资源见 ADR-0006。
- 设备通过 `devices.station_count` 声明 `N` 个工位（数量 `>=1`）；工序资源按“设备型号 + 工位号”配置治具型号，不另建工位表。
- 工位（`station_no`/`stationunit`）、治具测试单元（`fixture_unit_no`/`fixtureunit`）、载具仓位（`tray_slot`）在数据库、后端内部、API 路径与请求参数、设备协议和前端内部状态中统一 **0 基**（`0..N-1`）；UI 文本、输入框显示值、中文业务提示、列表导出和 CSV 模板占位符 `<station_no>`/`<fixture_unit_no>` 显示 `+1` 后的 1 基序号（协议字段格式报错保留原始协议值）；详见 [ADR-0028](../docs/adr/0028-zero-based-resource-ordinals.md)。
- 测试上报、进站、测试开始、看板和统计均以“工艺 + 设备 + 工位”为基本粒度；报告主表保存 `station_no` 和 `fixture_unit_no`（0 基）。
- `test_records.result` / `is_final_report`、`test_record_details.test_result`、`flow_product_overview.last_test_result` 统一存储为 `INTEGER` `1/0`；上传协议和查询 API 使用 `1/0`，页面显示与 CSV 模板输出保持可读文字；详见 [ADR-0030](../docs/adr/0030-test-result-integer-encoding.md)。
- 卡片状态分为工位状态（在线/离线/禁用）和条码状态（空闲/测试中/通过/失败/取消）；工位状态由看板设备工位心跳、启停状态和可配置阈值计算，条码状态只由按测试单元的 `test-start` / `test-end` 控制。槽位测试时间以服务端时钟为准，按状态显示 `HH:MM:SS` 累计耗时；空闲计时在页面加载或手动刷新时建立无历史结束记录的基准。
- 治具使用 `fixtures` 主数据和 `fixture_testunit_states` 测试单元状态；测试单元还按 `fixture_id + fixture_unit_no` 记录使用次数与可空上限，每次成功写入新的 `/api/v1/test-results` 报告计 1 次，达到上限仅作为派生限制。设备、工位、治具、治具测试单元禁用以及达到上限只在 `/api/workpiece/check-in` 拦截，`test-start`、`test-end`、`/api/v1/test-results` 不做这些拦截。工艺与资源列表的设备/治具状态由父级总开关与子项状态实时汇总，全部子项关闭时显示停用但不回写父级字段。
- `/api/v1/test-results` 只驱动测试报告、测试履历、工序流转、KPI 和统计，不修改看板工位/条码状态；`/api/workpiece/check-in` 保持只读。
- 看板设备卡片的统计视图与失败详情按选中工艺、设备工位和业务时区“今天”的测试数据聚合；看板顶部不再展示今日汇总 KPI 卡片。
- 上传幂等、测试主子表、程序指纹、程序与版本分离、监控设备配置、代理键快照、工位模型、状态解耦、fixture 命名/测试单元拦截边界、测试单元使用次数上限、列表汇总状态、看板槽位累计时间、测试结束时间来源与设备卡片统计/失败详情口径分别由 ADR-0002、0005、0007、0008、0018、0019、0020、0021、0022、0023、0024、0025、0026、0027 约定。

## 5. 页面入口

| 页面 | 入口 |
| --- | --- |
| 测试数据看板 | `/ui/dashboard/` |
| 工位操作台 | `/ui/workbench/` |
| 产品查询 | `/ui/product-query/` |
| 工艺与资源 | `/ui/process-resources/` |
| 开放性变量 | `/ui/variables/` |
| Swagger | `/docs` |
| 健康检查 | `/api/health` |

## 6. 目录索引

```text
src/py_server/
├── api/             FastAPI、路由、Schema、WebSocket 与静态 Swagger
├── application/     多步骤业务用例
├── domain/          纯业务规则
├── repositories/    仓储与 SQL
├── services/        业务入口包
├── ui/             原生 Web 页面与共享前端模块
├── config.py        路径、时区、端口与对外地址配置
├── constants.py     跨层业务常量
├── engine.py        数据库表定义与 Engine
├── db.py            时间工具与数据库初始化入口
├── logging_setup.py  按日期目录写日志与心跳访问日志过滤
├── report_csv_export.py  模板化 CSV 渲染
└── seed.py          演示数据
```

## 7. 正式决策索引

- [文档总索引](../docs/README.md)
- [业务术语表](../docs/GLOSSARY.md)
- [ADR 索引](../docs/adr/README.md)
- 新架构决策必须新增到 `docs/adr/` 并更新 ADR 索引；本文件只同步当前架构摘要和链接，不再新增内部 ADR 编号或复制 ADR 正文。
- `gotchas.md` 只记录实现踩坑，`api_notes.md` 只记录接口行为，`task_progress.md` 只记录任务进度。

## 8. 本轮补充：程序计划

- 新增 `program_plans`（`id`、`program_version_id` FK、`program_plan_name`、`deleted`，同版本名称唯一）按程序版本保存程序计划；程序页每个版本行通过 `程序计划设置（N）` 弹窗手工增删，软删除后同名可恢复。`program_plans` 不存组件号，也不含 `program_id`；`process_step_resources`、上传协议与 `test_records` 本批不改。详见 [ADR-0031](../docs/adr/0031-program-plan-master-and-settings.md)。

## 9. 2026-12-28 工艺资源四层重构
- 工艺配置改为 `processes -> process_routes(remark) -> process_step_device_models -> process_step_station_fixtures / process_step_program_bindings`，每道工序另以 `process_step_tray_models` 保存允许载具型号；完整决策与理由见 [ADR-0033](../docs/adr/0033-process-step-device-model-component-program-binding.md)。
- 组件是否可用某工艺由每个工序至少一条有效组件程序绑定反推；`processes.component_no` 和 `process_step_resources` 仅保留兼容，不读写、不回填、不参与运行时。

## 10. 本轮补充：服务端程序清单

- 程序版本上传仅接受 `.7z`，原始压缩包保存到 `data/programs`；服务端在临时目录解压并校验路径、符号链接与大小限制后，通过纯标准库 `domain/program_manifest.py` 计算 `manifestHash` 和完整 `manifest_json`。
- `/api/program` 返回 `manifest` 对象与 `manifest_hash`（旧版本为 `manifest: null`）；`/api/ui/master` 只返回文件数，完整清单走独立接口。
- 详见 [ADR-0032](../docs/adr/0032-server-calculated-program-manifest.md)。
