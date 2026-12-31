# 项目代码详解

本文档面向维护者，说明代码分层、关键模块职责、数据边界和主要业务流程。快速上手见 [项目了解路线图](PROJECT_ONBOARDING.md)，安装运行见 [README](../../README.md)，正式架构决策见 [ADR 索引](../adr/README.md)，术语见 [术语表](../GLOSSARY.md)。

## 1. 项目定位

本项目是设备乙方内部使用的旁路式小型 MES，只覆盖现场调试与测试数据闭环：

- 设备通过 HTTP 拉取程序、上报程序状态、上报测试结果、查询放行状态和读写开放性变量；
- 工程师通过原生 Web 页面维护主数据、查看测试数据看板、查询产品流转与测试报告、执行工位操作；
- 全部持久化数据统一写入本地 SQLite 文件 `data/mes.db`。

核心目标是：协议可追溯、状态可解释、页面与设备接口解耦、测试事实不被当前态操作误删。

## 2. 技术栈

| 层次 | 技术 | 说明 |
| --- | --- | --- |
| HTTP / WebSocket | FastAPI | 设备接口、页面接口、静态资源与实时推送 |
| 页面 | 原生 HTML/CSS/JavaScript | `ui/`，由 FastAPI 同源托管，本地 ECharts |
| 数据访问 | SQLAlchemy Core | 只使用 Core 和 `text()`，不使用 ORM 实体映射 |
| 数据库 | SQLite（WAL） | 单一统一库 `data/mes.db` |
| 测试 | pytest / pytest-xdist | 接口、业务规则、数据一致性与静态页面测试 |

## 3. 架构概览

```mermaid
flowchart LR
    Device["测试机台"] -->|HTTP JSON| API["FastAPI 接入层"]
    Operator["工位操作员"] -->|HTTP / WebSocket| Web["原生 Web 页面"]
    Web -->|同源 /api、/ws| API
    API --> Services["services 业务入口"]
    Services --> App["application 多步用例"]
    Services --> Repo["repositories 数据访问"]
    App --> Domain["domain 纯规则"]
    App --> Repo
    Repo --> Engine["engine.py / SQLAlchemy Core"]
    Engine --> DB[("data/mes.db")]
```

### 3.1 分层依赖

```text
ui ──HTTP/WebSocket──▶ api/routers ──▶ services/* ──▶ application ──▶ domain
                                             │
                                             └──▶ repositories ──▶ engine.py ──▶ SQLite
```

| 层 | 目录 | 职责 |
| --- | --- | --- |
| 接入层 | `api/` | 路由、Pydantic 请求模型、响应和异常映射 |
| 服务层 | `services/` | 业务入口、输入校验、用例与仓储编排 |
| 应用层 | `application/` | 多步骤业务用例与事务边界 |
| 领域层 | `domain/` | 不依赖框架和数据库的稳定业务规则 |
| 数据访问层 | `repositories/` | 唯一允许构造和执行 SQL 的目录 |
| 存储定义 | `engine.py` | SQLAlchemy Core 表定义、连接与 SQLite 参数 |
| 原生前端 | `ui/` | 页面、共享组件、同源 API/WebSocket 客户端与本地资源 |

约束：

- `domain/` 不依赖 FastAPI、SQLAlchemy、sqlite3 或其他框架；
- `repositories/` 和 `engine.py` 之外不得直接写 SQL；
- `ui/` 只能通过同源 HTTP/WebSocket 访问 FastAPI，不得直连 Repository 或数据库；
- 路由只做协议和调用编排，外部状态校验与业务判断放到 services/application/domain。

### 3.2 目录结构

