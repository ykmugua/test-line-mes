# 项目了解路线图

本文档面向第一次接触 `test-line-mes` 的维护者，给出建议阅读顺序和一条完整业务链路的 SQLite 数据落点。代码细节见 [代码详解](CODEBASE_GUIDE.md)，文档导航见 [docs/README.md](../README.md)。

## 0. 项目骨架

这是一个设备乙方内部使用的旁路式小型 MES：

```text
设备 ──HTTP──▶ FastAPI :8000 ──▶ services / application / domain ──▶ repositories ──▶ data/mes.db
浏览器 ──HTTP/WebSocket──▶ FastAPI :8000（同源托管 ui）
```

- 数据库只有一个：`data/mes.db`。
- 主数据与工艺配置、Flow 流转、Test 测试记录是同一个库内的三个逻辑区域。
- 页面位于 `src/py_server/ui/`，由 FastAPI 同源托管。
- 当前 Schema 共 34 张表，表清单见 [代码详解](CODEBASE_GUIDE.md#6-数据库设计)。

最重要的边界：

- `ui/` 只通过同源 HTTP/WebSocket 访问接口，不直接访问 Repository 或数据库；
- `repositories/` 是唯一允许写 SQL 的目录；
- `domain/` 只保留不依赖框架和数据库的纯规则；
- `application/` 编排多步骤业务用例和事务边界；
- `services/` 是业务入口与输入校验层；
- 稳定架构决策统一放在 `docs/adr/`，不在开发指南里重复维护决策正文。

## 1. 建议阅读顺序

### 第 1 步：先跑起来

阅读：

- [根 README](../../README.md)
- `src/py_server/api/app.py`
- `src/py_server/ui/dashboard/index.html`
- `scripts/service.json`
- `scripts/logging.json`

启动：

```powershell
uv sync
.\.venv\Scripts\python.exe -m py_server.seed --reset --demo
.\scripts\start.ps1
```

目标：

- 知道 FastAPI 同时托管 API、页面和 WebSocket；
- 能访问 `/ui/dashboard/`、`/ui/workbench/`、`/ui/product-query/`、`/ui/process-resources/`、`/ui/variables/`、`/ui/feature-modules/`；
- 知道 `scripts/stop.ps1` 停止本地服务；UI 与 API 共用唯一 FastAPI 进程，`-Target`/`-T` 支持 `all`、`api`、`ui`；
- 知道监听地址和端口由 `scripts/service.json` 的 `bindAddress`、`port` 统一配置；
- 知道服务日志按日期写入 `logs/yyyy-MM-dd/`：`api.log`（访问日志，成功心跳不记）与 `api.err.log`（启动/异常/应用日志），保留最近 30 天。

### 第 2 步：看配置与表结构

阅读：

- `src/py_server/config.py`
- `src/py_server/constants.py`
- `src/py_server/engine.py`
- [数据库约定](../database/测试报告数据库约定.md)
- [工位与看板状态数据库约定](../database/工位与看板状态数据库约定.md)
- [产品流转数据库约定](../database/产品流转数据库约定.md)
- [工艺配置数据库约定](../database/工艺配置数据库约定.md)

目标：

- 知道数据目录、数据库路径、程序目录、时区和上传地址如何配置；
- 知道所有表定义集中在 `engine.py`；
- 分清当前态表和不可变历史表。

关键入口：

| 文件 | 入口 | 作用 |
| --- | --- | --- |
| `config.py` | `data_dir()` / `db_path()` | 运行期路径解析 |
| `config.py` | `api_public_base()` | 设备可访问地址 |
| `engine.py` | `metadata` / `get_engine()` | 表定义与 SQLite Engine |
| `db.py` | `init_db()` / `format_time()` / `parse_ts()` | 初始化入口与统一时间工具 |

### 第 3 步：看纯业务规则 `domain/`

阅读：

- `domain/program_manifest.py`（服务端/设备端共享清单算法）
- `domain/trust/policy.py`
- `domain/trust/fingerprint.py`
- `domain/interlock/policy.py`
- `domain/workpiece/model.py`
- `domain/feature_modules.py`（功能模块注册表、作用域优先级与依赖规则）

目标：理解程序清单/内容指纹算法、现有联锁放行和工件状态模型；当前运行期已移除设备-产品程序绑定，程序可信兼容判定固定放行。

### 第 4 步：看多步骤用例 `application/`

阅读：

- `application/upload_test_result_v1.py`
- `application/station_workbench.py`
- `application/unlock_workpiece.py`
- `application/workpiece_check_in.py`
- `application/report_program_status.py`
- `application/report_test_result.py`
- `application/device_status.py`
- `application/feature_modules.py`

目标：

- V1.4 上报如何完成幂等、整单 result 驱动、报告/计量/可选流转动作同事务，以及 flow 关闭时的解耦入库；
- 手动入站如何校验组件可用工艺、工序路线、允许载具型号、载具载荷和仓位；
- 载具解绑、工件释放和无载具下线如何只清理当前态；
- 解锁如何保留原因和事件历史。

### 第 5 步：看业务入口 `services/`

阅读 `src/py_server/services/`：

| 模块 | 主要职责 |
| --- | --- |
| `common.py` | 输入清洗、服务异常 |
| `programs.py` | 程序主数据、`.7z` 版本发布与服务端清单、兼容/绑定解析程序查询、状态与能力门禁 |
| `feature_modules.py` | 功能模块配置、生效值与审计 |
| `operations.py` | 测试上报、兼容可信判定、联锁与解锁 |
| `workbench.py` | 工位配方、入站与仓位校验 |
| `flows.py` | 解绑、释放、下线和当前态清理 |
| `workpieces.py` | 产品查询与追溯 |
| `dashboard.py` | 看板、工艺监控设备与统计入口 |
| `variables.py` | 开放性变量 |

### 第 6 步：看 FastAPI 路由

阅读：

- `api/routers/device/`
- `api/routers/ui/`
- `api/routers/common/`
- `api/websocket/dashboard.py`

目标：

- 设备接口在 `routers/device/`，页面接口在 `routers/ui/`，双方共用接口在 `routers/common/`；
- 页面接口不提供给设备端使用；
- 路由层不写 SQL，复杂查询交给 `repositories/`。

### 第 7 步：看 Repository 层

阅读：

- `repositories/base.py`
- `repositories/master_data_repo.py`
- `repositories/flow_store.py`
- `repositories/report_details_store.py`
- `repositories/report_query_store.py`
- `repositories/dashboard_repo.py` / `dashboard_statistics_repo.py` / `dashboard_device_repo.py`

目标：理解 SQL 只在数据访问层出现，以及当前态与历史表的读写边界。

### 第 8 步：看原生 Web 页面

阅读顺序：

1. `ui/dashboard/index.html`、`dashboard.js`、`device-cards.js`、`device-manager.js`
2. `ui/workbench/index.html`、`workbench.js`、`inbound.js`、`active.js`、`unlock.js`
3. `ui/product-query/index.html`、`product-query.js`、`flow-query.js`、`report-query.js`
4. `ui/process-resources/index.html`、`process-resources.js`、`processes-view.js`、`programs-view.js`、`simple-views.js`
5. `ui/variables/index.html`、`variables.js`
6. `ui/shared/` 下的同源 API、WebSocket、账号、模态框、表格和样式模块

目标：

- 页面入口由 FastAPI 同源托管；
- 看板实时事件通过 `/ws/dashboard`；
- 产品查询和工位操作台复用同源 API 与前端表格能力。

## 2. 跟两条完整链路读代码

### 链路 A：设备 V1.4 上报

```text
POST /api/v1/test-results
  -> api/routers/device/test_result.py
  -> application/upload_test_result_v1.py: execute()
      -> test_report 能力门禁；flow 开启时解析当前工艺/工序配置
      -> 程序字段由 program.report.* 模块校验
      -> 同一事务：写 test_records / test_record_details
      -> fixture_usage.track 生效时累计治具测试单元使用次数（独立于 flow）
      -> flow 开启时写核心账本，并按 upload.fail_lock / fail_offline / pass_advance_step 执行动作
      -> flow 关闭时 workpiece_id=NULL，不读写 flow_*，不要求流程路线配置
      -> 提交后通知看板刷新；驱动报告查询、统计与 CSV（不修改工位/条码监控状态）
```

### 链路 B：手动入站与当前态释放

```text
POST /api/ui/workbench/inbound
  -> services.workbench.manual_inbound()
  -> application.station_workbench.manual_inbound()
      -> 校验产品型号、可用工艺、工序与该工序允许的载具型号
      -> 校验载具载荷和仓位占用
      -> 写 flow_workpieces
      -> 写 flow_active_components
      -> 更新 flow_product_overview
      -> 追加 flow_product_route_logs

POST /api/ui/workbench/workpiece-release
  -> 只删除该工件的 flow_active_components 当前占用
  -> 追加工件释放事件
  -> 保留 flow_workpieces / flow_product_* / test_records
```

## 3. 目录一句话总结

| 目录 | 一句话 |
| --- | --- |
| `api/routers/device` | 设备调用的 FastAPI 接口 |
| `api/routers/ui` | 原生 Web 页面调用的 FastAPI 接口 |
| `api/routers/common` | 设备和页面共用接口 |
| `application` | 多步业务用例与顺序编排 |
| `domain` | 不依赖框架的纯业务规则 |
| `repositories` | 唯一写 SQL 的地方 |
| `services` | 对外业务入口和输入校验 |
| `ui` | 原生 HTML/CSS/JavaScript 页面 |
| `docs` | 文档、协议、数据库约定和 ADR |
| `tests` | 接口、业务、页面和架构测试 |

## 4. 继续深入了解

1. 打开 Swagger `/docs`，请求 `/api/health`、`/api/program`、`/api/v1/test-results`；
2. 在原生 Web 页面完成一次手动入站，观察 `flow_workpieces`、`flow_active_components`、`flow_product_overview`；
3. 上报一条 V1.4 测试数据，观察 `test_records` 与 `test_record_details`；
4. 执行一次工件释放或载具解绑，确认当前态被清理、测试报告和流转事件仍保留；
5. 运行 `pytest`，从失败用例反推业务约束；
6. 阅读 `docs/adr/README.md`，理解难以逆转的架构取舍。

## 5. 文档维护约定

| 修改内容 | 同步位置 |
| --- | --- |
| 新增或删除 FastAPI 路由 | 根 README、本指导文档、[代码详解](CODEBASE_GUIDE.md) |
| 修改数据库表或字段 | [数据库约定](../database/) 与相关 ADR |
| 修改业务规则 | [术语表](../GLOSSARY.md)、本指导文档、相关测试 |
| 修改页面流程 | 根 README、本指导文档、页面说明 |
| 做出难逆转的架构决策 | `docs/adr/`，并更新 [ADR 索引](../adr/README.md) |