```text
src/py_server/
├── api/
│  ├── app.py                 FastAPI 应用、生命周期和静态托管
│  ├── routers/device/        设备端接口
│  ├── routers/ui/            原生页面和看板接口
│  ├── routers/common/        双方共用接口
│  ├── websocket/             看板实时推送
│  ├── static/swagger/        离线 Swagger 静态资源
│  └── schemas*.py            请求模型
├── application/              多步骤业务用例
├── domain/
│  ├── trust/                 程序可信与指纹规则
│  ├── interlock/             放行规则
│  ├── workpiece/             工件状态模型
│  └── feature_modules.py     功能模块注册表、作用域解析与依赖规则
├── repositories/             仓储与 SQL
├── services/                 业务入口包
├── ui/
│  ├── dashboard/             测试数据看板
│  ├── workbench/             工位操作台
│  ├── product-query/         产品流转与测试报告查询
│  ├── process-resources/     工艺与资源
│  ├── variables/             开放性变量
│  ├── feature-modules/       功能模块配置与审计
│  └── shared/                公共 API、表格、模态框、账号、样式
├── config.py                 路径、端口、时区和对外地址
├── constants.py              跨层业务常量
├── engine.py                 数据库表定义与连接
├── db.py                     时间工具与初始化入口
├── report_csv_export.py      模板化 CSV 渲染
├── quick_search.py           快速搜索表达式解析、字段别名与显示值匹配
└── seed.py                   演示数据生成
```

## 4. 运行模型

系统由一个 FastAPI 服务同时提供接口和原生页面：

```text
设备 ──HTTP/JSON──▶ FastAPI :8000 ──▶ data/mes.db
浏览器 ──HTTP/WebSocket──▶ FastAPI :8000（同源托管 ui）
```

- 页面入口：`/ui/dashboard/`、`/ui/workbench/`、`/ui/product-query/`、`/ui/process-resources/`、`/ui/variables/`、`/ui/feature-modules/`；
- 静态资源：`/ui/*`；
- 看板实时刷新：`/ws/dashboard`；
- 设备程序下载地址使用 `MES_API_PUBLIC_BASE`，页面和接口共用同一个端口。
- `scripts/service.json` 配置唯一的 UI/API 监听地址与端口；启动和停止脚本都读取该文件；
- 服务日志由 `scripts/logging.json` 配置：uvicorn 访问日志写入 `logs/yyyy-MM-dd/api.log`（跳过成功的设备心跳），启动/异常/应用日志写入 `logs/yyyy-MM-dd/api.err.log`，按天切换并保留 30 天。

## 5. 核心模块与函数职责

### 5.1 配置与常量

- `config.py`：数据目录、统一数据库路径、程序目录、设备公开地址、时区、CSV 模板目录与上传格式模板路径。
- `constants.py`：角色、结果值、看板状态、流程状态与事件、缺失值占位、程序发布协议、测试明细字段顺序等跨层常量。
- 时间格式常量与工具位于 `db.py` 和 `config.py`；业务时间统一按 `MES_TZ` 解释，默认 `Asia/Shanghai`。
- `logging_setup.py`：按业务日期目录写日志的 `DateFolderHandler`、过期日期目录清理与成功心跳访问日志过滤。

### 5.2 API 层

- `api/app.py`：应用生命周期中执行数据库初始化，注册路由、静态页面和 WebSocket。
- `api/routers/device/`：
  - `program.py`：健康检查、程序查询（含服务端清单）、`.7z` 上传与下载、程序状态上报；
  - `test_result.py`：V1.4 测试结果整单上传；
  - `workpiece_check_in.py`：设备扫描工件后的放行查询；
  - `control.py`：设备工位心跳、测试开始和测试结束信号；
  - `open_variables.py`：开放性变量查询与更新。
- `api/routers/ui/`：
  - `master_data.py`：主数据快照、分类保存、程序版本备注（`version_description`）/启停、程序计划增改删与独立程序清单读取；
  - `product_query.py`：产品流转、测试报告、CSV 模板、工位操作台接口；
  - `dashboard.py` / `dashboard_devices.py`：看板实时数据、工位状态/启停、监控阈值与按工艺、设备工位保存的监控配置；
  - `users.py`：账号登录和管理；登录成功签发服务端会话 token。
  - `feature_modules.py`：功能模块目录、作用域生效值、管理员写入覆盖和审计查询。
- `api/routers/common/interlock.py`：设备与页面共用的放行判定查询。
- `api/websocket/dashboard.py`：看板连接管理、首屏快照和事件失效广播。

### 5.3 服务层 `services/`

服务层是业务入口包，按职责拆分：

| 模块 | 职责 |
| --- | --- |
| `common.py` | 服务异常、输入清洗、事务上下文 |
| `programs.py` | 程序主数据、`.7z` 版本发布与服务端清单计算、设备程序查询/绑定解析、程序状态与程序管理能力门禁 |
| `feature_modules.py` | 功能模块目录、覆盖配置、审计读取与能力门禁封装 |
| `auth.py` | Bearer 会话 token 解析与功能模块写接口的管理员权限判断 |
| `operations.py` | 测试上报、兼容程序可信判定、联锁放行、工件解锁 |
| `workbench.py` | 工位配方、入站校验、载具载荷与仓位规则 |
| `flows.py` | 载具解绑、工件释放、无载具工件下线、结束当前在制 |
| `workpieces.py` | 工件查询、流转查询与产品追溯 |
| `dashboard.py` | 工位在线/离线/禁用、测试单元条码状态、看板快照、监控阈值、监控设备工位配置与统计入口 |
| `variables.py` | 开放性变量读写 |

服务层负责输入校验、错误映射和用例调用；复杂多步事务交给 `application/`。

### 5.4 应用层 `application/`

- `upload_test_result_v1.py`：V1.4 整单上报编排：协议底线校验、幂等、程序字段模块校验、测试主子表写入、治具计量与流程动作同事务提交；不再逐明细调用 `report_test_result` 改工件状态。
- `station_workbench.py`：手动入站、整盘解绑、单个工件释放、无载具工件下线和当前在制清理。
- `unlock_workpiece.py`：人工解锁、原因确认、锁定日志和流转日志。
- `report_program_status.py`：设备程序状态兼容上报；当前没有设备-产品程序绑定表，可信判定固定通过且不写绑定日志。
- `report_test_result.py`：单条测试结果状态协调；复用兼容可信判定，并处理 PASS/FAIL、工件锁定和状态更新。
- `workpiece_check_in.py`：扫描工件后的只读放行校验；按固定顺序执行 `checkin.product_route`、`checkin.device_station`、`checkin.fixture`、`checkin.tray`、`checkin.interlock`、`checkin.fixture_usage_limit` 与三个 `checkin.program.*` 模块，遇首个失败即返回。
- `feature_modules.py`：功能模块注册表解析、作用域覆盖读写与审计用例。
- `device_status.py`：工位启用状态与心跳超时的在线/离线计算。
- `device_status.py`：设备状态优先级与计时展示计算。

### 5.5 领域层 `domain/`

- `trust/`：保留历史 `ProgramTrustPolicy`、可信结论与指纹类型；当前运行期入口已改为兼容直通，不再以设备-产品绑定拒绝请求；
- `program_manifest.py`：仅使用 Python 标准库的程序清单算法，递归计算文件 SHA-256、排序并生成 `manifestHash`，供服务端、脚本和设备端复用；
- `interlock/`：`InterlockPolicy` 判定工件锁定、FAIL、人工放行和前道设备条件；设备可信兼容项由当前调用方始终置真；
- `workpiece/`：`Workpiece` 状态模型与人工放行标记；
- `feature_modules.py`：纯代码注册表、global/process/step 覆盖优先级与依赖强制关闭规则。

领域层只做纯计算，不查询数据库，也不读取运行期配置。

### 5.6 数据访问层 `repositories/`

- `base.py`：事务上下文、结果适配和通用连接工具。
- `master_data_repo.py`：主数据快照与分类替换，覆盖工序、设备（含工位数和工位启停状态快照）、治具、载具、程序、版本、程序计划、组件、工艺、路线和前道规则；旧 `process_step_resources` 已删除，不再参与快照和业务读写。
- `process_resource_repo.py`：工艺资源新模型的读写与校验，覆盖工序设备型号、工位治具、组件程序绑定、允许载具型号、软件删除恢复、组件可用工艺反推和程序计划引用检查。
- `flow_store.py`：统一库中当前在制、流转总览、流转事件和锁定事件的读写辅助；流转总览无条件按 `updated_at DESC, id DESC` 取最近 50 条，有条件时在全库筛选，并提供全库去重筛选项。
- `active_product_repo.py` / `product_flow_store.py`：在制与流程兼容适配层，不改变统一库数据语义。
- `workpiece_repo.py`：工件档案、状态和锁定字段。
- `report_details_store.py`：写入和读取 `test_records`、`test_record_details`。
- `report_query_store.py`：测试报告整库筛选、快速搜索、全库去重筛选项、明细合并、关联报告和记录明细读取；无条件按 `test_execute_time DESC, id DESC` 取最近 50 条。
- `dashboard_repo.py` / `dashboard_statistics_repo.py` / `dashboard_device_repo.py`：看板统计、设备工位快照和按“工艺 + 设备 + 工位”保存的监控显示配置。
- `device_heartbeat_repo.py` / `device_station_repo.py` / `fixture_testunit_repo.py` / `station_test_state_repo.py` / `station_repo.py`：看板设备心跳、工位状态全量落库与启停、治具测试单元状态全量落库与启停及使用次数/上限维护、测试单元条码状态、报告聚合和工位状态摘要。
- `open_variable_repo.py`：开放性变量存储。
- `program_files.py`：`.7z` 路径/链接/大小限制校验、临时目录解压、清单计算入口，以及原始压缩包的原子保存与下载路径解析。
- `feature_module_repo.py`：功能模块覆盖配置、审计日志和工艺/工序存在性 SQL。
- `program_download_repo.py`：程序下载候选、组件程序绑定候选和启用版本文件归属查询。
- `user_repo.py`：账号、密码哈希与 `user_sessions` 会话 token 摘要读写。
- `schema_migration_repo.py` / `hard_delete_migration_repo.py` / `open_variable_migration_repo.py`：启动时的轻量结构迁移。

### 5.7 报告与导出

- `report_csv_export.py`：扫描模板目录，解析 CSV/TSV 模板、占位符、日期运算和明细展开。
- 页面通过 `/api/ui/product/report-csv/templates` 获取模板列表，通过 `/api/ui/product/report-csv` 获取渲染结果；渲染规则不复制到前端。
- 模板目录为 `data/db_to_csv_template/`，可用 `MES_TEST_REPORT_CSV_TEMPLATE_DIR` 覆盖；协议见 [CSV 协议](../report-csv/database-to-csv-protocol.md)。

### 5.8 原生 Web UI

- `shared/`：同源 API 客户端（自动携带 Bearer token）、WebSocket 重连、账号权限、功能模块门控、模态框、表格搜索与 CSV 下载、公共 CSS。
- `dashboard/`：看板 KPI、工位状态卡片、条码槽位、实时连接、统计页、工序汇总、监控设置和监控设备管理。统计页按分钟级起止时间查询，覆盖不超过 24 个自然整点小时桶时，总览与四张钻取趋势图统一展示小时趋势并补零，否则按天展示；设备多线趋势按同一粒度使用 `devices[].hourly` / `devices[].daily` 并对齐统一标签。统计页支持设备级/工位级切换（默认设备级），工位级使用 `stations` / `failure_by_station` / `station_production_rows` 及 `station_no` 过滤；总览为 3 张 KPI 卡（合格/不良 hint 内嵌合格率与不合格率）和 2 个构成分组：生产构成展示随全局设备/工位维度切换的产量排行，不良构成按失败步骤计数；仅保留总生产数、合格数量、不良数量 3 个父详情页并以内置子页签组织，详情图表统一两列，生产/合格明细为设备或工位 × 产品型号聚合表，不良详情另保留失败记录并明确区分失败最终报告数与失败步骤次数；不良详情“多维分析”通过 POST `/api/ui/dashboard/statistics/multidim`，按组件/产品型号、设备、工位、治具、治具测试单元、程序六维的任意组合分组，同维多值 OR、跨维 AND，保留全部实际组合并支持维度值过滤、TOP 10 图表归并和全量明细表。槽位测试时间由 `started_at_ms / ended_at_ms / last_ended_at_ms` 计算并每秒刷新；页面加载和手动刷新重建空闲基准，WebSocket 推送只校准服务端时钟。
- `workbench/`：工件入站扫描、配置进度折叠、载具仓位、在制与载具、工件释放与解锁。
- `product-query/`：工件流转明细、测试履历、测试报告查询与模板 CSV 下载；两个结果台账初始只请求无条件最近 50 条，筛选或快速搜索时由后端整库匹配，筛选项始终从独立全库去重接口加载。
- `process-resources/`：工艺、工序、程序（含 `.7z` 版本发布、SHA 清单与每版本的程序计划设置增改删弹窗）、组件、设备（含工位数、工位设置、汇总有效状态和启用工位数）、治具（含测试单元数、测试单元启停、汇总有效状态、启用单元数、最高使用率和次数上限设置）、载具；工艺详情按工序维护路线备注，在工序切换按钮下方以摘要 + 弹窗维护允许载具型号，并维护设备型号配置、工位治具和组件程序绑定；可用性区域只展示当前工艺已配置组件在各工序的绑定完整性与可用性。设备/治具列表的汇总状态由父级总开关与子项原始状态实时计算，不回写父级字段。
- `variables/`：开放性变量列表、JSON 编辑、层级视图与接口示例。
- `feature-modules/`：功能模块目录、全局/工艺/工序作用域选择、继承来源、依赖置灰、管理员即时保存与审计历史；工程师只读，操作员不可见入口。
- `assets/echarts/`：本地 ECharts 资源，离线可用。

## 6. 数据库设计

统一库为 `data/mes.db`，当前 Schema 共 34 张表，按逻辑划分为：

| 逻辑域 | 表 |
| --- | --- |
| 主数据与工艺配置 | `components`、`processes`、`steps`、`process_routes`、`process_step_device_models`、`process_step_station_fixtures`、`process_step_program_bindings`、`process_step_tray_models`、`devices`、`fixtures`、`trays`、`programs`、`program_versions`、`program_plans`、`upstream_devices` |
| 运行配置与支持 | `dashboard_devices`、`dashboard_settings`、`dashboard_device_heartbeats`、`device_station_states`、`fixture_testunit_states`、`station_test_states`、`users`、`user_sessions`、`feature_module_settings`、`feature_module_audit_logs`、`variables` |
| 工件流转 | `flow_workpieces`、`flow_active_components`、`flow_product_overview`、`flow_product_route_logs`、`flow_product_lock_logs` |
| 测试记录 | `test_records`、`test_record_details` |

核心边界：

- `flow_active_components` 是当前在制集合；载具解绑、工件释放和无载具下线只清理当前占用。
- `flow_workpieces` 保存工件档案和锁定状态；`flow_product_overview` 保存当前产品流转视图；`flow_product_route_logs`、`flow_product_lock_logs` 保存不可变历史事件。
- `test_records` 和 `test_record_details` 保存测试报告主子表，不随当前态释放而删除；`test_records.workpiece_id` 可空，`flow` 关闭时报告独立落库。
- `feature_module_settings` 保存代码注册表的覆盖值，`feature_module_audit_logs` 保存同事务审计；`user_sessions` 保存最小管理员会话 token 摘要。
- 外部接口用业务编号；数据库通过内部代理键和事实快照关联历史。
- 配置资源的软删除规则见 ADR-0006；表级约定见 [数据库约定](../database/测试报告数据库约定.md)、[产品流转数据库约定](../database/产品流转数据库约定.md)、[工艺配置数据库约定](../database/工艺配置数据库约定.md)、[工位与看板状态数据库约定](../database/工位与看板状态数据库约定.md)、[功能模块配置数据库约定](../database/功能模块配置数据库约定.md)。

## 7. 设计模式

- **分层架构**：协议、业务入口、用例、领域、仓储逐层隔离。
- **Repository**：所有 SQL 集中在 `repositories/`，上层使用语义化函数。
- **值对象**：`Workpiece`、`TrustVerdict`、`UnlockOutcome` 等使用 dataclass 表达业务事实。
- **策略模式**：`ProgramTrustPolicy` 与 `InterlockPolicy` 可独立测试。
- **幂等与唯一键**：测试上报依赖业务幂等键，在制仓位通过数据库唯一约束保护。
- **状态机**：工件状态为 `PENDING/PASS/FAIL`，流转状态为 `NOT_ENTERED/IN_PROCESS/COMPLETED/OFFLINE`，流程快照记录当前态，事件表记录历史。

## 8. 关键业务流程

### 8.1 V1.4 测试上报

```text
POST /api/v1/test-results
  -> 路由与 schema 格式/必填校验
  -> upload_test_result_v1.execute()
     -> 校验 test_report 能力（控制上传、报告查询、看板统计与报告 CSV；关闭返回 403）
     -> 同一事务内完成幂等检查、主数据/程序字段解析与模块门禁
     -> flow 开启时解析当前工艺/工序路线并写流程核心账本；flow 关闭时跳过 flow 表
     -> 写 test_records + test_record_details（workpiece_id 按 flow 决定）
     -> 按 fixture_usage.track 累计 1 次使用次数（独立于 flow）
     -> 按 upload.fail_lock / fail_offline / pass_advance_step 执行流程联动；历史补传跳过该步，不覆盖当前流转状态
     -> 任一步失败整单回滚；提交后通知看板刷新
     -> 刷新报告查询、KPI 和统计；不修改监控工位/条码槽位
```

`result`、`isfinalreport`、明细 `TestResult` 在上传协议、数据库和查询 API 中统一为 `INTEGER` `1/0`；页面显示仍格式化为原有文字，CSV 模板通过 `bool:` 转换显示。详见 [ADR-0030](../adr/0030-test-result-integer-encoding.md)。

### 8.2 工位监控与测试生命周期

```text
POST /api/device/heartbeat
  -> 记录 device_id + stationunit 最后心跳（协议序号 0 基）
  -> 读取工位启用状态与阈值
  -> 页面计算 禁用 > 离线 > 在线；响应告诉设备是否禁用

POST /api/device/test-start
  -> device_id + stationunit + fixtureunit + barcode（stationunit / fixtureunit 均为 0 基；UI 文本序号显示 +1）
  -> station_test_states 置为 testing
  -> 看板对应槽位显示“测试中”

POST /api/device/test-end
  -> device_id + stationunit + fixtureunit + barcode + result（不接受 ended_at/reason）
  -> MES 以服务端当前时间作为结束时间
  -> result 1/0/-1 映射 通过/失败/取消
  -> 看板对应槽位显示结果和服务端结束时间
```

`/api/v1/test-results` 不参与上述监控状态更新；测试报告、测试履历、工序流转、KPI 和统计仍由它驱动，并累计治具测试单元使用次数。设备、工位、治具、测试单元禁用或达到使用次数上限只在进站校验拦截。工艺与资源列表不修改这些运行时规则，只做汇总展示：父级总开关关闭或全部子项关闭时显示停用，治具最高使用率取有限上限单元中 `usage_count / max_usage_count` 最大者，全部不限时取使用次数最高者。

设备端 JSON 接口（程序文件下载除外）统一返回 `{success, code, message, data}` 业务信封，公共构造在 `src/py_server/api/device_response.py`；业务失败 HTTP 200 + `success=false`，参数格式错误 HTTP 422，内部异常 HTTP 500 + `code="500"`。`/api/ui/*` 页面接口不适用该约定。详见 [ADR-0029](../adr/0029-device-api-uniform-response-envelope.md)。

### 8.3 手动入站

```text
POST /api/ui/workbench/inbound
  -> services.workbench.manual_inbound()
  -> application.station_workbench.manual_inbound()
     -> 按组件程序绑定反推组件可用工艺（每个工序至少一条有效绑定）
     -> 校验产品型号、可用工艺、工序与该工序允许的载具型号
     -> 校验载具载荷和仓位占用
     -> 写 flow_workpieces（如不存在）
     -> 写 flow_active_components
     -> 更新 flow_product_overview
     -> 追加 flow_product_route_logs
```

### 8.4 载具解绑、工件释放与下线

- **载具解绑**：释放整盘工件的 `flow_active_components`，写流转事件，保留历史与测试数据。
- **工件释放**：释放单个工件的当前在制记录，同载具其他工件保持原位；释放后的仓位可补入新条码。
- **无载具工件下线**：仅对无载具工件结束当前流转；有载具工件必须走工件释放或载具解绑。
- 三种操作都只改变当前态，不删除 `flow_product_*` 历史或 `test_records`。

### 8.5 程序发布与清单

```text
新增程序主数据 -> 上传 .7z 程序版本（原始压缩包保存到 data/programs）
服务端在临时目录解压并计算程序清单 -> 写入 manifest_hash 与 manifest_json
设备 GET /api/program -> program_download 开启；默认旧 device_id + product 逻辑，或按 resolve_by_binding 解析
设备 GET /programs/{filename} -> program_download 开启，且文件必须属于未删除且启用的程序版本
设备 POST /api/program/status -> 本批兼容上报，当前固定返回 trusted=true；不新增日志表
测试结果上报 -> 反查并保存六程序字段；`program.report.registered` 默认开启，`program.report.enabled` / `program.report.binding_match` 默认关闭，按模块独立校验
```

### 8.6 功能模块配置与管理

```text
GET /api/ui/feature-modules
  -> 代码注册表 + feature_module_settings 覆盖记录
  -> 按 global/process/step 优先级和依赖关系解析生效值
  -> 返回来源、阻塞依赖、可支持作用域与审计入口

PUT /api/ui/feature-modules/{module_key}
  -> Authorization: Bearer <服务端会话 token>
  -> user_sessions -> users 校验存在、启用、role=admin
  -> 校验作用域和工艺/工序存在
  -> 同事务写 feature_module_settings + feature_module_audit_logs
  -> 下一次请求立即使用新生效值
```

管理员可编辑，工程师只读，操作员不显示入口且写接口返回非管理员错误；页面门控不是权限边界，服务端仍校验会话与角色。`program_manage` 关闭时阻止程序管理写接口，`program_download` 关闭时只阻止设备程序获取/文件下载，程序管理页面和 API 保持可用。其他能力/校验/动作的后续接入点见 [ADR-0037](../adr/0037-configurable-feature-modules-and-scope-policy.md)。

### 8.7 工位批量操作与流转查询快路径

- 批量端点 `POST /api/ui/unlock/batch`、`/api/ui/workbench/workpiece-release/batch`、`/api/ui/workbench/workpiece-downline/batch`、`/api/ui/workbench/tray-unbind/batch`：单次最多 500 条、逐条独立事务、单条失败记入结果继续执行，前端按 500 条自动分片并显示进度。
- 流转查询快路径：`get_overview_by_barcode` 走等值 + 最新日志 `LIMIT 1` 的专用查询，`list_active` 用一次设备映射替代逐行解析并下推筛选；台账字段派生单源收敛在 `flow_store._assemble_overview_item`。
- 查询热点索引（含新增热点列时的迁移登记）与批量语义的长期约束统一见 [ADR-0038](../adr/0038-workbench-batch-operations-and-query-fast-paths.md)；索引清单见 [产品流转数据库约定](../database/产品流转数据库约定.md)。

## 9. 测试与文档维护

```powershell
.\.venv\Scripts\python.exe -m pytest
```

测试并行默认 6 个 worker；单进程调试使用 `pytest -n 0`。当前测试覆盖设备接口、业务规则、统一数据库、流转与测试查询、看板实时快照、原生 Web 静态资源、CSV 模板和架构边界。

完整文档导航见 [docs/README.md](../README.md)。文档更新约定：

- 稳定的架构取舍写入 `docs/adr/`，编号递增；
- 术语变化更新 `docs/GLOSSARY.md`；
- 数据库表或字段变化同步 `docs/database/`；
- 接口协议变化同步 `docs/protocols/`；
- 页面流程或启动方式变化同步本指南、项目了解路线图和根 README；
- 当前架构摘要与文档索引统一从 [docs/README.md](../README.md) 进入。
